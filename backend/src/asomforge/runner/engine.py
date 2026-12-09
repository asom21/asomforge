# 调度线性 Workflow、维护运行时请求并调用平台 CLI 适配器。
# @author tianjun
import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.runner.artifacts import ArtifactStore
from asomforge.runner.contracts import (
    AgentMessage,
    AnswerRequest,
    Artifact,
    Attempt,
    Message,
    NodeContext,
    NodeRun,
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
    HandoffContract,
    Workflow,
    normalize_workflow_data,
)
from asomforge.workflow.service import WorkflowService

RESUME_PROMPT = "继续之前未完成的任务，并给出最终结果。"


class RunEngine:
    """执行线性 Workflow，并把 CLI 会话的提问转交给界面回答。"""

    def __init__(
        self,
        store: RunStore,
        workflows: WorkflowService,
        configurations: ConfigurationService,
        artifacts: ArtifactStore,
        runner_factory: Callable[[str], AgentRunner],
        workspace_root: Path,
    ):
        """注入运行仓储、配置服务、产物存储、适配器工厂和工作区根目录。"""
        self.store = store
        self.workflows = workflows
        self.configurations = configurations
        self.artifacts = artifacts
        self.runner_factory = runner_factory
        self.workspace_root = workspace_root
        self.tasks: dict[str, asyncio.Task] = {}
        self.pending: dict[str, asyncio.Future[SessionAnswer]] = {}

    async def start_run(self, workflow_id: str, request: RunCreate) -> Run:
        """准备工作区并启动一个后台 Run。"""
        workflow = self.workflows.get(workflow_id)
        if not workflow.workspace_path.strip():
            raise ConfigurationError("请先在流程设置中指定项目工作区")
        self.workflows.validate_resources(workflow)
        ordered = workflow.ordered()
        now = datetime.now(UTC)
        run = Run(
            id=str(uuid4()),
            workflow_id=workflow.id,
            workflow_revision=workflow.revision,
            title=(request.title or request.input.strip()[:40] or "未命名运行"),
            input=request.input,
            status="running",
            created_at=now,
            started_at=now,
        )
        workspace = await prepare_workspace(
            self.workspace_root, run.id, workflow.workspace_path, workflow.workspace_mode
        )
        run = run.model_copy(
            update={
                "workspace_path": str(workspace.path),
                "workspace_mode": workspace.mode,
                "workspace_branch": workspace.branch,
            }
        )
        nodes = [
            NodeRun(
                id=str(uuid4()),
                run_id=run.id,
                node_id=node.id,
                name=node.name,
                order_index=index,
                status="ready" if index == 0 else "pending",
                created_at=now,
            )
            for index, node in enumerate(ordered)
        ]
        await self.store.create_run(run, nodes, workflow.model_dump_json())
        await self._event(run.id, None, "run.updated", {"status": run.status})
        await self._event(run.id, nodes[0].id, "node.updated", {"status": "ready"})
        self._spawn(run.id, self._run_from(run.id, None))
        return run

    async def detail(self, run_id: str) -> RunDetail:
        """组装运行详情、请求历史和固定定义。"""
        run = await self.store.get_run(run_id)
        return RunDetail(
            run=run,
            workflow=await self._workflow_for(run),
            nodes=await self.store.get_node_runs(run_id),
            attempts=await self.store.list_attempts(run_id),
            messages=await self.store.list_messages(run_id),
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
        self.workflows.validate_resources(workflow)
        if not run.workspace_path or not Path(run.workspace_path).is_dir():
            workspace = await prepare_workspace(
                self.workspace_root, run.id, workflow.workspace_path, workflow.workspace_mode
            )
            await self.store.update_run(
                run.id,
                workspace_path=str(workspace.path),
                workspace_mode=workspace.mode,
                workspace_branch=workspace.branch,
            )
        node_runs = {item.node_id: item for item in await self.store.get_node_runs(run.id)}
        target = next(
            (
                node
                for node in workflow.ordered()
                if node_runs[node.id].status not in ("succeeded", "canceled")
            ),
            None,
        )
        if target is None:
            raise ConfigurationError("没有需要恢复的节点", 409)
        node_run = node_runs[target.id]
        session_id = ""
        if node_run.current_attempt_id:
            session_id = (await self.store.get_attempt(node_run.current_attempt_id)).session_id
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
            if node_run.status in ("running", "waiting_input", "ready", "pending"):
                await self.store.update_node_run(node_run.id, status="canceled", finished_at=now)
                if node_run.current_attempt_id:
                    await self.store.update_attempt(
                        node_run.current_attempt_id, status="canceled", finished_at=now
                    )
        await self.store.cancel_pending_requests(run_id)
        await self.store.update_run(run_id, status="canceled", finished_at=now)
        await self._event(run_id, None, "run.canceled", {"status": "canceled"})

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

    async def _run_from(self, run_id: str, node_id: str | None, session_id: str = "") -> None:
        """从起点或指定节点推进链路，并处理未捕获异常。"""
        try:
            run = await self.store.get_run(run_id)
            workflow = await self._workflow_for(run)
            if workflow is None:
                raise ConfigurationError("流程定义不存在，无法继续运行")
            index = 0
            if node_id is not None:
                ordered = workflow.ordered()
                index = next((i for i, node in enumerate(ordered) if node.id == node_id), -1)
                if index < 0:
                    raise ConfigurationError("节点已不在当前流程中，无法继续运行")
            await self._execute_from(run, workflow, index, session_id)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self._fail_run(run_id, error)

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

    async def _execute_from(
        self, run: Run, workflow: Workflow, start_index: int, session_id: str = ""
    ) -> None:
        """从指定节点开始按线性顺序推进。"""
        ordered = workflow.ordered()
        node_runs = {item.node_id: item for item in await self.store.get_node_runs(run.id)}
        for index, node in enumerate(ordered[start_index:], start=start_index):
            node_run = node_runs[node.id]
            if node_run.status == "succeeded":
                continue
            if node_run.status == "canceled":
                return
            resumed = session_id if index == start_index else ""
            outcome = await self._execute_node(run, workflow, node, node_run, resumed)
            if outcome != "completed":
                return
        await self.store.update_run(
            run.id, status="succeeded", finished_at=datetime.now(UTC), error=None
        )
        await self._event(run.id, None, "run.updated", {"status": "succeeded"})
        await self._event(run.id, None, "run.completed", {"status": "succeeded"})

    async def _execute_node(
        self,
        run: Run,
        workflow: Workflow,
        node: AgentNode,
        node_run: NodeRun,
        session_id: str = "",
    ) -> str:
        """执行单个节点并返回 completed、interrupted 或 failed。"""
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
            context = await self._build_context(run, workflow, node, node_run, attempt, session_id)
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
        """写入产物并标记节点成功。"""
        outgoing = workflow.outgoing(node.id)
        contract = outgoing.contract if outgoing else HandoffContract(format="text")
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
        await self.store.update_attempt(
            attempt.id, status="succeeded", finished_at=datetime.now(UTC)
        )
        await self.store.update_node_run(
            node_run.id,
            status="succeeded",
            output_artifact_id=artifact.id,
            finished_at=datetime.now(UTC),
            error=None,
        )
        await self._event(
            run.id,
            node_run.id,
            "artifact.created",
            {"artifact_id": artifact.id, "format": artifact.format, "path": artifact.path},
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
    ) -> NodeContext:
        """解析上游产物、节点提示词和 Skill 文件。"""
        incoming = workflow.incoming(node.id)
        if session_id:
            input_text = RESUME_PROMPT
        elif incoming is None:
            input_text = run.input
        else:
            source = next(
                item
                for item in await self.store.get_node_runs(run.id)
                if item.node_id == incoming.source
            )
            if not source.output_artifact_id:
                raise ConfigurationError("上游节点没有可用产物")
            artifact = await self.store.get_artifact(run.id, source.output_artifact_id)
            input_text = self.artifacts.read(artifact.path)
            await self.store.update_node_run(node_run.id, input_artifact_id=artifact.id)
        outgoing = workflow.outgoing(node.id)
        output_contract = outgoing.contract if outgoing else HandoffContract(format="text")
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
            seq=0,
            role=item.role,
            content=item.content,
            tool_name=item.tool_name,
            tool_call_id=item.tool_call_id,
            tool_calls=item.tool_calls or None,
        )
        stored = await self.store.add_message(message)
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
            if node_run.status not in ("running", "waiting_input", "ready", "pending"):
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


def _safe_message(error: Exception) -> str:
    """返回不包含凭据的失败说明，业务错误保留原始消息。"""
    if isinstance(error, ConfigurationError) and error.message:
        return error.message
    return f"节点执行失败：{type(error).__name__}"
