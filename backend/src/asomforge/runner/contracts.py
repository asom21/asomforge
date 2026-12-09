# 定义运行记录、运行时请求、会话上下文和产物契约。
# @author tianjun
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from asomforge.workflow.contracts import AgentNode, Workflow

RunStatus = Literal["running", "waiting_input", "interrupted", "succeeded", "failed", "canceled"]
NodeRunStatus = Literal[
    "pending",
    "ready",
    "running",
    "waiting_input",
    "interrupted",
    "succeeded",
    "failed",
    "canceled",
]
AttemptStatus = Literal[
    "running", "waiting_input", "interrupted", "succeeded", "failed", "canceled"
]
MessageRole = Literal["system", "user", "assistant", "tool"]
RequestKind = Literal["question", "permission"]
RequestStatus = Literal["pending", "answered", "canceled"]
PermissionAction = Literal["allow", "deny", "allow_for_session"]
ArtifactFormat = Literal["text", "json"]


class ExecutionContract(BaseModel):
    """执行模块的严格 Pydantic 基类。"""

    model_config = ConfigDict(extra="forbid")


class Run(ExecutionContract):
    """一次 Workflow 执行的完整记录。"""

    id: str
    workflow_id: str
    workflow_revision: int
    title: str
    input: str
    status: RunStatus
    workspace_path: str = ""
    workspace_mode: Literal["worktree", "shared"] = "worktree"
    workspace_branch: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None


class NodeRun(ExecutionContract):
    """某个节点在一次 Run 中的执行记录。"""

    id: str
    run_id: str
    node_id: str
    name: str
    order_index: int = 0
    status: NodeRunStatus
    attempt_count: int = 0
    current_attempt_id: str | None = None
    input_artifact_id: str | None = None
    output_artifact_id: str | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    finished_at: datetime | None = None


class Attempt(ExecutionContract):
    """节点的一次实际执行尝试。"""

    id: str
    node_run_id: str
    attempt_no: int
    platform: str
    session_id: str = ""
    status: AttemptStatus
    config_refs: dict = Field(default_factory=dict)
    message_count: int = 0
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None
    error: str | None = None


class Message(ExecutionContract):
    """节点执行中的一条消息。"""

    id: str
    run_id: str
    node_run_id: str
    attempt_id: str
    seq: int
    role: MessageRole
    content: str
    tool_name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict] | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RuntimeOption(ExecutionContract):
    """运行时请求中的一个选项。"""

    id: str
    label: str
    description: str = ""


class RuntimeRequest(ExecutionContract):
    """等待用户处理的问题或权限请求。"""

    id: str
    run_id: str
    node_run_id: str
    attempt_id: str
    request_id: str
    kind: RequestKind
    prompt: str
    options: list[RuntimeOption] = Field(default_factory=list)
    multiple: bool = False
    allow_custom: bool = True
    status: RequestStatus
    answer: dict | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    answered_at: datetime | None = None


class Artifact(ExecutionContract):
    """节点正式提交的产物索引。"""

    id: str
    run_id: str
    node_run_id: str
    attempt_id: str
    format: ArtifactFormat
    path: str
    size: int
    sha256: str
    contract: dict | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RunEvent(ExecutionContract):
    """用于 SSE 的事件记录。"""

    seq: int
    run_id: str
    node_run_id: str | None = None
    type: str
    payload: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RunCreate(ExecutionContract):
    """启动一次 Run 的请求。"""

    title: str | None = Field(default=None, max_length=120)
    input: Annotated[str, Field(min_length=1)]


class AnswerRequest(ExecutionContract):
    """回答运行时问题或权限请求的请求。"""

    request_id: Annotated[str, Field(min_length=1)]
    answers: list[str] = Field(default_factory=list)
    text: str = ""
    action: PermissionAction | None = None


class RunSummary(ExecutionContract):
    """工作区任务列表使用的运行摘要。"""

    id: str
    workflow_id: str
    title: str
    status: RunStatus
    created_at: datetime
    finished_at: datetime | None = None


class RunDetail(ExecutionContract):
    """运行详情接口的完整响应。"""

    run: Run
    workflow: Workflow | None = None
    nodes: list[NodeRun]
    attempts: list[Attempt] = Field(default_factory=list)
    messages: list[Message]
    artifacts: list[Artifact]
    requests: list[RuntimeRequest] = Field(default_factory=list)
    pending_request: RuntimeRequest | None = None


class SessionRequest(ExecutionContract):
    """适配器交给平台的运行时请求。"""

    request_id: str
    kind: RequestKind
    prompt: str
    options: list[RuntimeOption] = Field(default_factory=list)
    multiple: bool = False
    allow_custom: bool = True


class SessionAnswer(ExecutionContract):
    """平台交给适配器的运行时回答。"""

    answers: list[str] = Field(default_factory=list)
    text: str = ""
    action: PermissionAction | None = None


@dataclass
class AgentMessage:
    """Agent 运行时返回的一条消息。"""

    role: MessageRole
    content: str
    tool_name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict] = field(default_factory=list)


@dataclass
class NodeContext:
    """一次节点执行所需的解析后配置。"""

    run_id: str
    node_run_id: str
    attempt_id: str
    node: AgentNode
    platform: str
    workspace_path: str
    input_text: str
    system_prompt: str
    model: str
    permission_mode: str
    allow_questions: bool
    skill_files: dict[str, bytes] = field(default_factory=dict)
    session_id: str = ""


@dataclass
class AgentRunResult:
    """一次节点会话的最终结论。"""

    status: Literal["completed", "failed", "interrupted"]
    final_text: str = ""
    messages: list[AgentMessage] = field(default_factory=list)
    error: str = ""
    session_id: str = ""
