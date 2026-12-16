# 定义组织运行、节点访问、交接、会话上下文和产物契约。
# @author tianjun
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from asomforge.agent.contracts import AgentCard
from asomforge.organization.contracts import AgentNode, Organization

RunStatus = Literal[
    "running",
    "waiting_input",
    "waiting_review",
    "waiting_limit",
    "interrupted",
    "succeeded",
    "failed",
    "canceled",
]
NodeRunStatus = Literal[
    "pending",
    "running",
    "waiting_input",
    "waiting_review",
    "handed_off",
    "succeeded",
    "failed",
    "canceled",
    "interrupted",
]
AttemptStatus = Literal[
    "running", "waiting_input", "interrupted", "succeeded", "failed", "canceled"
]
MessageRole = Literal["system", "user", "assistant", "tool"]
RequestKind = Literal["question", "permission"]
ReviewAction = Literal["approve", "changes"]
ReviewStatus = Literal["pending", "approved", "changes"]
RequestStatus = Literal["pending", "answered", "canceled"]
PermissionAction = Literal["allow", "deny", "allow_for_session"]
ArtifactFormat = Literal["text"]
InboxKind = Literal["request", "review", "limit", "failed"]
ConversationKind = Literal["node", "chat"]
HandoffStatus = Literal["proposed", "pending", "consumed", "canceled"]
ChatTurnStatus = Literal[
    "running", "waiting_input", "succeeded", "failed", "canceled", "interrupted"
]

HandoffProposer = Callable[[str, str, list[str]], Awaitable[str]]


class ExecutionContract(BaseModel):
    """执行模块的严格 Pydantic 基类。"""

    model_config = ConfigDict(extra="forbid")


class Run(ExecutionContract):
    """某个工作区组织实例的一次完整运行。"""

    id: str
    organization_id: str
    organization_revision: int
    instance_id: str
    workspace_id: str = ""
    title: str
    input: str
    status: RunStatus
    workspace_path: str = ""
    workspace_branch: str = ""
    workspace_kind: Literal["worktree", "shared"] = "worktree"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None
    auto_recovered: bool = False


class NodeRun(ExecutionContract):
    """某个节点在一次 Run 中的一次激活访问记录。"""

    id: str
    run_id: str
    node_id: str
    visit_no: int = 1
    conversation_id: str = ""
    name: str
    status: NodeRunStatus
    attempt_count: int = 0
    current_attempt_id: str | None = None
    input_artifact_id: str | None = None
    output_artifact_id: str | None = None
    review_status: ReviewStatus | None = None
    review_feedback: str = ""
    reviewed_at: datetime | None = None
    limit_pause: dict | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    finished_at: datetime | None = None


class Handoff(ExecutionContract):
    """源节点访问向某个下游节点提出的一次交接。"""

    id: str
    run_id: str
    source_node_run_id: str
    source_node_id: str
    target_node_id: str
    summary: str
    inputs: list[str] = Field(default_factory=list)
    artifact_id: str = ""
    target_node_run_id: str = ""
    status: HandoffStatus
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Attempt(ExecutionContract):
    """节点访问中的一次实际执行尝试。"""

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
    conversation_id: str = ""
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
    """节点正式提交的自由文本产物索引。"""

    id: str
    run_id: str
    node_run_id: str
    attempt_id: str
    format: ArtifactFormat = "text"
    path: str
    size: int
    sha256: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Conversation(ExecutionContract):
    """某个工作区中的持久对话线程，节点线程或独立聊天。"""

    id: str
    kind: ConversationKind = "node"
    workspace_id: str
    instance_id: str = ""
    node_id: str = ""
    title: str
    agent_profile_id: str = ""
    agent_name: str = ""
    last_run_id: str = ""
    session_id: str = ""
    status: str = ""
    message_count: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ConversationDetail(ExecutionContract):
    """对话线程及其全部消息。"""

    conversation: Conversation
    messages: list[Message]


class ChatTurn(ExecutionContract):
    """独立聊天中的一轮用户输入及其执行状态。"""

    id: str
    conversation_id: str
    status: ChatTurnStatus
    session_id: str = ""
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None


class ChatMessage(ExecutionContract):
    """独立聊天中的一条消息，不归属 Run 或节点。"""

    id: str
    conversation_id: str
    turn_id: str
    seq: int
    role: MessageRole
    content: str
    tool_name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict] | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ChatRequest(ExecutionContract):
    """聊天回合中等待用户处理的提问或权限请求。"""

    id: str
    conversation_id: str
    turn_id: str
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


class ChatDetail(ExecutionContract):
    """独立对话的线程、消息、回合历史和当前请求。"""

    conversation: Conversation
    messages: list[ChatMessage]
    turns: list[ChatTurn] = Field(default_factory=list)
    pending_request: ChatRequest | None = None


class ChatCreate(ExecutionContract):
    """在一个工作区中创建与 Agent 配置的独立对话。"""

    workspace_id: Annotated[str, Field(min_length=1)]
    agent_profile_id: Annotated[str, Field(min_length=1)]
    title: str = Field(default="", max_length=120)


class ChatSend(ExecutionContract):
    """向独立对话发送一条用户消息。"""

    text: Annotated[str, Field(min_length=1)]


class InboxItem(ExecutionContract):
    """需要用户处理的一条运行事项。"""

    id: str
    kind: InboxKind
    request_kind: RequestKind | None = None
    run_id: str
    node_run_id: str
    workspace_id: str = ""
    workspace_name: str = ""
    instance_id: str = ""
    run_title: str
    node_name: str
    prompt: str = ""
    created_at: datetime


class RunEvent(ExecutionContract):
    """用于 SSE 的事件记录。"""

    seq: int
    run_id: str
    node_run_id: str | None = None
    type: str
    payload: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RunCreate(ExecutionContract):
    """在组织实例上启动一次 Run 的请求。"""

    title: str | None = Field(default=None, max_length=120)
    input: Annotated[str, Field(min_length=1)]


class AnswerRequest(ExecutionContract):
    """回答运行时问题或权限请求的请求。"""

    request_id: Annotated[str, Field(min_length=1)]
    answers: list[str] = Field(default_factory=list)
    text: str = ""
    action: PermissionAction | None = None


class ReviewRequest(ExecutionContract):
    """节点完成后的验收决定。"""

    action: ReviewAction
    feedback: str = ""


class RunSummary(ExecutionContract):
    """组织实例任务列表使用的运行摘要。"""

    id: str
    organization_id: str
    instance_id: str
    workspace_id: str = ""
    title: str
    status: RunStatus
    visit_count: int = 0
    handoff_count: int = 0
    created_at: datetime
    finished_at: datetime | None = None


class RunDetail(ExecutionContract):
    """运行详情接口的完整响应。"""

    run: Run
    organization: Organization | None = None
    cards: dict[str, AgentCard] = Field(default_factory=dict)
    nodes: list[NodeRun]
    handoffs: list[Handoff] = Field(default_factory=list)
    attempts: list[Attempt] = Field(default_factory=list)
    messages: list[Message]
    conversations: list[Conversation] = Field(default_factory=list)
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
    child_cards: dict[str, AgentCard] = field(default_factory=dict)
    sender_card: AgentCard | None = None
    propose_handoff: HandoffProposer | None = None
    session_sink: Callable[[str], Awaitable[None]] | None = None


@dataclass
class AgentRunResult:
    """一次节点会话的最终结论。"""

    status: Literal["completed", "failed", "interrupted"]
    final_text: str = ""
    messages: list[AgentMessage] = field(default_factory=list)
    error: str = ""
    session_id: str = ""
