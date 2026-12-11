# 调度有向图 Workflow、维护运行时请求并调用平台 CLI 适配器。
# @author tianjun
import asyncio
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.runner.artifacts import ArtifactStore
from asomforge.runner.contracts import (
    AgentMessage,
    AnswerRequest,
    Artifact,
    Attempt,
    Conversation,
    Message,
    NodeContext,
    NodeRun,
    ReviewRequest,
    Run,
    RunCreate,
    RunDetail,
    RuntimeRequest,
    SessionAnswer,
    SessionRequest,
)
from asomforge.runner.ports import AgentRunner
from asomforge.runner.store import RunStore
from asomforge.runner.workspace import prepare_workspace
from asomforge.workflow.contracts import (
    AgentNode,
    Edge,
    HandoffContract,
    Workflow,
    normalize_workflow_data,
)
from asomforge.workflow.service import WorkflowService
from asomforge.workspace.contracts import Workspace
from asomforge.workspace.service import WorkspaceService

RESUME_PROMPT = "继续之前未完成的任务，并给出最终结果。"
logger = logging.getLogger(__name__)


class RunEngine:
    """执行单起点有向图 Workflow，并把 CLI 会话的提问转交给界面回答。"""

    def __init__(
        self,
        store: RunStore,
        workflows: WorkflowService,
        configurations: ConfigurationService,
        artifacts: ArtifactStore,
        runner_factory: Callable[[str], AgentRunner],
        workspace_root: Path,
        workspaces: WorkspaceService,
    ):
        """注入运行仓储、配置服务、产物存储、适配器工厂和工作区服务。"""
        self.store = store
        self.workflows = workflows
        self.configurations = configurations
        self.artifacts = artifacts
        self.runner_factory = runner_factory
        self.workspace_root = workspace_root
        self.workspaces = workspaces
        self.tasks: dict[str, asyncio.Task] = {}
        self.pending: dict[str, asyncio.Future[SessionAnswer]] = {}

    async def start_run(self, workflow_id: str, request: RunCreate) -> Run:
        """解析执行工作区并启动一个后台 Run。"""
        workflow = self.workflows.get(workflow_id)
        self.workflows.validate_resources(workflow)
        workflow = self.workflows.resolve_agents(workflow)
        workspace_record = self.workspaces.resolve_for_run(
            request.workspace_id, workflow.workspace_path, workflow.workspace_mode
        )
        ordered = workflow.ordered()
        now = datetime.now(UTC)
        run = Run(
            id=str(uuid4()),
            workflow_id=workflow.id,
            workflow_revision=workflow.revision,
            title=(request.title or request.input.strip()[:40] or "未命名运行"),
            input=request.input,
            status="running",
            workspace_id=workspace_record.id,
            created_at=now,
            started_at=now,
        )
        workspace = await prepare_workspace(
            self.workspace_root, run.id, workspace_record.root_path, workspace_record.mode
        )
        run = run.model_copy(
            update={
                "workspace_path": str(workspace.path),
                "workspace_mode": workspace.mode,
                "workspace_branch": workspace.branch,
            }
        )
        reused = await self._reused_conversations(request, workflow, workspace_record.id)
        nodes = []
        conversations = []
        for index, node in enumerate(ordered):
            conversation_id = reused.get(node.id, "")
            if not conversation_id:
                conversation = Conversation(
                    id=str(uuid4()),
                    workspace_id=workspace_record.id,
                    workflow_id=workflow.id,
                    node_id=node.id,
                    title=f"{workflow.name} · {node.name}",
                    agent_profile_id=node.profile_id,
                    agent_name=node.name,
                    last_run_id=run.id,
                    created_at=now,
                    updated_at=now,
                )
                conversations.append(conversation)
                conversation_id = conversation.id
            nodes.append(
                NodeRun(
                    id=str(uuid4()),
                    run_id=run.id,
                    node_id=node.id,
                    conversation_id=conversation_id,
                    name=node.name,
                    order_index=index,
                    status="pending",
                    created_at=now,
                )
            )
        await self.store.create_run(run, nodes, workflow.model_dump_json(), conversations)
        await self._event(run.id, None, "run.updated", {"status": run.status})
        self._spawn(run.id, self._run_from(run.id, None))
        return run

    async def _reused_conversations(
        self, request: RunCreate, workflow: Workflow, workspace_id: str
    ) -> dict[str, str]:
        """校验来源运行并返回按节点复用的对话线程。"""
        if not request.continue_run_id:
            return {}
        source = await self.store.get_run(request.continue_run_id)
        if source.status in ("running", "waiting_input", "waiting_review"):
            raise ConfigurationError("运行尚未结束，暂不能复用其对话", 409)
        if source.workflow_id != workflow.id:
            raise ConfigurationError("只能复用同一流程模板的历史对话", 409)
        if source.workspace_id != workspace_id:
            raise ConfigurationError("只能复用同一工作区中的历史对话", 409)
        reused = {
            node.node_id: node.conversation_id
            for node in await self.store.get_node_runs(source.id)
            if node.conversation_id
        }
        if not reused:
            raise ConfigurationError("该运行没有可复用的对话线程", 409)
        return reused

    async def detail(self, run_id: str) -> RunDetail:
        """组装运行详情、请求历史和固定定义。"""
        run = await self.store.get_run(run_id)
        return RunDetail(
            run=run,
            workflow=await self._workflow_for(run),
            nodes=await self.store.get_node_runs(run_id),
            attempts=await self.store.list_attempts(run_id),
            messages=await self.store.list_messages(run_id),
            conversations=await self.store.list_run_conversations(run_id),
            artifacts=await self.store.list_artifacts(run_id),
            requests=await self.store.list_requests(run_id),
            pending_request=await self.store.get_pending_request(run_id),
        )

    async def answer(self, run_id: str, request: AnswerRequest) -> RuntimeRequest:
        """把界面回答交给仍在等待的 CLI 会话。"""
        run = await self.store.get_run(run_id)
        request_record = await self.store.get_request(run_id, request.request_id)
        if request_record.status != "pending":
            raise ConfigurationError("请求已处理", 409)
        future = self.pending.get(request.request_id)
        if future is None or future.done():
            raise ConfigurationError("会话已结束，无法回答该请求；可重试节点", 409)
        answered = await self.store.answer_request(
            request_record.id,
            {
                "answers": request.answers,
                "text": request.text,
                "action": request.action,
            },
        )
        await self._resume_node_status(
            run.id,
            request_record.node_run_id,
            request_record.attempt_id,
            request_record.request_id,
        )
        if not future.done():
            future.set_result(
                SessionAnswer(answers=request.answers, text=request.text, action=request.action)
            )
        return answered

    async def review(self, run_id: str, node_run_id: str, request: ReviewRequest) -> None:
        """处理待确认节点：通过后继续，或带反馈在同一会话中重做。"""
        run = await self.store.get_run(run_id)
        node_run = await self.store.get_node_run(node_run_id)
        if node_run.run_id != run.id:
            raise ConfigurationError("节点运行不属于该 Run", 404)
        if node_run.status != "waiting_review" or run.status != "waiting_review":
            raise ConfigurationError("该节点不在待确认状态", 409)
        now = datetime.now(UTC)
        if request.action == "approve":
            await self.store.update_node_run(
                node_run.id,
                status="succeeded",
                review_status="approved",
                reviewed_at=now,
                finished_at=now,
                error=None,
            )
            await self.store.update_run(run.id, status="running", error=None, finished_at=None)
            await self._event(run.id, node_run.id, "node.updated", {"status": "succeeded"})
            await self._event(run.id, None, "run.updated", {"status": "running"})
            self._spawn(run.id, self._run_from(run.id, None))
            return

        feedback = request.feedback.strip()
        if not feedback:
            raise ConfigurationError("要求修改时请填写反馈", 422)
        session_id = ""
        if node_run.current_attempt_id:
            session_id = (await self.store.get_attempt(node_run.current_attempt_id)).session_id
        await self.store.update_node_run(
            node_run.id,
            status="running",
            review_status="changes",
            review_feedback=feedback,
            reviewed_at=now,
            finished_at=None,
            error=None,
        )
        await self.store.update_run(run.id, status="running", error=None, finished_at=None)
        await self._event(run.id, node_run.id, "node.updated", {"status": "running"})
        await self._event(run.id, None, "run.updated", {"status": "running"})
        self._spawn(run.id, self._run_from(run.id, node_run.node_id, session_id, feedback))

    async def retry(self, run_id: str, node_run_id: str) -> None:
        """为失败节点创建新的执行尝试。"""
        run = await self.store.get_run(run_id)
        node_run = await self.store.get_node_run(node_run_id)
        if node_run.run_id != run.id:
            raise ConfigurationError("节点运行不属于该 Run", 404)
        if node_run.status != "failed":
            raise ConfigurationError("只有失败节点可以重试", 409)
        await self.store.update_run(run.id, status="running", error=None, finished_at=None)
        await self.store.update_node_run(node_run.id, status="ready", error=None, finished_at=None)
        await self._event(run.id, node_run.id, "run.updated", {"status": "running"})
        await self._event(run.id, node_run.id, "node.updated", {"status": "ready"})
        self._spawn(run.id, self._run_from(run.id, node_run.node_id))

    async def resume(self, run_id: str) -> None:
        """用原生会话 ID 手动恢复被应用停止中断的 Run。"""
        run = await self.store.get_run(run_id)
        if run.status != "interrupted":
            raise ConfigurationError("只有已中断的运行可以恢复", 409)
        workflow = await self._workflow_for(run)
        if workflow is None:
            raise ConfigurationError("流程定义不存在，无法恢复运行")
        self.workflows.validate_resources(workflow, require_profiles=False)
        if not run.workspace_path or not Path(run.workspace_path).is_dir():
            record = self._workspace_record(run, workflow)
            workspace = await prepare_workspace(
                self.workspace_root, run.id, record.root_path, record.mode
            )
            await self.store.update_run(
                run.id,
                workspace_id=record.id,
                workspace_path=str(workspace.path),
                workspace_mode=workspace.mode,
                workspace_branch=workspace.branch,
            )
        node_runs = {item.node_id: item for item in await self.store.get_node_runs(run.id)}
        target = next(
            (
                node
                for node in workflow.ordered()
                if node.id in node_runs
                and node_runs[node.id].status not in ("succeeded", "skipped", "canceled")
            ),
            None,
        )
        if target is None:
            raise ConfigurationError("没有需要恢复的节点", 409)
        node_run = node_runs[target.id]
        session_id = ""
        if node_run.current_attempt_id:
            session_id = (await self.store.get_attempt(node_run.current_attempt_id)).session_id
        for item in node_runs.values():
            if item.id == node_run.id or item.status in ("succeeded", "skipped", "canceled"):
                continue
            if item.status in ("running", "waiting_input", "interrupted"):
                await self.store.update_node_run(item.id, status="pending", finished_at=None)
        await self.store.update_run(run.id, status="running", error=None, finished_at=None)
        await self.store.update_node_run(node_run.id, status="ready", error=None, finished_at=None)
        await self._event(run.id, node_run.id, "run.updated", {"status": "running"})
        await self._event(run.id, node_run.id, "node.updated", {"status": "ready"})
        self._spawn(run.id, self._run_from(run.id, node_run.node_id, session_id))

    async def cancel(self, run_id: str) -> None:
        """取消 Run，停止后台任务并取消待处理请求。"""
        run = await self.store.get_run(run_id)
        if run.status in ("succeeded", "failed", "canceled"):
            return
        task = self.tasks.get(run_id)
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        now = datetime.now(UTC)
        for node_run in await self.store.get_node_runs(run_id):
            if node_run.status in (
                "running",
                "waiting_input",
                "waiting_review",
                "ready",
                "pending",
            ):
                await self.store.update_node_run(node_run.id, status="canceled", finished_at=now)
                if node_run.current_attempt_id:
                    await self.store.update_attempt(
                        node_run.current_attempt_id, status="canceled", finished_at=now
                    )
        await self.store.cancel_pending_requests(run_id)
        await self.store.update_run(run_id, status="canceled", finished_at=now)
        await self._event(run_id, None, "run.canceled", {"status": "canceled"})

    async def recover_interrupted(self) -> int:
        """自动恢复应用停止前中断且保存了原生会话的 Run，每个 Run 只尝试一次。"""
        recovered = 0
        for run in await self.store.list_interrupted_runs():
            workflow = await self._workflow_for(run)
            if workflow is None:
                continue
            node_runs = {item.node_id: item for item in await self.store.get_node_runs(run.id)}
            target = next(
                (
                    node_runs[node.id]
                    for node in workflow.ordered()
                    if node.id in node_runs
                    and node_runs[node.id].status not in ("succeeded", "canceled")
                ),
                None,
            )
            if target is None or not target.current_attempt_id:
                continue
            attempt = await self.store.get_attempt(target.current_attempt_id)
            if not attempt.session_id:
                continue
            await self.store.update_run(run.id, auto_recovered=1)
            try:
                await self.resume(run.id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("自动恢复运行失败：%s", run.id)
                continue
            recovered += 1
        return recovered

    async def shutdown(self) -> None:
        """停止后台任务并把未完成的运行标记为中断。"""
        tasks = [task for task in self.tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.tasks.clear()
        self.pending.clear()
        await self.store.interrupt_unfinished()

    async def _run_from(
        self,
        run_id: str,
        node_id: str | None,
        session_id: str = "",
        feedback: str = "",
    ) -> None:
        """按图推进链路，并处理未捕获异常。"""
        try:
            run = await self.store.get_run(run_id)
            workflow = await self._workflow_for(run)
            if workflow is None:
                raise ConfigurationError("流程定义不存在，无法继续运行")
            await self._execute_graph(run, workflow, node_id, session_id, feedback)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self._fail_run(run_id, error)

    def _workspace_record(self, run: Run, workflow: Workflow) -> Workspace:
        """读取 Run 绑定的工作区，旧记录回退到流程遗留目录或默认工作区。"""
        if run.workspace_id:
            return self.workspaces.get(run.workspace_id)
        return self.workspaces.resolve_for_run(
            None, workflow.workspace_path, workflow.workspace_mode
        )

    async def _workflow_for(self, run: Run) -> Workflow | None:
        """优先返回 Run 启动时的定义，旧记录回退到当前文件。"""
        snapshot = await self.store.get_run_snapshot(run.id)
        if snapshot is not None:
            return Workflow.model_validate(normalize_workflow_data(snapshot))
        try:
            return self.workflows.get(run.workflow_id)
        except ConfigurationError as error:
            if error.status == 404:
                return None
            raise

    async def _execute_graph(
        self,
        run: Run,
        workflow: Workflow,
        start_node_id: str | None = None,
        session_id: str = "",
        feedback: str = "",
    ) -> None:
        """并发推进就绪节点，直到完成、失败或挂起等待确认。"""
        forced = start_node_id
        while True:
            current = await self.store.get_run(run.id)
            if current.status in ("failed", "interrupted", "canceled"):
                return
            node_runs = {item.node_id: item for item in await self.store.get_node_runs(run.id)}
            ready, skipped, waiting = await self._next_ready(workflow, node_runs)
            if skipped:
                now = datetime.now(UTC)
                for item in skipped:
                    await self.store.update_node_run(item.id, status="skipped", finished_at=now)
                    await self._event(run.id, item.id, "node.updated", {"status": "skipped"})
                continue
            params: dict[str, tuple[str, str]] = {}
            if forced is not None:
                node = next((item for item in workflow.ordered() if item.id == forced), None)
                if node is None:
                    raise ConfigurationError("节点已不在当前流程中，无法继续运行")
                node_run = node_runs.get(node.id)
                forced = None
                if node_run is None or node_run.status in ("succeeded", "skipped", "canceled"):
                    continue
                ready = [node]
                params[node.id] = (session_id, feedback)
            if not ready:
                if waiting:
                    return
                unresolved = [
                    item
                    for item in node_runs.values()
                    if item.status not in ("succeeded", "skipped", "canceled")
                ]
                if unresolved:
                    raise ConfigurationError("没有可执行节点，流程状态不完整")
                now = datetime.now(UTC)
                await self.store.update_run(run.id, status="succeeded", finished_at=now, error=None)
                await self._event(run.id, None, "run.updated", {"status": "succeeded"})
                await self._event(run.id, None, "run.completed", {"status": "succeeded"})
                return
            outcomes = await self._execute_ready(run, workflow, ready, node_runs, params)
            if any(outcome != "completed" for outcome in outcomes):
                return

    async def _next_ready(
        self, workflow: Workflow, node_runs: dict[str, NodeRun]
    ) -> tuple[list[AgentNode], list[NodeRun], bool]:
        """计算可执行节点、应跳过节点以及是否仍有待确认节点。"""
        ready: list[AgentNode] = []
        skipped: list[NodeRun] = []
        waiting = False
        for node in workflow.ordered():
            node_run = node_runs.get(node.id)
            if node_run is None:
                continue
            if node_run.status in ("succeeded", "skipped", "canceled"):
                continue
            if node_run.status in ("running", "waiting_input", "waiting_review"):
                waiting = waiting or node_run.status == "waiting_review"
                continue
            incoming = workflow.incoming_edges(node.id)
            if not incoming:
                ready.append(node)
                continue
            sources = [(edge, node_runs.get(edge.source)) for edge in incoming]
            if any(
                source is None or source.status not in ("succeeded", "skipped", "canceled")
                for _, source in sources
            ):
                continue
            active = False
            for edge, source in sources:
                if source.status != "succeeded":
                    continue
                if await self._edge_active(edge, source):
                    active = True
                    break
            if active:
                ready.append(node)
            else:
                skipped.append(node_run)
        return ready, skipped, waiting

    async def _edge_active(self, edge: Edge, source_run: NodeRun) -> bool:
        """判断源节点成功后这条边是否按条件激活。"""
        if edge.condition is None:
            return True
        if not source_run.output_artifact_id:
            return False
        artifact = await self.store.get_artifact(source_run.run_id, source_run.output_artifact_id)
        try:
            data = json.loads(self.artifacts.read(artifact.path))
        except ValueError:
            return False
        value: Any = data
        for part in edge.condition.field.split("."):
            if not isinstance(value, dict) or part not in value:
                return False
            value = value[part]
        return _condition_text(value) == edge.condition.equals

    async def _execute_ready(
        self,
        run: Run,
        workflow: Workflow,
        nodes: list[AgentNode],
        node_runs: dict[str, NodeRun],
        params: dict[str, tuple[str, str]],
    ) -> list[str]:
        """并发执行一批就绪节点，保留每个节点的执行结论。"""

        async def execute(node: AgentNode) -> str:
            """执行一个节点并返回结论。"""
            session_id, feedback = params.get(node.id, ("", ""))
            return await self._execute_node(
                run, workflow, node, node_runs[node.id], session_id, feedback
            )

        return list(await asyncio.gather(*(execute(node) for node in nodes)))

    async def _execute_node(
        self,
        run: Run,
        workflow: Workflow,
        node: AgentNode,
        node_run: NodeRun,
        session_id: str = "",
        feedback: str = "",
    ) -> str:
        """执行单个节点并返回完成、待确认、中断或失败。"""
        now = datetime.now(UTC)
        await self.store.update_node_run(node_run.id, status="running", started_at=now, error=None)
        await self._event(run.id, node_run.id, "node.updated", {"status": "running"})

        attempt_no = node_run.attempt_count + 1
        attempt = Attempt(
            id=str(uuid4()),
            node_run_id=node_run.id,
            attempt_no=attempt_no,
            platform=node.platform,
            session_id=session_id,
            status="running",
            started_at=now,
        )
        await self.store.create_attempt(attempt)
        await self.store.update_node_run(
            node_run.id, attempt_count=attempt_no, current_attempt_id=attempt.id
        )
        await self._event(run.id, node_run.id, "attempt.started", {"attempt_id": attempt.id})

        async def emit(message: AgentMessage) -> None:
            """把适配器消息追加为运行事件和持久消息。"""
            await self._store_message(run, node_run, attempt, message)

        async def ask(request: SessionRequest) -> SessionAnswer:
            """保存运行时请求并等待界面回答。"""
            return await self._ask(run, node_run, attempt, request)

        try:
            runner = self.runner_factory(node.platform)
            if feedback:
                await emit(AgentMessage(role="user", content=feedback))
            context = await self._build_context(
                run, workflow, node, node_run, attempt, session_id, feedback
            )
            result = await runner.run(context, emit, ask)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self._fail_node(run, node_run, attempt, _safe_message(error))
            return "failed"

        for message in result.messages:
            await emit(message)
        if result.session_id:
            await self.store.update_attempt(attempt.id, session_id=result.session_id)

        if result.status == "interrupted":
            await self._interrupt_node(run, node_run, attempt, result.error)
            return "interrupted"
        if result.status == "failed":
            await self._fail_node(run, node_run, attempt, result.error or "节点执行失败")
            return "failed"
        if not result.final_text.strip():
            await self._fail_node(run, node_run, attempt, "节点没有产生最终文本")
            return "failed"
        current = await self.store.get_run(run.id)
        if current.status in ("failed", "canceled", "interrupted"):
            await self.store.update_node_run(
                node_run.id, status="canceled", finished_at=datetime.now(UTC)
            )
            await self._event(run.id, node_run.id, "node.updated", {"status": "canceled"})
            return "canceled"
        return await self._complete_node(run, workflow, node, node_run, attempt, result.final_text)

    async def _ask(
        self, run: Run, node_run: NodeRun, attempt: Attempt, request: SessionRequest
    ) -> SessionAnswer:
        """持久化请求、切换等待状态，并挂起直到收到回答。"""
        record = RuntimeRequest(
            id=str(uuid4()),
            run_id=run.id,
            node_run_id=node_run.id,
            attempt_id=attempt.id,
            request_id=request.request_id,
            kind=request.kind,
            prompt=request.prompt,
            options=request.options,
            multiple=request.multiple,
            allow_custom=request.allow_custom,
            status="pending",
        )
        await self.store.add_request(record)
        await self.store.update_attempt(attempt.id, status="waiting_input")
        await self.store.update_node_run(node_run.id, status="waiting_input")
        await self.store.update_run(run.id, status="waiting_input")
        await self._event(
            run.id,
            node_run.id,
            "request.asked",
            {
                "request_id": record.request_id,
                "kind": record.kind,
                "prompt": record.prompt,
                "options": [option.model_dump() for option in record.options],
            },
        )
        await self._event(run.id, node_run.id, "node.updated", {"status": "waiting_input"})
        await self._event(run.id, None, "run.updated", {"status": "waiting_input"})

        future: asyncio.Future[SessionAnswer] = asyncio.get_running_loop().create_future()
        self.pending[record.request_id] = future
        try:
            return await future
        finally:
            self.pending.pop(record.request_id, None)

    async def _resume_node_status(
        self, run_id: str, node_run_id: str, attempt_id: str, request_id: str
    ) -> None:
        """回答后把 Run、节点和尝试切回执行中。"""
        await self.store.update_attempt(attempt_id, status="running")
        await self.store.update_node_run(node_run_id, status="running")
        await self.store.update_run(run_id, status="running", error=None)
        await self._event(run_id, node_run_id, "request.answered", {"request_id": request_id})
        await self._event(run_id, node_run_id, "node.updated", {"status": "running"})
        await self._event(run_id, None, "run.updated", {"status": "running"})

    async def _complete_node(
        self,
        run: Run,
        workflow: Workflow,
        node: AgentNode,
        node_run: NodeRun,
        attempt: Attempt,
        final_text: str,
    ) -> str:
        """写入产物，并按节点策略等待确认或直接完成。"""
        outgoing = workflow.outgoing_edges(node.id)
        contract = outgoing[0].contract if outgoing else HandoffContract(format="text")
        try:
            path, size, sha256, contract_data = self.artifacts.write(
                run.id, node_run.id, contract.format, final_text, contract
            )
        except Exception as error:
            await self._fail_node(run, node_run, attempt, _safe_message(error))
            return "failed"
        artifact = Artifact(
            id=str(uuid4()),
            run_id=run.id,
            node_run_id=node_run.id,
            attempt_id=attempt.id,
            format=contract.format,
            path=path,
            size=size,
            sha256=sha256,
            contract=contract_data,
        )
        await self.store.add_artifact(artifact)
        now = datetime.now(UTC)
        await self.store.update_attempt(attempt.id, status="succeeded", finished_at=now)
        await self.store.update_node_run(
            node_run.id,
            output_artifact_id=artifact.id,
            error=None,
        )
        await self._event(
            run.id,
            node_run.id,
            "artifact.created",
            {"artifact_id": artifact.id, "format": artifact.format, "path": artifact.path},
        )
        if node.completion_mode == "confirm":
            await self.store.update_node_run(
                node_run.id,
                status="waiting_review",
                review_status="pending",
                review_feedback="",
                reviewed_at=None,
                finished_at=None,
            )
            await self.store.update_run(
                run.id, status="waiting_review", error=None, finished_at=None
            )
            await self._event(run.id, node_run.id, "node.updated", {"status": "waiting_review"})
            await self._event(run.id, None, "run.updated", {"status": "waiting_review"})
            return "waiting_review"
        await self.store.update_node_run(
            node_run.id,
            status="succeeded",
            review_status="approved",
            reviewed_at=now,
            finished_at=now,
            error=None,
        )
        await self._event(run.id, node_run.id, "node.updated", {"status": "succeeded"})
        return "completed"

    async def _build_context(
        self,
        run: Run,
        workflow: Workflow,
        node: AgentNode,
        node_run: NodeRun,
        attempt: Attempt,
        session_id: str,
        feedback: str = "",
    ) -> NodeContext:
        """解析激活的上游产物、节点提示词和 Skill 文件。"""
        incoming = workflow.incoming_edges(node.id)
        if feedback and not session_id and node_run.output_artifact_id:
            previous = await self.store.get_artifact(run.id, node_run.output_artifact_id)
            input_text = (
                f"上一轮结果：\n{self.artifacts.read(previous.path)}\n\n用户反馈：{feedback}"
            )
        elif feedback:
            input_text = feedback
        elif session_id:
            input_text = RESUME_PROMPT
        else:
            sources = {item.node_id: item for item in await self.store.get_node_runs(run.id)}
            active = []
            for edge in incoming:
                source = sources.get(edge.source)
                if source is None or source.status != "succeeded":
                    continue
                if await self._edge_active(edge, source):
                    active.append(source)
            if not active:
                input_text = run.input
            else:
                loaded = []
                for source in active:
                    if not source.output_artifact_id:
                        raise ConfigurationError("上游节点没有可用产物")
                    artifact = await self.store.get_artifact(run.id, source.output_artifact_id)
                    loaded.append((source, self.artifacts.read(artifact.path), artifact))
                if len(loaded) == 1:
                    source, content, artifact = loaded[0]
                    input_text = content
                    await self.store.update_node_run(node_run.id, input_artifact_id=artifact.id)
                else:
                    input_text = "\n\n".join(
                        f"## {source.name}\n{content}" for source, content, _ in loaded
                    )
        outgoing = workflow.outgoing_edges(node.id)
        output_contract = outgoing[0].contract if outgoing else HandoffContract(format="text")
        system_prompt = self._system_prompt(node, output_contract)
        skill_files: dict[str, bytes] = {}
        skill_refs = []
        for skill_id in node.skill_ids:
            resource = self.configurations.repository.get("skills", skill_id)
            package = str(resource.config["skill_name"])
            for relative, content in self.configurations.repository.asset_files(skill_id).items():
                skill_files[f"{package}/{relative}"] = content
            skill_refs.append({"id": resource.id, "revision": resource.revision})
        await self.store.update_attempt_config_refs(
            attempt.id,
            {
                "skills": skill_refs,
                "platform": node.platform,
                "model": node.model,
                "permission_mode": node.permission_mode,
            },
        )
        return NodeContext(
            run_id=run.id,
            node_run_id=node_run.id,
            attempt_id=attempt.id,
            node=node,
            platform=node.platform,
            workspace_path=run.workspace_path,
            input_text=input_text,
            system_prompt=system_prompt,
            model=node.model,
            permission_mode=node.permission_mode,
            allow_questions=node.allow_questions,
            skill_files=skill_files,
            session_id=session_id,
        )

    def _system_prompt(self, node: AgentNode, contract: HandoffContract) -> str:
        """组装节点提示词，Skill 由平台 CLI 按需加载。"""
        parts = [node.prompt.strip()]
        parts.append("## 产物要求")
        if contract.format == "json":
            parts.append("请只输出合法 JSON，不要包裹 Markdown 代码块。")
            if contract.json_schema:
                parts.append(f"JSON Schema：{contract.json_schema}")
        else:
            parts.append("请输出最终文本作为本次产物。")
        return "\n\n".join(parts)

    async def _store_message(
        self, run: Run, node_run: NodeRun, attempt: Attempt, item: AgentMessage
    ) -> None:
        """保存一条适配器消息并广播事件。"""
        message = Message(
            id=str(uuid4()),
            run_id=run.id,
            node_run_id=node_run.id,
            attempt_id=attempt.id,
            conversation_id=node_run.conversation_id,
            seq=0,
            role=item.role,
            content=item.content,
            tool_name=item.tool_name,
            tool_call_id=item.tool_call_id,
            tool_calls=item.tool_calls or None,
        )
        stored = await self.store.add_message(message)
        await self.store.touch_conversation(node_run.conversation_id, run.id)
        count = await self.store.count_messages(attempt.id)
        await self.store.update_attempt(attempt.id, message_count=count)
        await self._event(
            run.id,
            node_run.id,
            "message.created",
            {"message_id": stored.id, "role": stored.role, "seq": stored.seq},
        )

    async def _fail_node(self, run: Run, node_run: NodeRun, attempt: Attempt, message: str) -> None:
        """标记节点和 Run 失败。"""
        now = datetime.now(UTC)
        await self.store.update_attempt(attempt.id, status="failed", finished_at=now, error=message)
        await self.store.update_node_run(
            node_run.id, status="failed", finished_at=now, error=message
        )
        await self.store.update_run(run.id, status="failed", finished_at=now, error=message)
        await self._event(
            run.id, node_run.id, "node.updated", {"status": "failed", "error": message}
        )
        await self._event(run.id, None, "run.failed", {"status": "failed", "error": message})

    async def _interrupt_node(
        self, run: Run, node_run: NodeRun, attempt: Attempt, message: str
    ) -> None:
        """记录节点因会话中断而未完成。"""
        now = datetime.now(UTC)
        await self.store.update_attempt(
            attempt.id, status="interrupted", finished_at=now, error=message
        )
        await self.store.update_node_run(
            node_run.id, status="interrupted", finished_at=now, error=message
        )
        await self.store.update_run(run.id, status="interrupted", finished_at=now, error=message)
        await self._event(
            run.id, node_run.id, "node.updated", {"status": "interrupted", "error": message}
        )
        await self._event(
            run.id, None, "run.interrupted", {"status": "interrupted", "error": message}
        )

    async def _fail_run(self, run_id: str, error: Exception) -> None:
        """处理调度层未捕获的异常并结束未完成节点。"""
        message = _safe_message(error)
        now = datetime.now(UTC)
        for node_run in await self.store.get_node_runs(run_id):
            if node_run.status not in (
                "running",
                "waiting_input",
                "waiting_review",
                "ready",
                "pending",
            ):
                continue
            await self.store.update_node_run(
                node_run.id, status="failed", finished_at=now, error=message
            )
            if node_run.current_attempt_id:
                await self.store.update_attempt(
                    node_run.current_attempt_id, status="failed", finished_at=now, error=message
                )
        await self.store.cancel_pending_requests(run_id)
        await self.store.update_run(run_id, status="failed", finished_at=now, error=message)
        await self._event(run_id, None, "run.failed", {"status": "failed", "error": message})

    def _spawn(self, run_id: str, coroutine) -> None:
        """启动后台任务，只清理当前对应的任务记录。"""
        task = asyncio.create_task(coroutine)
        self.tasks[run_id] = task

        def cleanup(done: asyncio.Task) -> None:
            """任务结束时移除自身，避免覆盖后启动的新任务。"""
            if self.tasks.get(run_id) is done:
                self.tasks.pop(run_id, None)

        task.add_done_callback(cleanup)

    async def _event(
        self, run_id: str, node_run_id: str | None, event_type: str, payload: dict
    ) -> None:
        """写入一条运行事件。"""
        await self.store.add_event(run_id, node_run_id, event_type, payload)


def _condition_text(value: Any) -> str:
    """把 JSON 值转换为条件比较使用的文本。"""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _safe_message(error: Exception) -> str:
    """返回不包含凭据的失败说明，业务错误保留原始消息。"""
    if isinstance(error, ConfigurationError) and error.message:
        return error.message
    return f"节点执行失败：{type(error).__name__}"
