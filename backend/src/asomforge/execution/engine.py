# 调度线性 Workflow、记录状态并调用节点 Agent 运行时。
# @author tianjun
import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.execution.artifacts import ArtifactStore
from asomforge.execution.contracts import (
    AgentMessage,
    AnswerRequest,
    Artifact,
    Attempt,
    Message,
    NodeContext,
    NodeRun,
    PendingQuestion,
    Run,
    RunCreate,
    RunDetail,
)
from asomforge.execution.ports import AgentRunner
from asomforge.execution.store import RunStore
from asomforge.workflow.contracts import AgentNode, HandoffContract, Workflow
from asomforge.workflow.service import WorkflowService


class RunEngine:
    """执行线性 Workflow，并维护 Run、NodeRun、Attempt 和事件。"""

    def __init__(
        self,
        store: RunStore,
        workflows: WorkflowService,
        configurations: ConfigurationService,
        artifacts: ArtifactStore,
        runner: AgentRunner,
    ):
        """注入运行仓储、Workflow 服务、配置服务、产物存储和 Agent 运行时。"""
        self.store = store
        self.workflows = workflows
        self.configurations = configurations
        self.artifacts = artifacts
        self.runner = runner
        self.tasks: dict[str, asyncio.Task] = {}

    async def start_run(self, workflow_id: str, request: RunCreate) -> Run:
        """校验 Workflow 并启动一个后台 Run。"""
        workflow = self.workflows.get(workflow_id)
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
        """组装运行详情、固定定义和全部尝试。"""
        run = await self.store.get_run(run_id)
        return RunDetail(
            run=run,
            workflow=await self._workflow_for(run),
            nodes=await self.store.get_node_runs(run_id),
            attempts=await self.store.list_attempts(run_id),
            messages=await self.store.list_messages(run_id),
            artifacts=await self.store.list_artifacts(run_id),
            pending_question=await self.store.get_pending_question(run_id),
        )

    async def answer(self, run_id: str, node_run_id: str, request: AnswerRequest) -> None:
        """保存回答并从同一个 LangGraph thread 继续节点。"""
        run = await self.store.get_run(run_id)
        node_run = await self.store.get_node_run(node_run_id)
        if node_run.run_id != run.id:
            raise ConfigurationError("节点运行不属于该 Run", 404)
        question = await self.store.get_pending_question(run.id, node_run.id)
        if question is None:
            raise ConfigurationError("该节点没有待回答问题", 409)
        answered = await self.store.answer_question(question.id, request.answer)
        await self._event(run.id, node_run.id, "question.answered", {"question_id": answered.id})
        await self.store.update_run(run.id, status="running", error=None)
        await self.store.update_node_run(node_run.id, status="running", error=None)
        await self.store.update_attempt(question.attempt_id, status="running")
        await self._event(run.id, node_run.id, "run.updated", {"status": "running"})
        await self._event(run.id, node_run.id, "node.updated", {"status": "running"})
        self._spawn(run.id, self._run_from(run.id, node_run.node_id, request.answer))

    async def retry(self, run_id: str, node_run_id: str) -> None:
        """手动重试一个失败节点。"""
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

    async def cancel(self, run_id: str) -> None:
        """取消 Run，停止后台 Task 并标记节点和问题。"""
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
        for node_run in await self.store.get_node_runs(run_id):
            if node_run.status in ("running", "waiting_input", "ready"):
                await self.store.update_node_run(
                    node_run.id,
                    status="canceled",
                    finished_at=datetime.now(UTC),
                )
                if node_run.current_attempt_id:
                    await self.store.update_attempt(
                        node_run.current_attempt_id,
                        status="canceled",
                        finished_at=datetime.now(UTC),
                    )
        await self.store.cancel_pending_questions(run_id)
        await self.store.update_run(run_id, status="canceled", finished_at=datetime.now(UTC))
        await self._event(run_id, None, "run.canceled", {"status": "canceled"})

    async def _run_from(
        self, run_id: str, node_id: str | None, resume_answer: str | None = None
    ) -> None:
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
            await self._execute_from(run, workflow, index, resume_answer)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self._fail_run(run_id, error)

    async def _workflow_for(self, run: Run) -> Workflow | None:
        """优先返回 Run 启动时的定义，旧记录回退到当前文件。"""
        snapshot = await self.store.get_run_snapshot(run.id)
        if snapshot is not None:
            return Workflow.model_validate(snapshot)
        try:
            return self.workflows.get(run.workflow_id)
        except ConfigurationError as error:
            if error.status == 404:
                return None
            raise

    async def _execute_from(
        self,
        run: Run,
        workflow: Workflow,
        start_index: int,
        resume_answer: str | None = None,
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
            answer = resume_answer if index == start_index else None
            outcome = await self._execute_node(run, workflow, node, node_run, answer)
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
        resume_answer: str | None,
    ) -> str:
        """执行单个节点并返回 completed、waiting 或 failed。"""
        now = datetime.now(UTC)
        if node_run.status in ("pending", "ready"):
            await self.store.update_node_run(
                node_run.id, status="running", started_at=now, error=None
            )
            await self._event(run.id, node_run.id, "node.updated", {"status": "running"})

        attempt = None
        if resume_answer is None:
            attempt_no = node_run.attempt_count + 1
            attempt = Attempt(
                id=str(uuid4()),
                node_run_id=node_run.id,
                attempt_no=attempt_no,
                thread_id=f"{run.id}:{node_run.id}:{attempt_no}",
                status="running",
                started_at=now,
            )
            await self.store.create_attempt(attempt)
            await self.store.update_node_run(
                node_run.id,
                attempt_count=attempt_no,
                current_attempt_id=attempt.id,
            )
            await self._event(run.id, node_run.id, "attempt.started", {"attempt_id": attempt.id})
        else:
            if not node_run.current_attempt_id:
                raise ConfigurationError("节点缺少执行尝试")
            attempt = await self.store.get_attempt(node_run.current_attempt_id)
            await self.store.update_attempt(attempt.id, status="running")

        try:
            context = await self._build_context(run, workflow, node, node_run, attempt)
            if resume_answer is None:
                result = await self.runner.start(context)
            else:
                result = await self.runner.resume(context, resume_answer)
            await self._store_messages(run, node_run, attempt, result.messages)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self._fail_node(run, node_run, attempt, _safe_message(error))
            return "failed"

        if result.status == "waiting_input":
            question = PendingQuestion(
                id=str(uuid4()),
                run_id=run.id,
                node_run_id=node_run.id,
                attempt_id=attempt.id,
                question=result.question or "请补充信息",
                status="pending",
            )
            await self.store.add_question(question)
            await self.store.update_attempt(attempt.id, status="waiting_input")
            await self.store.update_node_run(node_run.id, status="waiting_input")
            await self.store.update_run(run.id, status="waiting_input")
            await self._event(
                run.id,
                node_run.id,
                "question.asked",
                {"question_id": question.id, "question": question.question},
            )
            await self._event(run.id, node_run.id, "node.updated", {"status": "waiting_input"})
            await self._event(run.id, None, "run.updated", {"status": "waiting_input"})
            return "waiting"

        if result.status == "failed":
            await self._fail_node(run, node_run, attempt, result.error or "节点执行失败")
            return "failed"

        if not result.final_text.strip():
            await self._fail_node(run, node_run, attempt, "节点没有产生最终文本")
            return "failed"

        outgoing = workflow.outgoing(node.id)
        contract = outgoing.contract if outgoing else HandoffContract(format="text")
        try:
            path, size, sha256, contract_data = self.artifacts.write(
                run.id, node_run.id, contract.format, result.final_text, contract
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
    ) -> NodeContext:
        """解析节点配置、上游产物并组装 Agent 上下文。"""
        model_resource = self.configurations.repository.get("models", node.model_id)
        model_config = self.configurations.resolved(model_resource)
        skill_files = {}
        skill_refs = []
        for skill_id in node.skill_ids:
            resource = self.configurations.repository.get("skills", skill_id)
            package = str(resource.config["skill_name"])
            for relative, content in self.configurations.repository.asset_files(skill_id).items():
                skill_files[f"/skills/{package}/{relative}"] = content
            skill_refs.append({"id": resource.id, "revision": resource.revision})
        mcp_configs = []
        mcp_refs = []
        for mcp_id in node.mcp_ids:
            resource = self.configurations.repository.get("mcp", mcp_id)
            mcp_configs.append(
                {
                    "id": resource.id,
                    "name": resource.name,
                    "config": self.configurations.resolved(resource),
                }
            )
            mcp_refs.append({"id": resource.id, "revision": resource.revision})
        incoming = workflow.incoming(node.id)
        if incoming is None:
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
        config_refs = {
            "model": {"id": model_resource.id, "revision": model_resource.revision},
            "skills": skill_refs,
            "mcp": mcp_refs,
        }
        await self.store.update_attempt_config_refs(attempt.id, config_refs)
        response_schema = output_contract.json_schema if output_contract.format == "json" else None
        return NodeContext(
            run_id=run.id,
            node_run_id=node_run.id,
            attempt_id=attempt.id,
            node=node,
            model_config=model_config,
            mcp_configs=mcp_configs,
            input_text=input_text,
            system_prompt=system_prompt,
            allow_questions=node.allow_questions,
            thread_id=attempt.thread_id,
            skill_files=skill_files,
            response_schema=response_schema,
        )

    def _system_prompt(self, node: AgentNode, contract: HandoffContract) -> str:
        """组装节点系统提示词，Skill 由运行时按需加载。"""
        parts = [node.prompt.strip()]
        parts.append("## 产物要求")
        if contract.format == "json":
            parts.append("请只输出合法 JSON，不要包裹 Markdown 代码块。")
            if contract.json_schema:
                parts.append(f"JSON Schema：{contract.json_schema}")
        else:
            parts.append("请输出最终文本作为本次产物。")
        return "\n\n".join(parts)

    async def _store_messages(
        self, run: Run, node_run: NodeRun, attempt: Attempt, messages: list[AgentMessage]
    ) -> None:
        """只保存新增消息；上下文压缩导致历史变短时按消息 ID 去重。"""
        start = attempt.message_count
        if len(messages) >= start:
            pending = messages[start:]
        else:
            stored_ids = await self.store.list_message_ids(attempt.id)
            pending = [item for item in messages if f"{attempt.id}:{item.id}" not in stored_ids]
        for item in pending:
            message = Message(
                id=f"{attempt.id}:{item.id}",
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
            await self._event(
                run.id,
                node_run.id,
                "message.created",
                {"message_id": stored.id, "role": stored.role, "seq": stored.seq},
            )
        await self.store.update_attempt(attempt.id, message_count=len(messages))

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

    async def _fail_run(self, run_id: str, error: Exception) -> None:
        """处理调度层未捕获的异常。"""
        message = _safe_message(error)
        await self.store.update_run(
            run_id, status="failed", finished_at=datetime.now(UTC), error=message
        )
        await self._event(run_id, None, "run.failed", {"status": "failed", "error": message})

    def _spawn(self, run_id: str, coroutine) -> None:
        """启动后台任务并在结束时清理。"""
        task = asyncio.create_task(coroutine)
        self.tasks[run_id] = task
        task.add_done_callback(lambda _: self.tasks.pop(run_id, None))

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
