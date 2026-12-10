# 定义 Workflow、Agent 节点、连线与线性图校验。
# @author tianjun
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, ConfigDict, Field, model_validator


class WorkflowContract(BaseModel):
    """Workflow 模块的严格 Pydantic 基类。"""

    model_config = ConfigDict(extra="forbid")


class NodePosition(WorkflowContract):
    """保存画布上的节点坐标。"""

    x: float = 0
    y: float = 0


def normalize_workflow_data(data: dict) -> dict:
    """丢弃旧节点字段并补齐当前节点默认值。"""
    for node in data.get("nodes", []):
        node.pop("model_id", None)
        node.pop("mcp_ids", None)
        node.pop("description", None)
        node.setdefault("platform", "codex")
        node.setdefault("model", "")
        node.setdefault("permission_mode", "approval")
    return data


class HandoffContract(WorkflowContract):
    """定义一条边上的产物格式与可选结构校验。"""

    format: Literal["text", "json"] = "text"
    json_schema: dict | None = None

    @model_validator(mode="after")
    def validate_schema(self) -> Self:
        """校验 JSON Schema 只在 json 格式下使用且语法合法。"""
        if self.format != "json" and self.json_schema is not None:
            raise ValueError("只有 json 交接契约可以设置 JSON Schema")
        if self.json_schema is not None:
            try:
                Draft202012Validator.check_schema(self.json_schema)
            except SchemaError as error:
                raise ValueError(f"JSON Schema 不合法：{error.message}") from error
        return self


class AgentNode(WorkflowContract):
    """画布中的一个 Agent 节点。"""

    id: str
    name: Annotated[str, Field(min_length=1, max_length=120)]
    platform: Literal["claude_code", "codex"] = "codex"
    prompt: Annotated[str, Field(min_length=1)]
    model: str = ""
    skill_ids: list[str] = Field(default_factory=list)
    permission_mode: Literal["approval", "full_auto"] = "approval"
    allow_questions: bool = True
    position: NodePosition = Field(default_factory=NodePosition)

    @model_validator(mode="after")
    def unique_bindings(self) -> Self:
        """拒绝重复绑定的 Skill。"""
        if len(set(self.skill_ids)) != len(self.skill_ids):
            raise ValueError("同一节点不能重复绑定 Skill")
        return self


class Edge(WorkflowContract):
    """节点之间的依赖和产物交接。"""

    id: str
    source: str
    target: str
    contract: HandoffContract = Field(default_factory=HandoffContract)


def validate_linear_graph(nodes: list[AgentNode], edges: list[Edge]) -> None:
    """校验 Workflow 是无分支、无环的单链。"""
    if not nodes:
        raise ValueError("Workflow 至少需要一个节点")
    node_ids = [node.id for node in nodes]
    if len(set(node_ids)) != len(node_ids):
        raise ValueError("节点 ID 不能重复")
    edge_ids = [edge.id for edge in edges]
    if len(set(edge_ids)) != len(edge_ids):
        raise ValueError("边 ID 不能重复")
    known = set(node_ids)
    for edge in edges:
        if edge.source not in known or edge.target not in known:
            raise ValueError("边引用了不存在的节点")
        if edge.source == edge.target:
            raise ValueError("节点不能连接到自身")
    if len(nodes) == 1:
        if edges:
            raise ValueError("单节点 Workflow 不能包含连线")
        return
    indegree = {node_id: 0 for node_id in known}
    outdegree = {node_id: 0 for node_id in known}
    for edge in edges:
        outdegree[edge.source] += 1
        indegree[edge.target] += 1
    if any(value > 1 for value in indegree.values()) or any(
        value > 1 for value in outdegree.values()
    ):
        raise ValueError("第一版只支持线性链路，每个节点最多一进一出")
    starts = [node_id for node_id in known if indegree[node_id] == 0]
    ends = [node_id for node_id in known if outdegree[node_id] == 0]
    if len(starts) != 1 or len(ends) != 1:
        raise ValueError("线性链路必须只有一个起点和一个终点")
    if len(edges) != len(nodes) - 1:
        raise ValueError("线性链路的边数必须等于节点数减一")
    next_node = {edge.source: edge.target for edge in edges}
    seen = set()
    current = starts[0]
    while current is not None:
        if current in seen:
            raise ValueError("Workflow 不能包含环")
        seen.add(current)
        current = next_node.get(current)
    if seen != known:
        raise ValueError("Workflow 的所有节点必须连接在一条链路上")


def ordered_nodes(nodes: list[AgentNode], edges: list[Edge]) -> list[AgentNode]:
    """按线性链路顺序返回节点。"""
    if len(nodes) == 1:
        return list(nodes)
    indegree = {node.id: 0 for node in nodes}
    next_node = {edge.source: edge.target for edge in edges}
    for edge in edges:
        indegree[edge.target] += 1
    current = next(node_id for node_id, count in indegree.items() if count == 0)
    by_id = {node.id: node for node in nodes}
    ordered = []
    while current is not None:
        ordered.append(by_id[current])
        current = next_node.get(current)
    return ordered


class Workflow(WorkflowContract):
    """保存到本机的完整 Workflow 定义。"""

    schema_version: Literal[1] = 1
    id: str
    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""
    revision: Annotated[int, Field(ge=1)] = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    workspace_path: str = ""
    workspace_mode: Literal["worktree", "shared"] = "worktree"
    nodes: list[AgentNode]
    edges: list[Edge] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        """校验节点、边和线性链路；旧记录可暂缺工作区。"""
        validate_linear_graph(self.nodes, self.edges)
        return self

    def ordered(self) -> list[AgentNode]:
        """返回当前链条的节点顺序。"""
        return ordered_nodes(self.nodes, self.edges)

    def outgoing(self, node_id: str) -> Edge | None:
        """返回节点唯一的出边。"""
        return next((edge for edge in self.edges if edge.source == node_id), None)

    def incoming(self, node_id: str) -> Edge | None:
        """返回节点唯一的入边。"""
        return next((edge for edge in self.edges if edge.target == node_id), None)


class WorkflowDraft(WorkflowContract):
    """创建或更新 Workflow 时提交的草稿。"""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""
    revision: int | None = None
    workspace_path: str = ""
    workspace_mode: Literal["worktree", "shared"] = "worktree"
    nodes: list[AgentNode]
    edges: list[Edge] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        """在写入前校验工作区并执行同样的线性图校验。"""
        if not self.workspace_path.strip():
            raise ValueError("Workflow 必须绑定一个本地工作区")
        validate_linear_graph(self.nodes, self.edges)
        return self
