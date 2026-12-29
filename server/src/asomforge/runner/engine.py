# 调度组织循环协作图、管理交接生效、持久会话、验收与并发上限。
# @author tianjun
import asyncio
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from asomforge.agent.contracts import AgentCard
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.organization.contracts import AgentNode, Organization
from asomforge.organization.service import InstanceService, OrganizationService
from asomforge.runner.artifacts import ArtifactStore
from asomforge.runner.contracts import (
    AgentMessage,
    AnswerRequest,
    Artifact,
    Attempt,
    Conversation,
    Handoff,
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
from asomforge.runner.store import ACTIVE_VISIT_STATUSES, TERMINAL_RUN_STATUSES, RunStore

RESUME_PROMPT = "继续之前未完成的任务，并按组织交接要求完成本次工作。"
EDGE_HANDOFF_LIMIT = 3
ACTIVATION_LIMIT = 50
CORRECTION_RETRIES = 2
RUN_TITLE_LIMIT = 40
DEFAULT_RUN_TITLE = "未命名运行"
STOPPED_RUN_STATUSES = (*TERMINAL_RUN_STATUSES, "interrupted")
logger = logging.getLogger(__name__)


class RunEngine:
    """执行组织实例的运行，通过 handoff 工具驱动节点访问与交接。"""

    def __init__(
        self,
        store: RunStore,
        organizations: OrganizationService,
        instances: InstanceService,
        configurations: ConfigurationService,
        artifacts: ArtifactStore,
        runner_factory: Callable[[str], AgentRunner],
    ):
        """注入运行仓储、组织服务、配置、产物存储和适配器工厂。"""
        self.store = store
        self.organizations = organizations
        self.instances = instances
        self.configurations = configurations
        self.artifacts = artifacts
        self.runner_factory = runner_factory
        self.visit_tasks: dict[str, asyncio.Task] = {}
        self.pumps: set[asyncio.Task] = set()
        self.active_visits: set[str] = set()
        self.pending: dict[str, asyncio.Future[SessionAnswer]] = {}
        self.run_locks: dict[str, asyncio.Lock] = {}
        self.start_lock = asyncio.Lock()

    async def start_run(self, instance_id: str, request: RunCreate) -> Run:
        """检查实例空闲后固定组织快照并启动一次新运行。"""
        input_text = request.input.strip()
        if not input_text:
            raise ConfigurationError("请填写任务说明", 422)
        async with self.start_lock:
            instance = self.instances.get(instance_id)
            if await self.store.has_active_run(instance.id):
                raise ConfigurationError("组织实例正在执行任务，请等待当前任务结束", 409)
            snapshot = self.instances.snapshot_for(instance)
            resolved = self.organizations.resolve_agents(snapshot)
            self.organizations.validate_resources(resolved, require_profiles=False)
            cards = {
                node.id: self.organizations.card_for(snapshot, node.id) for node in resolved.nodes
            }
            now = datetime.now(UTC)
            run = Run(
                id=str(uuid4()),
                organization_id=instance.organization_id,
                organization_revision=instance.organization_revision,
                instance_id=instance.id,
                workspace_id=instance.workspace_id,
                title=(request.title or input_text[:RUN_TITLE_LIMIT] or DEFAULT_RUN_TITLE),
                input=input_text,
                status="running",
                workspace_path=instance.worktree_path,
                workspace_branch=instance.worktree_branch,
                workspace_kind=instance.worktree_kind,
                created_at=now,
                started_at=now,
            )
            root = resolved.root()
            conversation = await self._ensure_conversation(instance, root)
            visit = NodeRun(
                id=str(uuid4()),
                run_id=run.id,
                node_id=root.id,
                visit_no=1,
                conversation_id=conversation.id,
                name=root.name,
                status="pending",
                created_at=now,
            )
            cards_json = json.dumps(
                {key: card.model_dump(mode="json") for key, card in cards.items()},
                ensure_ascii=False,
            )
            await self.store.create_run(run, visit, resolved.model_dump_json(), cards_json)
            await self._event(
                run.id, visit.id, "node.updated", {"status": "pending", "visit_no": 1}
            )
            await self._event(run.id, None, "run.updated", {"status": "running"})
        self._spawn_pump(run.id)
        return run

    async def detail(self, run_id: str) -> RunDetail:
        """组装运行详情、固定组织快照、交接和请求历史。"""
        run = await self.store.get_run(run_id)
        return RunDetail(
            run=run,
            organization=await self.store.get_run_snapshot(run_id),
            cards=await self.store.get_run_cards(run_id),
            nodes=await self.store.get_node_runs(run_id),
            handoffs=await self.store.list_handoffs(run_id),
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
        await self.store.update_attempt(request_record.attempt_id, status="running")
        await self.store.update_node_run(request_record.node_run_id, status="running")
        await self._event(
            run.id,
            request_record.node_run_id,
            "request.answered",
            {"request_id": request_record.request_id},
        )
        await self._event(run.id, request_record.node_run_id, "node.updated", {"status": "running"})
        if not future.done():
            future.set_result(
                SessionAnswer(answers=request.answers, text=request.text, action=request.action)
            )
        await self._refresh_run_status(run.id)
        return answered

    async def review(self, run_id: str, node_run_id: str, request: ReviewRequest) -> None:
        """处理节点验收：通过后生效交接，或带反馈在同一会话中重做。"""
        run = await self.store.get_run(run_id)
        visit = await self.store.get_node_run(node_run_id)
        if visit.run_id != run.id:
            raise ConfigurationError("节点运行不属于该 Run", 404)
        if visit.status != "waiting_review":
            raise ConfigurationError("该节点不在待确认状态", 409)
        if run.status in STOPPED_RUN_STATUSES:
            raise ConfigurationError("运行已结束，不能验收节点", 409)
        snapshot = await self._require_snapshot(run.id)
        if request.action == "approve":
            if visit.limit_pause is not None:
                raise ConfigurationError("该节点已达到交接上限，请在收件箱确认继续", 409)
            accepted = await self._accept_visit(run, snapshot, visit)
            if accepted:
                await self.store.update_run(run.id, status="running", error=None, finished_at=None)
                await self._refresh_run_status(run.id)
                self._spawn_pump(run.id)
            return
        feedback = request.feedback.strip()
        if not feedback:
            raise ConfigurationError("要求修改时请填写反馈", 422)
        await self.store.clear_proposed_handoffs(visit.id)
        now = datetime.now(UTC)
        await self.store.update_node_run(
            visit.id,
            status="running",
            review_status="changes",
            review_feedback=feedback,
            reviewed_at=now,
            finished_at=None,
            error=None,
            limit_pause=None,
        )
        await self.store.update_run(run.id, status="running", error=None, finished_at=None)
        await self._event(
            run.id, visit.id, "node.updated", {"status": "running", "visit_no": visit.visit_no}
        )
        await self._event(run.id, None, "run.updated", {"status": "running"})
        self._spawn_visit_task(run.id, visit.id, feedback)

    async def resolve_limit(self, run_id: str, node_run_id: str) -> None:
        """在收件箱确认继续执行，增加所需额度并生效等待中的交接。"""
        run = await self.store.get_run(run_id)
        visit = await self.store.get_node_run(node_run_id)
        if visit.run_id != run.id:
            raise ConfigurationError("节点运行不属于该 Run", 404)
        if visit.status != "waiting_review" or visit.limit_pause is None:
            raise ConfigurationError("该节点没有等待确认的交接上限", 409)
        snapshot = await self._require_snapshot(run.id)
        violations = visit.limit_pause.get("violations", [])
        grants = await self.store.get_limit_grants(run.id)
        edges = dict(grants.get("edges") or {})
        for violation in violations:
            shortfall = max(0, int(violation["count"]) - int(violation["limit"]))
            if violation["kind"] == "activations":
                bump = max(ACTIVATION_LIMIT, shortfall)
                grants["activations"] = int(grants.get("activations", 0)) + bump
            else:
                key = f"{violation['source_node_id']}->{violation['target_node_id']}"
                bump = max(EDGE_HANDOFF_LIMIT, shortfall)
                edges[key] = int(edges.get(key, 0)) + bump
        grants["edges"] = edges
        await self.store.update_run(
            run.id, status="running", error=None, finished_at=None, limit_grants=grants
        )
        await self.store.update_node_run(visit.id, limit_pause=None)
        await self._event(run.id, visit.id, "limit.resolved", {"granted": violations})
        await self._event(run.id, None, "run.updated", {"status": "running"})
        fresh = await self.store.get_node_run(visit.id)
        accepted = await self._accept_visit(run, snapshot, fresh)
        if accepted:
            await self._refresh_run_status(run.id)
            self._spawn_pump(run.id)

    async def retry(self, run_id: str, node_run_id: str) -> None:
        """为失败节点创建新的执行尝试并恢复运行。"""
        run = await self.store.get_run(run_id)
        visit = await self.store.get_node_run(node_run_id)
        if visit.run_id != run.id:
            raise ConfigurationError("节点运行不属于该 Run", 404)
        if visit.status != "failed" or run.status != "failed":
            raise ConfigurationError("只有失败运行中的失败节点可以重试", 409)
        await self.store.clear_proposed_handoffs(visit.id)
        await self.store.update_run(run.id, status="running", error=None, finished_at=None)
        await self.store.update_node_run(
            visit.id, status="running", error=None, finished_at=None, limit_pause=None
        )
        await self._event(
            run.id, visit.id, "node.updated", {"status": "running", "visit_no": visit.visit_no}
        )
        await self._event(run.id, None, "run.updated", {"status": "running"})
        self._spawn_visit_task(run.id, visit.id, None)

    async def resume(self, run_id: str) -> None:
        """用原生会话恢复被应用停止中断的运行。"""
        run = await self.store.get_run(run_id)
        if run.status != "interrupted":
            raise ConfigurationError("只有已中断的运行可以恢复", 409)
        await self._require_snapshot(run.id)
        visits = await self.store.get_node_runs(run.id)
        interrupted = [item for item in visits if item.status == "interrupted"]
        if not interrupted:
            raise ConfigurationError("没有需要恢复的节点", 409)
        resumable: list[NodeRun] = []
        for visit in interrupted:
            conversation = await self.store.get_conversation(visit.conversation_id)
            session_id = conversation.session_id
            if not session_id and visit.current_attempt_id:
                session_id = (await self.store.get_attempt(visit.current_attempt_id)).session_id
            if not session_id:
                raise ConfigurationError("存在未保存原生会话的节点，无法恢复运行", 409)
            resumable.append(visit)
        for visit in resumable:
            await self.store.clear_proposed_handoffs(visit.id)
            await self.store.update_node_run(
                visit.id, status="pending", finished_at=None, error=None, limit_pause=None
            )
            await self._event(
                run.id, visit.id, "node.updated", {"status": "pending", "visit_no": visit.visit_no}
            )
        await self.store.update_run(run.id, status="running", error=None, finished_at=None)
        await self._event(run.id, None, "run.updated", {"status": "running"})
        self._spawn_pump(run.id)

    async def cancel(self, run_id: str) -> None:
        """取消运行，停止后台任务并取消未处理请求与交接。"""
        run = await self.store.get_run(run_id)
        if run.status in TERMINAL_RUN_STATUSES:
            return
        now = datetime.now(UTC)
        await self.store.update_run(run_id, status="canceled", finished_at=now, error=None)
        visits = await self.store.get_node_runs(run_id)
        tasks = [
            self.visit_tasks[visit.id]
            for visit in visits
            if visit.id in self.visit_tasks and not self.visit_tasks[visit.id].done()
        ]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        for visit in await self.store.get_node_runs(run_id):
            if visit.status in (*ACTIVE_VISIT_STATUSES, "interrupted"):
                await self.store.update_node_run(visit.id, status="canceled", finished_at=now)
                if visit.current_attempt_id:
                    await self.store.update_attempt(
                        visit.current_attempt_id, status="canceled", finished_at=now
                    )
                await self._event(run.id, visit.id, "node.updated", {"status": "canceled"})
        await self.store.cancel_pending_requests(run_id)
        await self.store.cancel_open_handoffs(run_id)
        await self._event(run_id, None, "run.canceled", {"status": "canceled"})

    async def recover_interrupted(self) -> int:
        """自动恢复应用停止前中断且保存了原生会话的运行，每个运行只尝试一次。"""
        recovered = 0
        for run in await self.store.list_interrupted_runs():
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
        tasks = [task for task in [*self.visit_tasks.values(), *self.pumps] if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.visit_tasks.clear()
        self.pumps.clear()
        self.active_visits.clear()
        self.pending.clear()
        await self.store.interrupt_unfinished()

    def _lock_for(self, run_id: str) -> asyncio.Lock:
        """返回某个运行的调度锁。"""
        lock = self.run_locks.get(run_id)
        if lock is None:
            lock = asyncio.Lock()
            self.run_locks[run_id] = lock
        return lock

    def _spawn_pump(self, run_id: str) -> None:
        """启动一次运行调度任务并跟踪其生命周期。"""
        task = asyncio.create_task(self._pump_guarded(run_id))
        self.pumps.add(task)
        task.add_done_callback(self.pumps.discard)

    def _spawn_visit_task(self, run_id: str, visit_id: str, input_text: str | None) -> None:
        """启动一个节点访问的后台执行任务。"""
        self.active_visits.add(visit_id)
        task = asyncio.create_task(self._visit_task(run_id, visit_id, input_text))
        self.visit_tasks[visit_id] = task

        def cleanup(done: asyncio.Task) -> None:
            """任务结束时清理自身记录，避免覆盖新任务。"""
            if self.visit_tasks.get(visit_id) is done:
                self.visit_tasks.pop(visit_id, None)

        task.add_done_callback(cleanup)

    async def _pump_guarded(self, run_id: str) -> None:
        """推进调度并捕获未处理异常。"""
        try:
            await self._pump(run_id)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self._fail_run(run_id, _safe_message(error))

    async def _pump(self, run_id: str) -> None:
        """消费等待中的交接、启动待执行访问并刷新运行状态。"""
        async with self._lock_for(run_id):
            run = await self.store.get_run(run_id)
            if run.status in STOPPED_RUN_STATUSES or run.status == "waiting_limit":
                return
            snapshot = await self._require_snapshot(run_id)
            instance = self.instances.get(run.instance_id)
            for handoff in await self.store.list_pending_handoffs(run_id):
                if await self.store.active_visit_for_node(run_id, handoff.target_node_id):
                    continue
                node = snapshot.node(handoff.target_node_id)
                if node is None:
                    raise ConfigurationError("交接目标节点不存在")
                visit_no = await self.store.next_visit_no(run_id, node.id)
                conversation = await self._ensure_conversation(instance, node)
                now = datetime.now(UTC)
                visit = NodeRun(
                    id=str(uuid4()),
                    run_id=run_id,
                    node_id=node.id,
                    visit_no=visit_no,
                    conversation_id=conversation.id,
                    name=node.name,
                    status="pending",
                    created_at=now,
                )
                await self.store.create_node_run(visit)
                await self.store.update_handoff(
                    handoff.id,
                    status="consumed",
                    target_node_run_id=visit.id,
                    updated_at=now,
                )
                await self._event(
                    run_id,
                    visit.id,
                    "handoff.consumed",
                    {
                        "handoff_id": handoff.id,
                        "source_node_id": handoff.source_node_id,
                        "target_node_id": node.id,
                        "visit_no": visit_no,
                    },
                )
                await self._event(
                    run_id, visit.id, "node.updated", {"status": "pending", "visit_no": visit_no}
                )
            for visit in await self.store.get_node_runs(run_id):
                if visit.status != "pending" or visit.id in self.active_visits:
                    continue
                self._spawn_visit_task(run_id, visit.id, None)
            await self._refresh_run_status(run_id)

    async def _visit_task(self, run_id: str, visit_id: str, input_text: str | None) -> None:
        """执行节点访问并在结束后释放占用、重新调度。"""
        try:
            await self._execute_visit(run_id, visit_id, input_text)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self._fail_visit(run_id, visit_id, _safe_message(error))
        finally:
            self.active_visits.discard(visit_id)
            self._spawn_pump(run_id)

    async def _execute_visit(self, run_id: str, visit_id: str, input_override: str | None) -> None:
        """执行一次节点访问的多轮会话、交接校验、产物写入和验收分支。"""
        run = await self.store.get_run(run_id)
        if run.status in STOPPED_RUN_STATUSES:
            return
        snapshot = await self._require_snapshot(run_id)
        cards = await self.store.get_run_cards(run_id)
        visit = await self.store.get_node_run(visit_id)
        if visit.status not in ("pending", "running"):
            return
        node = snapshot.node(visit.node_id)
        if node is None:
            raise ConfigurationError("节点已不在组织定义中")
        conversation = await self.store.get_conversation(visit.conversation_id)
        session_id = conversation.session_id
        input_text = (
            input_override
            if input_override is not None
            else await self._initial_input(run, snapshot, cards, visit)
        )
        corrections = 0
        while True:
            run = await self.store.get_run(run_id)
            if run.status in STOPPED_RUN_STATUSES:
                return
            visit = await self.store.get_node_run(visit_id)
            await self.store.clear_proposed_handoffs(visit.id)
            now = datetime.now(UTC)
            await self.store.update_node_run(
                visit.id,
                status="running",
                started_at=visit.started_at or now,
                error=None,
                limit_pause=None,
            )
            await self._event(
                run_id,
                visit.id,
                "node.updated",
                {"status": "running", "visit_no": visit.visit_no},
            )
            attempt_no = visit.attempt_count + 1
            attempt = Attempt(
                id=str(uuid4()),
                node_run_id=visit.id,
                attempt_no=attempt_no,
                platform=node.platform,
                session_id=session_id,
                status="running",
                started_at=now,
            )
            await self.store.create_attempt(attempt)
            await self.store.update_node_run(
                visit.id, attempt_count=attempt_no, current_attempt_id=attempt.id
            )
            await self._event(
                run_id,
                visit.id,
                "attempt.started",
                {"attempt_id": attempt.id, "attempt_no": attempt_no},
            )

            async def emit(
                item: AgentMessage,
                current_run: Run = run,
                current_visit: NodeRun = visit,
                current_attempt: Attempt = attempt,
            ) -> None:
                """保存一条适配器消息并广播事件。"""
                await self._store_message(current_run, current_visit, current_attempt, item)

            async def ask(
                request: SessionRequest,
                current_run: Run = run,
                current_visit: NodeRun = visit,
                current_attempt: Attempt = attempt,
            ) -> SessionAnswer:
                """保存运行时请求并等待界面回答。"""
                return await self._ask(current_run, current_visit, current_attempt, request)

            async def propose(
                target: str,
                summary: str,
                inputs: list[str],
                current_run: Run = run,
                current_visit: NodeRun = visit,
            ) -> str:
                """校验并持久化本轮的交接建议。"""
                return await self._propose(
                    current_run, snapshot, current_visit, target, summary, inputs
                )

            async def record_session(
                sid: str,
                current_run: Run = run,
                current_conversation: Conversation = conversation,
                current_attempt: Attempt = attempt,
            ) -> None:
                """在会话首次创建时保存会话 ID，供应用重启后恢复。"""
                await self.store.update_attempt(current_attempt.id, session_id=sid)
                await self.store.update_conversation(
                    current_conversation.id,
                    session_id=sid,
                    last_run_id=current_run.id,
                    updated_at=datetime.now(UTC),
                )

            context = await self._build_context(
                run,
                snapshot,
                cards,
                node,
                visit,
                attempt,
                conversation,
                input_text,
                session_id,
                propose,
                record_session,
            )
            try:
                runner = self.runner_factory(node.platform)
                result = await runner.run(context, emit, ask)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                await self._fail_visit(run.id, visit.id, _safe_message(error), attempt.id)
                return
            for item in result.messages:
                await emit(item)
            if result.session_id:
                await self.store.update_attempt(attempt.id, session_id=result.session_id)
                await self.store.update_conversation(
                    conversation.id,
                    session_id=result.session_id,
                    last_run_id=run.id,
                    updated_at=datetime.now(UTC),
                )
                conversation = conversation.model_copy(update={"session_id": result.session_id})
                session_id = result.session_id
            if result.status == "interrupted":
                await self._interrupt_visit(run, visit, attempt, result.error)
                return
            if result.status == "failed":
                await self._fail_visit(run.id, visit.id, result.error or "节点执行失败", attempt.id)
                return
            current = await self.store.get_run(run.id)
            if current.status in ("failed", "canceled", "interrupted"):
                await self._abandon_visit(run.id, visit, attempt)
                return
            final_text = result.final_text
            if not final_text.strip():
                await self._fail_visit(run.id, visit.id, "节点没有产生最终文本", attempt.id)
                return
            proposed = await self.store.list_proposed_handoffs(visit.id)
            outgoing = snapshot.outgoing_edges(node.id)
            if outgoing and not proposed:
                if corrections < CORRECTION_RETRIES:
                    corrections += 1
                    input_text = self._correction_prompt(snapshot, node)
                    await emit(AgentMessage(role="system", content=input_text))
                    await self.store.update_attempt(
                        attempt.id,
                        status="failed",
                        finished_at=datetime.now(UTC),
                        error="节点未调用 handoff 选择下游，已要求纠正",
                    )
                    continue
                await self._fail_visit(
                    run.id,
                    visit.id,
                    f"节点没有选择交接对象，已重试 {CORRECTION_RETRIES} 次",
                    attempt.id,
                )
                return
            try:
                path, size, sha256 = self.artifacts.write(run.id, visit.id, final_text)
            except Exception as error:
                await self._fail_visit(run.id, visit.id, _safe_message(error), attempt.id)
                return
            artifact = Artifact(
                id=str(uuid4()),
                run_id=run.id,
                node_run_id=visit.id,
                attempt_id=attempt.id,
                path=path,
                size=size,
                sha256=sha256,
            )
            await self.store.add_artifact(artifact)
            now = datetime.now(UTC)
            await self.store.update_attempt(attempt.id, status="succeeded", finished_at=now)
            await self.store.update_node_run(visit.id, output_artifact_id=artifact.id, error=None)
            await self._event(
                run.id,
                visit.id,
                "artifact.created",
                {"artifact_id": artifact.id, "path": artifact.path},
            )
            visit = await self.store.get_node_run(visit.id)
            if node.completion_mode == "confirm":
                await self.store.update_node_run(
                    visit.id,
                    status="waiting_review",
                    review_status="pending",
                    review_feedback="",
                    reviewed_at=None,
                    finished_at=None,
                    limit_pause=None,
                )
                await self._event(
                    run.id,
                    visit.id,
                    "node.updated",
                    {"status": "waiting_review", "visit_no": visit.visit_no},
                )
                await self._refresh_run_status(run.id)
                return
            await self._accept_visit(run, snapshot, visit)
            return

    def _correction_prompt(self, snapshot: Organization, node: AgentNode) -> str:
        """组装要求节点调用 handoff 选择下游的纠正提示。"""
        targets = "、".join(f"{child.id}（{child.name}）" for child in snapshot.children(node.id))
        return (
            "你本轮没有调用 handoff 工具交接给任何下游节点。"
            f"请立即调用 handoff 工具，从这些直接下游节点中选择至少一个：{targets}。"
        )

    async def _initial_input(
        self,
        run: Run,
        snapshot: Organization,
        cards: dict[str, AgentCard],
        visit: NodeRun,
    ) -> str:
        """生成节点访问的输入：起点任务、交接包或恢复提示。"""
        handoff = await self.store.handoff_for_visit(visit.id)
        if handoff is not None:
            sender = snapshot.node(handoff.source_node_id)
            sender_name = sender.name if sender is not None else handoff.source_node_id
            sender_card = cards.get(handoff.source_node_id)
            parts = [f"## 来自「{sender_name}」的交接"]
            if sender_card is not None:
                parts.append(_card_block(handoff.source_node_id, sender_name, sender_card))
            parts.append("## 交接摘要")
            parts.append(handoff.summary)
            if handoff.inputs:
                parts.append("## 交接输入")
                parts.extend(f"- {item}" for item in handoff.inputs)
            if handoff.artifact_id:
                artifact = await self.store.get_artifact(run.id, handoff.artifact_id)
                await self.store.update_node_run(visit.id, input_artifact_id=artifact.id)
                parts.append("## 上游正式产物")
                parts.append(self.artifacts.read(artifact.path))
            return "\n\n".join(parts)
        if visit.attempt_count > 0:
            return RESUME_PROMPT
        return run.input

    async def _build_context(
        self,
        run: Run,
        snapshot: Organization,
        cards: dict[str, AgentCard],
        node: AgentNode,
        visit: NodeRun,
        attempt: Attempt,
        conversation: Conversation,
        input_text: str,
        session_id: str,
        propose: Callable[[str, str, list[str]], Any],
        record_session: Callable[[str], Any],
    ) -> NodeContext:
        """组装节点配置、子节点名片、交接说明和 Skill 文件。"""
        children = snapshot.children(node.id)
        child_cards = {
            child.id: cards.get(child.id, AgentCard(role=child.name)) for child in children
        }
        system_prompt = self._system_prompt(snapshot, node, child_cards)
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
                "conversation_id": conversation.id,
            },
        )
        return NodeContext(
            run_id=run.id,
            node_run_id=visit.id,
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
            child_cards=child_cards,
            propose_handoff=propose if child_cards else None,
            session_sink=record_session,
        )

    def _system_prompt(
        self,
        snapshot: Organization,
        node: AgentNode,
        child_cards: dict[str, AgentCard],
    ) -> str:
        """组装节点提示词、交接工具规则和下游名片。"""
        parts = [node.prompt.strip()]
        parts.append("## 组织协作与交接")
        if child_cards:
            parts.append(
                "你所在的组织通过 handoff 工具完成协作。本轮结束时可以调用 handoff 工具"
                "把任务交接给直接下游节点；一轮可以多次调用不同目标；同一目标重复调用以最后一次为准；"
                "只能交接给下列直接下游节点；你的最终回复文本会作为正式产物自动附带给下游；"
                "交接建议在本轮结束并验收通过后才生效；非终点节点必须至少交接给一个下游，"
                f"否则会被要求纠正（最多 {CORRECTION_RETRIES} 次）。"
            )
            parts.append("### 可交接的直接下游节点名片")
            for child in snapshot.children(node.id):
                card = child_cards.get(child.id, AgentCard(role=child.name))
                parts.append(_card_block(child.id, child.name, card))
        else:
            parts.append(
                "你是本组织的终点节点，没有下游节点，无需调用 handoff 工具；"
                "请直接完成并输出最终文本。"
            )
        parts.append(
            "## 产物要求\n请把最终结果完整写入最终回复文本，它会作为本次访问的正式产物保存。"
        )
        return "\n\n".join(parts)

    async def _propose(
        self,
        run: Run,
        snapshot: Organization,
        visit: NodeRun,
        target: str,
        summary: str,
        inputs: list[str],
    ) -> str:
        """校验交接目标并持久化本轮交接建议。"""
        node = snapshot.node(visit.node_id)
        if node is None:
            raise ValueError("当前节点不在组织定义中")
        edge = next(
            (item for item in snapshot.outgoing_edges(node.id) if item.target == target),
            None,
        )
        if edge is None or snapshot.node(target) is None:
            names = []
            for item in snapshot.outgoing_edges(node.id):
                target_node = snapshot.node(item.target)
                names.append(f"{item.target}（{target_node.name if target_node else ''}）")
            allowed = "、".join(names)
            raise ValueError(f"交接目标不合法，只能交接给直接下游节点：{allowed or '无'}")
        clean_summary = summary.strip()
        if not clean_summary:
            raise ValueError("交接摘要不能为空")
        clean_inputs = [item.strip() for item in inputs if item.strip()]
        now = datetime.now(UTC)
        handoff = Handoff(
            id=str(uuid4()),
            run_id=run.id,
            source_node_run_id=visit.id,
            source_node_id=node.id,
            target_node_id=target,
            summary=clean_summary,
            inputs=clean_inputs,
            status="proposed",
            created_at=now,
            updated_at=now,
        )
        saved = await self.store.save_proposed_handoff(handoff)
        await self._event(
            run.id,
            visit.id,
            "handoff.proposed",
            {
                "handoff_id": saved.id,
                "source_node_id": node.id,
                "target_node_id": target,
                "summary": saved.summary,
                "inputs": saved.inputs,
            },
        )
        return "交接建议已记录，本轮结束并验收通过后生效。"

    async def _accept_visit(self, run: Run, snapshot: Organization, visit: NodeRun) -> bool:
        """验收通过节点访问：检查上限后激活交接或标记终点完成。"""
        node = snapshot.node(visit.node_id)
        if node is None:
            raise ConfigurationError("节点已不在组织定义中")
        proposed = await self.store.list_proposed_handoffs(visit.id)
        outgoing = snapshot.outgoing_edges(node.id)
        if outgoing and not proposed:
            raise ConfigurationError("节点没有可执行的交接，无法验收")
        violations: list[dict] = []
        if proposed:
            visits_count = await self.store.count_visits(run.id)
            grants = await self.store.get_limit_grants(run.id)
            activation_limit = ACTIVATION_LIMIT + int(grants.get("activations", 0))
            if visits_count + len(proposed) > activation_limit:
                violations.append(
                    {
                        "kind": "activations",
                        "count": visits_count + len(proposed),
                        "limit": activation_limit,
                    }
                )
            edge_grants = grants.get("edges") or {}
            counts: dict[str, int] = {}
            for item in proposed:
                counts[item.target_node_id] = counts.get(item.target_node_id, 0) + 1
            for target_id, new_count in counts.items():
                existing = await self.store.count_edge_handoffs(run.id, node.id, target_id)
                key = f"{node.id}->{target_id}"
                limit = EDGE_HANDOFF_LIMIT + int(edge_grants.get(key, 0))
                if existing + new_count > limit:
                    violations.append(
                        {
                            "kind": "edge",
                            "source_node_id": node.id,
                            "target_node_id": target_id,
                            "count": existing + new_count,
                            "limit": limit,
                        }
                    )
        if violations:
            message = self._limit_message(snapshot, violations)
            info = {"violations": violations, "message": message}
            await self.store.update_node_run(
                visit.id, status="waiting_review", limit_pause=info, finished_at=None
            )
            await self._event(
                run.id, visit.id, "limit.paused", {"message": message, "violations": violations}
            )
            await self._event(
                run.id,
                visit.id,
                "node.updated",
                {"status": "waiting_review", "visit_no": visit.visit_no},
            )
            await self.store.update_run(
                run.id, status="waiting_limit", finished_at=None, error=None
            )
            await self._event(run.id, None, "run.updated", {"status": "waiting_limit"})
            return False
        now = datetime.now(UTC)
        for item in proposed:
            await self.store.update_handoff(
                item.id,
                status="pending",
                artifact_id=visit.output_artifact_id or "",
                updated_at=now,
            )
            await self._event(
                run.id,
                visit.id,
                "handoff.pending",
                {
                    "handoff_id": item.id,
                    "source_node_id": node.id,
                    "target_node_id": item.target_node_id,
                    "summary": item.summary,
                },
            )
        final_status = "handed_off" if proposed else "succeeded"
        await self.store.update_node_run(
            visit.id,
            status=final_status,
            review_status="approved",
            reviewed_at=now,
            finished_at=now,
            limit_pause=None,
            error=None,
        )
        await self._event(
            run.id,
            visit.id,
            "node.updated",
            {"status": final_status, "visit_no": visit.visit_no},
        )
        return True

    def _limit_message(self, snapshot: Organization, violations: list[dict]) -> str:
        """把上限违规列表转换为收件箱提示文本。"""
        messages = []
        for violation in violations:
            if violation["kind"] == "activations":
                messages.append(
                    f"本次运行已达到 {violation['limit']} 次节点激活上限"
                    f"（需要 {violation['count']} 次），确认后可继续执行。"
                )
                continue
            source = snapshot.node(violation["source_node_id"])
            target = snapshot.node(violation["target_node_id"])
            source_name = source.name if source else violation["source_node_id"]
            target_name = target.name if target else violation["target_node_id"]
            messages.append(
                f"从「{source_name}」到「{target_name}」的交接已达到 "
                f"{violation['limit']} 次上限（需要 {violation['count']} 次），确认后可继续执行。"
            )
        return " ".join(messages)

    async def _refresh_run_status(self, run_id: str) -> None:
        """根据节点访问、待回答请求和上限暂停刷新运行状态。"""
        run = await self.store.get_run(run_id)
        if run.status in STOPPED_RUN_STATUSES:
            return
        visits = await self.store.get_node_runs(run_id)
        if any(item.status == "waiting_review" and item.limit_pause for item in visits):
            target = "waiting_limit"
        elif await self.store.has_pending_requests(run_id):
            target = "waiting_input"
        elif any(item.status == "waiting_review" for item in visits):
            target = "waiting_review"
        elif any(item.status in ACTIVE_VISIT_STATUSES for item in visits) or (
            await self.store.list_pending_handoffs(run_id)
        ):
            target = "running"
        else:
            target = "failed" if any(item.status == "failed" for item in visits) else "succeeded"
        if target == run.status:
            return
        now = datetime.now(UTC)
        if target == "succeeded":
            await self.store.update_run(run_id, status=target, finished_at=now, error=None)
            await self._event(run_id, None, "run.updated", {"status": target})
            await self._event(run_id, None, "run.completed", {"status": target})
            return
        if target == "failed":
            error = next(
                (item.error for item in visits if item.status == "failed" and item.error),
                "节点执行失败",
            )
            await self.store.update_run(run_id, status=target, finished_at=now, error=error)
            await self._event(run_id, None, "run.failed", {"status": target, "error": error})
            return
        await self.store.update_run(run_id, status=target, error=None, finished_at=None)
        await self._event(run_id, None, "run.updated", {"status": target})

    async def _ask(
        self, run: Run, visit: NodeRun, attempt: Attempt, request: SessionRequest
    ) -> SessionAnswer:
        """持久化请求、切换等待状态并挂起直到收到回答。"""
        record = RuntimeRequest(
            id=str(uuid4()),
            run_id=run.id,
            node_run_id=visit.id,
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
        future: asyncio.Future[SessionAnswer] = asyncio.get_running_loop().create_future()
        self.pending[record.request_id] = future
        try:
            await self.store.update_attempt(attempt.id, status="waiting_input")
            await self.store.update_node_run(visit.id, status="waiting_input")
            await self._event(
                run.id,
                visit.id,
                "request.asked",
                {
                    "request_id": record.request_id,
                    "kind": record.kind,
                    "prompt": record.prompt,
                    "options": [option.model_dump() for option in record.options],
                },
            )
            await self._event(run.id, visit.id, "node.updated", {"status": "waiting_input"})
            await self._refresh_run_status(run.id)
            return await future
        finally:
            self.pending.pop(record.request_id, None)

    async def _store_message(
        self, run: Run, visit: NodeRun, attempt: Attempt, item: AgentMessage
    ) -> None:
        """保存一条适配器消息并广播事件。"""
        message = Message(
            id=str(uuid4()),
            run_id=run.id,
            node_run_id=visit.id,
            attempt_id=attempt.id,
            conversation_id=visit.conversation_id,
            seq=0,
            role=item.role,
            content=item.content,
            tool_name=item.tool_name,
            tool_call_id=item.tool_call_id,
            tool_calls=item.tool_calls or None,
        )
        stored = await self.store.add_message(message)
        await self.store.touch_conversation(visit.conversation_id, run.id)
        count = await self.store.count_messages(attempt.id)
        await self.store.update_attempt(attempt.id, message_count=count)
        await self._event(
            run.id,
            visit.id,
            "message.created",
            {"message_id": stored.id, "role": stored.role, "seq": stored.seq},
        )

    async def _fail_visit(
        self, run_id: str, visit_id: str, message: str, attempt_id: str | None = None
    ) -> None:
        """标记节点失败并结束整个运行，缺少访问记录时转为运行失败。"""
        try:
            visit = await self.store.get_node_run(visit_id)
        except ConfigurationError:
            await self._fail_run(run_id, message)
            return
        now = datetime.now(UTC)
        target_attempt = attempt_id or visit.current_attempt_id
        if target_attempt:
            await self.store.update_attempt(
                target_attempt, status="failed", finished_at=now, error=message
            )
        await self.store.update_node_run(
            visit.id, status="failed", finished_at=now, error=message, limit_pause=None
        )
        await self._event(run_id, visit.id, "node.updated", {"status": "failed", "error": message})
        await self._end_run_failed(run_id, visit.id, message)

    async def _end_run_failed(self, run_id: str, failed_visit_id: str | None, message: str) -> None:
        """失败时取消同运行其他活动访问、请求和未生效交接。"""
        now = datetime.now(UTC)
        await self.store.update_run(run_id, status="failed", finished_at=now, error=message)
        await self._event(run_id, None, "run.failed", {"status": "failed", "error": message})
        for other in await self.store.get_node_runs(run_id):
            if other.id == failed_visit_id or other.status not in ACTIVE_VISIT_STATUSES:
                continue
            await self.store.update_node_run(other.id, status="canceled", finished_at=now)
            if other.current_attempt_id:
                await self.store.update_attempt(
                    other.current_attempt_id,
                    status="canceled",
                    finished_at=now,
                    error="其他节点失败，运行已结束",
                )
            await self._event(run_id, other.id, "node.updated", {"status": "canceled"})
            task = self.visit_tasks.get(other.id)
            if task is not None and not task.done():
                task.cancel()
        await self.store.cancel_pending_requests(run_id)
        await self.store.cancel_open_handoffs(run_id)

    async def _fail_run(self, run_id: str, message: str) -> None:
        """处理调度层未捕获的异常并结束运行。"""
        run = await self.store.get_run(run_id)
        if run.status in STOPPED_RUN_STATUSES:
            return
        now = datetime.now(UTC)
        await self.store.update_run(run_id, status="failed", finished_at=now, error=message)
        await self._event(run_id, None, "run.failed", {"status": "failed", "error": message})
        for visit in await self.store.get_node_runs(run_id):
            if visit.status not in ACTIVE_VISIT_STATUSES:
                continue
            await self.store.update_node_run(
                visit.id, status="failed", finished_at=now, error=message, limit_pause=None
            )
            if visit.current_attempt_id:
                await self.store.update_attempt(
                    visit.current_attempt_id, status="failed", finished_at=now, error=message
                )
            await self._event(
                run_id, visit.id, "node.updated", {"status": "failed", "error": message}
            )
        await self.store.cancel_pending_requests(run_id)
        await self.store.cancel_open_handoffs(run_id)

    async def _abandon_visit(self, run_id: str, visit: NodeRun, attempt: Attempt) -> None:
        """运行已终结时把仍在执行的访问和尝试标记为取消。"""
        now = datetime.now(UTC)
        await self.store.update_attempt(attempt.id, status="canceled", finished_at=now)
        await self.store.update_node_run(visit.id, status="canceled", finished_at=now)
        await self._event(run_id, visit.id, "node.updated", {"status": "canceled"})

    async def _interrupt_visit(
        self, run: Run, visit: NodeRun, attempt: Attempt, message: str
    ) -> None:
        """记录节点访问因会话中断而未完成。"""
        now = datetime.now(UTC)
        text = message or "会话已中断"
        await self.store.update_attempt(
            attempt.id, status="interrupted", finished_at=now, error=text
        )
        await self.store.update_node_run(
            visit.id, status="interrupted", finished_at=now, error=text
        )
        await self.store.update_run(run.id, status="interrupted", finished_at=now, error=text)
        await self._event(
            run.id, visit.id, "node.updated", {"status": "interrupted", "error": text}
        )
        await self._event(run.id, None, "run.interrupted", {"status": "interrupted", "error": text})

    async def _ensure_conversation(self, instance: Any, node: AgentNode) -> Conversation:
        """读取或创建组织实例成员的持久节点线程。"""
        existing = await self.store.get_node_conversation(instance.id, node.id)
        if existing is not None:
            return existing
        now = datetime.now(UTC)
        conversation = Conversation(
            id=str(uuid4()),
            kind="node",
            workspace_id=instance.workspace_id,
            instance_id=instance.id,
            node_id=node.id,
            title=f"{instance.name} · {node.name}",
            agent_profile_id=node.profile_id,
            agent_name=node.name,
            created_at=now,
            updated_at=now,
        )
        await self.store.create_conversation(conversation)
        return conversation

    async def _require_snapshot(self, run_id: str) -> Organization:
        """读取运行固定的组织快照，缺失时返回明确错误。"""
        snapshot = await self.store.get_run_snapshot(run_id)
        if snapshot is None:
            raise ConfigurationError("运行缺少组织定义快照，无法继续")
        return snapshot

    async def _event(
        self, run_id: str, node_run_id: str | None, event_type: str, payload: dict
    ) -> None:
        """写入一条运行事件。"""
        await self.store.add_event(run_id, node_run_id, event_type, payload)


def _card_block(node_id: str, name: str, card: AgentCard) -> str:
    """把自动名片渲染为可注入提示词和交接包的文本块。"""
    capabilities = "；".join(card.capabilities) if card.capabilities else "无"
    needs = "；".join(card.needs) if card.needs else "无"
    outputs = "；".join(card.outputs) if card.outputs else "无"
    return "\n".join(
        [
            f"- 节点 ID：{node_id}｜名称：{name}｜角色：{card.role or name}",
            f"  简介：{card.summary or '无'}",
            f"  能力：{capabilities}",
            f"  需要：{needs}",
            f"  产出：{outputs}",
            f"  交接提示：{card.handoff_hint or '无'}",
        ]
    )


def _safe_message(error: Exception) -> str:
    """返回不包含凭据的失败说明，业务错误保留原始消息。"""
    if isinstance(error, ConfigurationError) and error.message:
        return error.message
    return f"节点执行失败：{type(error).__name__}"
