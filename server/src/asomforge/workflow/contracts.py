# 定义 Workflow、Agent 节点、连线、条件边与有向图校验。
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
        node.setdefault("profile_id", "")
        node.setdefault("platform", "codex")
        node.setdefault("model", "")
        node.setdefault("permission_mode", "approval")
        node.setdefault("completion_mode", "confirm")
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
    """画布中的一个 Agent 节点，可引用 Agent 配置或内联配置。"""

    id: str
    profile_id: str = ""
    name: Annotated[str, Field(min_length=1, max_length=120)]
    platform: Literal["claude_code", "codex"] = "codex"
    prompt: str = ""
    model: str = ""
    skill_ids: list[str] = Field(default_factory=list)
    permission_mode: Literal["approval", "full_auto"] = "approval"
    allow_questions: bool = True
    completion_mode: Literal["auto", "confirm"] = "confirm"
    position: NodePosition = Field(default_factory=NodePosition)

    @model_validator(mode="after")
    def validate_agent(self) -> Self:
        """要求节点引用 Agent 配置或自带 Prompt，并拒绝重复 Skill。"""
        if not self.profile_id and not self.prompt.strip():
            raise ValueError("节点需要填写 Prompt 或引用 Agent 配置")
        if len(set(self.skill_ids)) != len(self.skill_ids):
            raise ValueError("同一节点不能重复绑定 Skill")
        return self


class EdgeCondition(WorkflowContract):
    """按上游 JSON 产物字段决定这条边是否激活。"""

    field: Annotated[str, Field(min_length=1, max_length=120)]
    equals: Annotated[str, Field(min_length=1, max_length=200)]


class Edge(WorkflowContract):
    """节点之间的依赖、可选条件与产物交接。"""

    id: str
    source: str
    target: str
    contract: HandoffContract = Field(default_factory=HandoffContract)
    condition: EdgeCondition | None = None


def validate_graph(nodes: list[AgentNode], edges: list[Edge]) -> None:
    """校验 Workflow 是单起点、无环的可并行有向图。"""
    if not nodes:
        raise ValueError("Workflow 至少需要一个节点")
    node_ids = [node.id for node in nodes]
    if len(set(node_ids)) != len(node_ids):
        raise ValueError("节点 ID 不能重复")
    edge_ids = [edge.id for edge in edges]
    if len(set(edge_ids)) != len(edge_ids):
        raise ValueError("边 ID 不能重复")
    known = set(node_ids)
    pairs = set()
    for edge in edges:
        if edge.source not in known or edge.target not in known:
            raise ValueError("边引用了不存在的节点")
        if edge.source == edge.target:
            raise ValueError("节点不能连接到自身")
        pair = (edge.source, edge.target)
        if pair in pairs:
            raise ValueError("同一对节点之间只能有一条连线")
        pairs.add(pair)
    indegree = {node_id: 0 for node_id in known}
    for edge in edges:
        indegree[edge.target] += 1
    roots = [node_id for node_id in known if indegree[node_id] == 0]
    if len(roots) != 1:
        raise ValueError("Workflow 必须只有一个起点节点")
    if _topological_ids(nodes, edges) is None:
        raise ValueError("Workflow 不能包含环")
    for node in nodes:
        outgoing = [edge for edge in edges if edge.source == node.id]
        contracts = {edge.contract.model_dump_json() for edge in outgoing}
        if len(contracts) > 1:
            raise ValueError(f"节点“{node.name}”的多条出边必须使用相同的产物格式")
        if any(edge.condition for edge in outgoing) and any(
            edge.contract.format != "json" for edge in outgoing
        ):
            raise ValueError(f"节点“{node.name}”配置条件边时产物必须是 JSON")


def _topological_ids(nodes: list[AgentNode], edges: list[Edge]) -> list[str] | None:
    """返回拓扑顺序的节点 ID，存在环时返回 None。"""
    by_id = {node.id: node for node in nodes}
    indegree = {node.id: 0 for node in nodes}
    successors: dict[str, list[str]] = {node.id: [] for node in nodes}
    for edge in edges:
        indegree[edge.target] += 1
        successors[edge.source].append(edge.target)
    queue = [node.id for node in nodes if indegree[node.id] == 0]
    ordered = []
    while queue:
        node_id = queue.pop(0)
        ordered.append(node_id)
        for target in successors[node_id]:
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    if len(ordered) != len(by_id):
        return None
    return ordered


def ordered_nodes(nodes: list[AgentNode], edges: list[Edge]) -> list[AgentNode]:
    """按拓扑顺序返回节点，多个可并行的节点保持定义顺序。"""
    by_id = {node.id: node for node in nodes}
    ordered_ids = _topological_ids(nodes, edges) or []
    return [by_id[node_id] for node_id in ordered_ids]


class Workflow(WorkflowContract):
    """保存到本机的完整 Workflow 定义。"""

    schema_version: Literal[1] = 1
    id: str
    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""
    revision: Annotated[int, Field(ge=1)] = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    # 兼容旧版流程绑定；新流程是全局模板，执行目录由工作区决定。
    workspace_path: str = ""
    workspace_mode: Literal["worktree", "shared"] = "worktree"
    nodes: list[AgentNode]
    edges: list[Edge] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        """校验节点、边和可并行有向图；旧记录可暂缺工作区。"""
        validate_graph(self.nodes, self.edges)
        return self

    def ordered(self) -> list[AgentNode]:
        """返回拓扑顺序的节点。"""
        return ordered_nodes(self.nodes, self.edges)

    def outgoing_edges(self, node_id: str) -> list[Edge]:
        """返回节点全部的出边。"""
        return [edge for edge in self.edges if edge.source == node_id]

    def incoming_edges(self, node_id: str) -> list[Edge]:
        """返回节点全部的入边。"""
        return [edge for edge in self.edges if edge.target == node_id]


class WorkflowDraft(WorkflowContract):
    """创建或更新全局 Workflow 模板时提交的草稿。"""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""
    revision: int | None = None
    nodes: list[AgentNode]
    edges: list[Edge] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        """在写入前执行有向图校验。"""
        validate_graph(self.nodes, self.edges)
        return self
