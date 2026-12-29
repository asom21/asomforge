# 定义 Agent 组织模板、成员节点、协作连线与工作区组织实例契约。
# @author tianjun
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

ORGANIZATION_PLATFORM: Literal["claude_code"] = "claude_code"


class OrganizationContract(BaseModel):
    """组织模块的严格 Pydantic 基类。"""

    model_config = ConfigDict(extra="forbid")


class NodePosition(OrganizationContract):
    """保存画布上的节点坐标。"""

    x: float = 0
    y: float = 0


class AgentNode(OrganizationContract):
    """组织中的一个 Agent 成员节点，引用 Agent 配置或内联配置。"""

    id: str
    profile_id: str = ""
    name: Annotated[str, Field(min_length=1, max_length=120)]
    platform: Literal["claude_code", "codex"] = ORGANIZATION_PLATFORM
    prompt: str = ""
    model: str = ""
    skill_ids: list[str] = Field(default_factory=list)
    permission_mode: Literal["approval", "full_auto"] = "approval"
    allow_questions: bool = True
    completion_mode: Literal["auto", "confirm"] = "confirm"
    position: NodePosition = Field(default_factory=NodePosition)
    width: Annotated[float, Field(ge=160, le=720)] = 238
    height: Annotated[float, Field(ge=96, le=520)] | None = None

    @model_validator(mode="after")
    def validate_agent(self) -> Self:
        """要求节点引用 Agent 配置或自带 Prompt，并拒绝重复 Skill。"""
        if not self.profile_id and not self.prompt.strip():
            raise ValueError("节点需要填写 Prompt 或引用 Agent 配置")
        if len(set(self.skill_ids)) != len(self.skill_ids):
            raise ValueError("同一节点不能重复绑定 Skill")
        return self


class Edge(OrganizationContract):
    """成员之间单向的交接关系；允许成环，不做条件或格式限制。"""

    id: str
    source: str
    target: str
    source_handle: Literal["top", "right", "bottom", "left"] = "right"
    target_handle: Literal["top", "right", "bottom", "left"] = "left"


def validate_graph(nodes: list[AgentNode], edges: list[Edge]) -> None:
    """校验单起点、全可达、无自环的有向图，允许存在环。"""
    if not nodes:
        raise ValueError("组织至少需要一个节点")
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
    successors: dict[str, list[str]] = {node_id: [] for node_id in known}
    for edge in edges:
        indegree[edge.target] += 1
        successors[edge.source].append(edge.target)
    roots = [node_id for node_id in known if indegree[node_id] == 0]
    if len(roots) != 1:
        raise ValueError("组织必须只有一个起点节点")
    visited = set()
    queue = [roots[0]]
    while queue:
        current = queue.pop()
        if current in visited:
            continue
        visited.add(current)
        queue.extend(successors[current])
    if visited != known:
        raise ValueError("组织中的所有节点都必须能从起点到达")


class Organization(OrganizationContract):
    """保存到本机的全局组织模板，包含成员节点及协作关系图。"""

    schema_version: Literal[1] = 1
    id: str
    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""
    revision: Annotated[int, Field(ge=1)] = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    nodes: list[AgentNode]
    edges: list[Edge] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_structure(self) -> Self:
        """校验组织成员与协作图。"""
        validate_graph(self.nodes, self.edges)
        return self

    def root(self) -> AgentNode:
        """返回唯一入度为 0 的起点节点。"""
        indegree = {node.id: 0 for node in self.nodes}
        for edge in self.edges:
            indegree[edge.target] += 1
        root_id = next(node_id for node_id, value in indegree.items() if value == 0)
        return next(node for node in self.nodes if node.id == root_id)

    def node(self, node_id: str) -> AgentNode | None:
        """按 ID 返回节点定义。"""
        return next((node for node in self.nodes if node.id == node_id), None)

    def outgoing_edges(self, node_id: str) -> list[Edge]:
        """返回节点全部的出边。"""
        return [edge for edge in self.edges if edge.source == node_id]

    def children(self, node_id: str) -> list[AgentNode]:
        """返回节点的直接下游节点。"""
        keys = [edge.target for edge in self.outgoing_edges(node_id)]
        return [node for node in self.nodes if node.id in keys]


class OrganizationDraft(OrganizationContract):
    """创建或更新全局组织模板时提交的草稿。"""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""
    revision: int | None = None
    nodes: list[AgentNode]
    edges: list[Edge] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_structure(self) -> Self:
        """在写入前执行组织图校验。"""
        validate_graph(self.nodes, self.edges)
        return self


class OrganizationInstance(OrganizationContract):
    """组织模板安装到工作区后的独立实例，独占稳定工作目录与节点会话。"""

    schema_version: Literal[1] = 1
    id: str
    name: Annotated[str, Field(min_length=1, max_length=120)]
    organization_id: str
    organization_revision: Annotated[int, Field(ge=1)]
    workspace_id: str
    worktree_path: str = ""
    worktree_branch: str = ""
    worktree_kind: Literal["worktree", "shared"] = "shared"
    organization_snapshot: Organization | None = None
    revision: Annotated[int, Field(ge=1)] = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    resolved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class InstanceDraft(OrganizationContract):
    """把组织模板安装到工作区时提交的草稿。"""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    organization_id: str
    workspace_id: str

    @model_validator(mode="after")
    def strip_name(self) -> Self:
        """去掉实例名称空白并要求非空。"""
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("请填写组织实例名称")
        return self


class InstanceUpgrade(OrganizationContract):
    """把组织实例显式升级到组织模板的新版本。"""

    organization_revision: Annotated[int, Field(ge=1)]
