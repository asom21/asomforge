# 验证线性执行、CLI 提问回答、失败重试和原生会话恢复。
# @author tianjun
import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from asomforge.agent.contracts import AgentProfileDraft
from asomforge.agent.repository import AgentRepository
from asomforge.agent.service import AgentProfileService
from asomforge.configuration.resources.contracts import Draft
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.infrastructure.files import FileRepository
from asomforge.runner.artifacts import ArtifactStore
from asomforge.runner.contracts import (
    AgentMessage,
    AgentRunResult,
    AnswerRequest,
    ReviewRequest,
    RunCreate,
    SessionRequest,
)
from asomforge.runner.engine import RunEngine
from asomforge.runner.store import RunStore
from asomforge.trigger.contracts import TriggerDraft
from asomforge.trigger.repository import TriggerRepository
from asomforge.trigger.scheduler import TriggerScheduler, start_trigger
from asomforge.trigger.service import TriggerService
from asomforge.workflow.contracts import (
    AgentNode,
    Edge,
    EdgeCondition,
    HandoffContract,
    WorkflowDraft,
)
from asomforge.workflow.repository import WorkflowRepository
from asomforge.workflow.service import WorkflowService
from asomforge.workspace.contracts import WorkspaceDraft
from asomforge.workspace.repository import WorkspaceRepository
from asomforge.workspace.service import WorkspaceService


class FakeRunner:
    def __init__(self, ask: bool = False, fail_node: str | None = None, interrupt: bool = False):
        self.ask = ask
        self.fail_node = fail_node
        self.interrupt = interrupt
        self.failed = False
        self.inputs: list[str] = []
        self.sessions: list[str] = []
        self.contexts: list = []

    async def run(self, context, emit, ask):
        self.inputs.append(context.input_text)
        self.sessions.append(context.session_id)
        self.contexts.append(context)
        if self.interrupt:
            await emit(AgentMessage(role="assistant", content="处理中"))
            return AgentRunResult(status="interrupted", error="应用停止", session_id="native-1")
        if self.ask and context.node.id == "n1":
            answer = await ask(
                SessionRequest(
                    request_id="fixture-question",
                    kind="question",
                    prompt="请补充目标",
                    options=[],
                )
            )
            text = answer.text or ", ".join(answer.answers)
            return AgentRunResult(
                status="completed",
                final_text=f"{context.node.name}结果：{text}",
                session_id="native-1",
            )
        if context.node.id == self.fail_node and not self.failed:
            self.failed = True
            return AgentRunResult(status="failed", error="模拟失败")
        text = f"{context.node.name}结果"
        return AgentRunResult(
            status="completed",
            final_text=text,
            messages=[AgentMessage(role="assistant", content=text)],
            session_id=f"native-{context.node.id}",
        )


def setup(
    tmp_path,
    ask: bool = False,
    fail_node: str | None = None,
    interrupt: bool = False,
    confirm_node: str | None = None,
    use_profile: bool = False,
):
    configurations = ConfigurationService(FileRepository(tmp_path))
    skill = configurations.save(
        "skills",
        Draft(config={"content": "---\nname: test-skill\ndescription: 测试技能\n---\n# Skill"}),
    )
    agents = AgentProfileService(AgentRepository(tmp_path), configurations)
    profile = (
        agents.create(
            AgentProfileDraft(
                name="分析 Agent",
                platform="claude_code",
                prompt="来自 Agent 配置的分析要求",
                model="profile-model",
                skill_ids=[skill.id],
                permission_mode="full_auto",
            )
        )
        if use_profile
        else None
    )
    workflows = WorkflowService(WorkflowRepository(tmp_path), configurations, agents)
    workspaces = WorkspaceService(WorkspaceRepository(tmp_path), tmp_path)
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    runner = FakeRunner(ask, fail_node, interrupt)
    engine = RunEngine(
        store,
        workflows,
        configurations,
        ArtifactStore(tmp_path),
        lambda platform: runner,
        tmp_path,
        workspaces,
    )
    workflow = workflows.create(
        WorkflowDraft(
            name="测试流程",
            nodes=[
                AgentNode(
                    id="n1",
                    profile_id=profile.id if profile else "",
                    name="需求分析",
                    prompt="" if profile else "分析需求",
                    skill_ids=[] if profile else [skill.id],
                    allow_questions=ask,
                    completion_mode="confirm" if confirm_node == "n1" else "auto",
                ),
                AgentNode(
                    id="n2",
                    name="任务执行",
                    prompt="执行任务",
                    allow_questions=False,
                    completion_mode="confirm" if confirm_node == "n2" else "auto",
                ),
            ],
            edges=[
                Edge(
                    id="e1",
                    source="n1",
                    target="n2",
                    contract=HandoffContract(format="text"),
                )
            ],
        )
    )
    return engine, store, workflow, runner


class ParallelRunner:
    def __init__(self):
        self.active = 0
        self.max_active = 0
        self.inputs: dict[str, str] = {}
        self.release = asyncio.Event()

    async def run(self, context, emit, ask):
        self.inputs[context.node.id] = context.input_text
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        if self.active >= 2:
            self.release.set()
        if context.node.id in ("n2", "n3"):
            await asyncio.wait_for(self.release.wait(), 2)
        self.active -= 1
        text = f"{context.node.name}结果"
        return AgentRunResult(
            status="completed",
            final_text=text,
            messages=[AgentMessage(role="assistant", content=text)],
            session_id=f"native-{context.node.id}",
        )


class JsonRunner:
    def __init__(self, payload: str):
        self.payload = payload
        self.executed: list[str] = []

    async def run(self, context, emit, ask):
        self.executed.append(context.node.id)
        text = self.payload if context.node.id == "n1" else f"{context.node.name}结果"
        return AgentRunResult(
            status="completed", final_text=text, session_id=f"native-{context.node.id}"
        )


def setup_graph(tmp_path, runner, draft: WorkflowDraft):
    """用指定适配器和图形创建引擎。"""
    configurations = ConfigurationService(FileRepository(tmp_path))
    agents = AgentProfileService(AgentRepository(tmp_path), configurations)
    workflows = WorkflowService(WorkflowRepository(tmp_path), configurations, agents)
    workspaces = WorkspaceService(WorkspaceRepository(tmp_path), tmp_path)
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    engine = RunEngine(
        store,
        workflows,
        configurations,
        ArtifactStore(tmp_path),
        lambda platform: runner,
        tmp_path,
        workspaces,
    )
    return engine, store, workflows.create(draft)


async def wait_for(store: RunStore, run_id: str, statuses: set[str], timeout: float = 5):
    async with asyncio.timeout(timeout):
        while True:
            run = await store.get_run(run_id)
            if run.status in statuses:
                return run
            await asyncio.sleep(0.02)


@pytest.mark.asyncio
async def test_linear_run_hands_off_artifact(tmp_path):
    engine, store, workflow, runner = setup(tmp_path)
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert [node.status for node in detail.nodes] == ["succeeded", "succeeded"]
    assert len(detail.artifacts) == 2
    assert runner.inputs == ["做一个功能", "需求分析结果"]
    assert detail.run.workspace_mode == "shared"


@pytest.mark.asyncio
async def test_run_binds_selected_workspace(tmp_path):
    engine, store, workflow, runner = setup(tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    workspace = engine.workspaces.create(
        WorkspaceDraft(name="项目工作区", root_path=str(project), mode="shared")
    )
    run = await engine.start_run(
        workflow.id, RunCreate(input="做一个功能", workspace_id=workspace.id)
    )
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert detail.run.workspace_id == workspace.id
    assert detail.run.workspace_path == str(project.resolve())
    assert [item.id for item in await store.list_runs(workspace_id=workspace.id)] == [run.id]


@pytest.mark.asyncio
async def test_parallel_branches_and_join(tmp_path):
    runner = ParallelRunner()
    engine, store, workflow = setup_graph(
        tmp_path,
        runner,
        WorkflowDraft(
            name="并行流程",
            nodes=[
                AgentNode(id="n1", name="起点", prompt="分发", completion_mode="auto"),
                AgentNode(id="n2", name="分支甲", prompt="甲", completion_mode="auto"),
                AgentNode(id="n3", name="分支乙", prompt="乙", completion_mode="auto"),
                AgentNode(id="n4", name="汇合", prompt="汇总", completion_mode="auto"),
            ],
            edges=[
                Edge(id="e1", source="n1", target="n2"),
                Edge(id="e2", source="n1", target="n3"),
                Edge(id="e3", source="n2", target="n4"),
                Edge(id="e4", source="n3", target="n4"),
            ],
        ),
    )
    run = await engine.start_run(workflow.id, RunCreate(input="开始"))
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert runner.max_active >= 2
    assert "分支甲结果" in runner.inputs["n4"]
    assert "分支乙结果" in runner.inputs["n4"]
    assert [node.status for node in detail.nodes] == ["succeeded"] * 4


@pytest.mark.asyncio
async def test_conditional_edge_skips_unmatched_branch(tmp_path):
    runner = JsonRunner('{"status": "ok"}')
    engine, store, workflow = setup_graph(
        tmp_path,
        runner,
        WorkflowDraft(
            name="条件流程",
            nodes=[
                AgentNode(id="n1", name="起点", prompt="判断", completion_mode="auto"),
                AgentNode(id="n2", name="通过", prompt="继续", completion_mode="auto"),
                AgentNode(id="n3", name="失败", prompt="处理失败", completion_mode="auto"),
            ],
            edges=[
                Edge(
                    id="e1",
                    source="n1",
                    target="n2",
                    contract=HandoffContract(format="json"),
                    condition=EdgeCondition(field="status", equals="ok"),
                ),
                Edge(
                    id="e2",
                    source="n1",
                    target="n3",
                    contract=HandoffContract(format="json"),
                    condition=EdgeCondition(field="status", equals="fail"),
                ),
            ],
        ),
    )
    run = await engine.start_run(workflow.id, RunCreate(input="开始"))
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    statuses = {node.node_id: node.status for node in detail.nodes}
    assert statuses == {"n1": "succeeded", "n2": "succeeded", "n3": "skipped"}
    assert runner.executed == ["n1", "n2"]


@pytest.mark.asyncio
async def test_inbox_collects_pending_request_review_and_failure(tmp_path):
    engine, store, workflow, runner = setup(tmp_path / "request", ask=True)
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"waiting_input"})
    items = await store.list_inbox("default")
    assert len(items) == 1
    assert items[0].kind == "request"
    assert items[0].request_kind == "question"
    assert items[0].workspace_id == "default"
    assert items[0].node_name == "需求分析"
    await engine.cancel(run.id)

    review_engine, review_store, review_workflow, _ = setup(tmp_path / "review", confirm_node="n1")
    review_run = await review_engine.start_run(review_workflow.id, RunCreate(input="做一个功能"))
    await wait_for(review_store, review_run.id, {"waiting_review"})
    review_items = await review_store.list_inbox("default")
    assert any(item.kind == "review" for item in review_items)
    await review_engine.cancel(review_run.id)

    failed_engine, failed_store, failed_workflow, _ = setup(tmp_path / "failed", fail_node="n2")
    failed_run = await failed_engine.start_run(failed_workflow.id, RunCreate(input="做一个功能"))
    await wait_for(failed_store, failed_run.id, {"failed"})
    failed_items = await failed_store.list_inbox("default")
    assert any(item.kind == "failed" and item.node_name == "任务执行" for item in failed_items)


@pytest.mark.asyncio
async def test_conversations_persist_and_can_be_reused(tmp_path):
    engine, store, workflow, runner = setup(tmp_path)
    first = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, first.id, {"succeeded"})
    first_detail = await engine.detail(first.id)
    first_conversations = [node.conversation_id for node in first_detail.nodes]
    assert all(first_conversations)
    assert len(first_detail.conversations) == 2
    assert all(message.conversation_id for message in first_detail.messages)

    second = await engine.start_run(
        workflow.id,
        RunCreate(input="继续改进", continue_run_id=first.id),
    )
    await wait_for(store, second.id, {"succeeded"})
    second_detail = await engine.detail(second.id)
    assert [node.conversation_id for node in second_detail.nodes] == first_conversations
    assert len(second_detail.conversations) == 2

    thread = await store.get_conversation(first_conversations[0])
    messages = await store.list_conversation_messages(thread.id)
    assert len(messages) == 2
    assert {message.run_id for message in messages} == {first.id, second.id}
    summaries = await store.list_runs(workspace_id="default")
    assert all(item.conversation_count == 2 for item in summaries)


@pytest.mark.asyncio
async def test_trigger_starts_fresh_and_threaded_runs(tmp_path):
    engine, store, workflow, runner = setup(tmp_path)
    triggers = TriggerService(TriggerRepository(tmp_path), engine.workflows, engine.workspaces)
    scheduler = TriggerScheduler(triggers, engine, poll_seconds=60)
    trigger = triggers.create(
        TriggerDraft(
            name="定时链路",
            workspace_id="default",
            workflow_id=workflow.id,
            input="定时执行",
            interval_minutes=1,
        )
    )
    moment = datetime.now(UTC) + timedelta(minutes=2)
    assert await scheduler.run_due(moment) == 1
    runs = await store.list_runs(workspace_id="default")
    assert len(runs) == 1
    first = runs[0]
    await wait_for(store, first.id, {"succeeded"})
    first_detail = await engine.detail(first.id)

    current = triggers.get(trigger.id)
    triggers.repository.save(
        current.model_copy(
            update={
                "mode": "threaded",
                "last_run_at": None,
                "created_at": moment - timedelta(minutes=2),
            }
        )
    )
    later = moment + timedelta(minutes=2)
    assert await scheduler.run_due(later) == 1
    runs = await store.list_runs(workspace_id="default")
    second = next(run for run in runs if run.id != first.id)
    await wait_for(store, second.id, {"succeeded"})
    second_detail = await engine.detail(second.id)
    assert [node.conversation_id for node in second_detail.nodes] == [
        node.conversation_id for node in first_detail.nodes
    ]
    assert triggers.get(trigger.id).last_run_at is not None

    assert await scheduler.run_due(later) == 0


@pytest.mark.asyncio
async def test_interrupted_run_is_auto_recovered_once(tmp_path):
    engine, store, workflow, runner = setup(tmp_path, interrupt=True)
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"interrupted"})
    assert [item.id for item in await store.list_interrupted_runs()] == [run.id]

    runner.interrupt = False
    assert await engine.recover_interrupted() == 1
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert detail.run.auto_recovered is True
    assert await engine.recover_interrupted() == 0


@pytest.mark.asyncio
async def test_cron_trigger_due_and_webhook_start(tmp_path):
    engine, store, workflow, runner = setup(tmp_path)
    triggers = TriggerService(TriggerRepository(tmp_path), engine.workflows, engine.workspaces)
    trigger = triggers.create(
        TriggerDraft(
            name="cron 触发",
            workspace_id="default",
            workflow_id=workflow.id,
            input="定时执行",
            schedule_type="cron",
            cron="*/5 * * * *",
        )
    )
    timezone = datetime.now().astimezone().tzinfo
    base = datetime(2026, 1, 15, 10, 2, tzinfo=timezone).astimezone(UTC)
    triggers.repository.save(trigger.model_copy(update={"created_at": base}))
    early = datetime(2026, 1, 15, 10, 4, tzinfo=timezone).astimezone(UTC)
    on_time = datetime(2026, 1, 15, 10, 5, tzinfo=timezone).astimezone(UTC)
    assert triggers.due(early) == []
    assert [item.id for item in triggers.due(on_time)] == [trigger.id]

    found = triggers.get_by_webhook_token(trigger.webhook_token)
    run = await start_trigger(engine, found)
    await wait_for(store, run.id, {"succeeded"})
    assert triggers.get_by_webhook_token(trigger.webhook_token).id == trigger.id


@pytest.mark.asyncio
async def test_node_uses_agent_profile_configuration(tmp_path):
    engine, store, workflow, runner = setup(tmp_path, use_profile=True)
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert detail.workflow is not None
    resolved = detail.workflow.nodes[0]
    assert workflow.nodes[0].profile_id
    assert resolved.profile_id == workflow.nodes[0].profile_id
    assert resolved.prompt == "来自 Agent 配置的分析要求"
    assert resolved.platform == "claude_code"
    assert resolved.model == "profile-model"
    assert resolved.permission_mode == "full_auto"
    profile = engine.workflows.agents.list()[0]
    context = runner.contexts[0]
    assert context.platform == "claude_code"
    assert context.system_prompt.startswith("来自 Agent 配置的分析要求")
    assert context.node.skill_ids == profile.skill_ids
    assert any(attempt.config_refs.get("model") == "profile-model" for attempt in detail.attempts)


@pytest.mark.asyncio
async def test_confirm_node_waits_for_review_before_advancing(tmp_path):
    engine, store, workflow, runner = setup(tmp_path, confirm_node="n1")
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"waiting_review"})
    detail = await engine.detail(run.id)
    assert detail.nodes[0].status == "waiting_review"
    assert detail.nodes[0].review_status == "pending"
    assert detail.nodes[1].status == "pending"
    assert detail.attempts[0].status == "succeeded"
    assert len(detail.artifacts) == 1
    assert runner.inputs == ["做一个功能"]

    await engine.review(run.id, detail.nodes[0].id, ReviewRequest(action="approve"))
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert [node.status for node in detail.nodes] == ["succeeded", "succeeded"]
    assert detail.nodes[0].review_status == "approved"
    assert runner.inputs == ["做一个功能", "需求分析结果"]


@pytest.mark.asyncio
async def test_review_changes_reruns_same_node_with_feedback(tmp_path):
    engine, store, workflow, runner = setup(tmp_path, confirm_node="n1")
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"waiting_review"})
    detail = await engine.detail(run.id)
    node_run_id = detail.nodes[0].id

    await engine.review(
        run.id,
        node_run_id,
        ReviewRequest(action="changes", feedback="补充验收标准"),
    )
    await wait_for(store, run.id, {"waiting_review"})
    detail = await engine.detail(run.id)
    assert detail.nodes[0].attempt_count == 2
    assert detail.nodes[0].review_status == "pending"
    assert runner.inputs[-1] == "补充验收标准"
    assert any(
        message.role == "user" and message.content == "补充验收标准" for message in detail.messages
    )

    await engine.review(run.id, node_run_id, ReviewRequest(action="approve"))
    await wait_for(store, run.id, {"succeeded"})
    assert [node.status for node in (await engine.detail(run.id)).nodes] == [
        "succeeded",
        "succeeded",
    ]


@pytest.mark.asyncio
async def test_question_pauses_and_answer_resumes_same_cli_session(tmp_path):
    engine, store, workflow, runner = setup(tmp_path, ask=True)
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"waiting_input"})
    detail = await engine.detail(run.id)
    assert detail.pending_request is not None
    assert detail.pending_request.kind == "question"
    assert detail.nodes[0].status == "waiting_input"
    await engine.answer(
        run.id,
        AnswerRequest(request_id=detail.pending_request.request_id, answers=["目标A"]),
    )
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert [node.status for node in detail.nodes] == ["succeeded", "succeeded"]
    first = next(item for item in detail.artifacts if item.node_run_id == detail.nodes[0].id)
    assert "目标A" in engine.artifacts.read(first.path)


@pytest.mark.asyncio
async def test_retry_failed_node_reuses_upstream_artifact(tmp_path):
    engine, store, workflow, runner = setup(tmp_path, fail_node="n2")
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"failed"})
    detail = await engine.detail(run.id)
    assert [node.status for node in detail.nodes] == ["succeeded", "failed"]
    await engine.retry(run.id, detail.nodes[1].id)
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert [node.status for node in detail.nodes] == ["succeeded", "succeeded"]
    assert detail.nodes[1].attempt_count == 2
    assert len(detail.artifacts) == 2
    assert runner.inputs == ["做一个功能", "需求分析结果", "需求分析结果"]


@pytest.mark.asyncio
async def test_resume_uses_native_session_id_after_interruption(tmp_path):
    engine, store, workflow, runner = setup(tmp_path, interrupt=True)
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"interrupted"})
    detail = await engine.detail(run.id)
    assert detail.attempts[0].session_id == "native-1"
    runner.interrupt = False
    await engine.resume(run.id)
    await wait_for(store, run.id, {"succeeded"})
    assert runner.sessions[-2] == "native-1"
    assert runner.inputs[-2] == "继续之前未完成的任务，并给出最终结果。"


class WaitingRunner:
    """模拟一直等待提问的 CLI 会话。"""

    def __init__(self):
        self.started = asyncio.Event()

    async def run(self, context, emit, ask):
        self.started.set()
        await asyncio.Event().wait()


@pytest.mark.asyncio
async def test_shutdown_stops_session_and_marks_run_interrupted(tmp_path):
    configurations = ConfigurationService(FileRepository(tmp_path))
    agents = AgentProfileService(AgentRepository(tmp_path), configurations)
    workflows = WorkflowService(WorkflowRepository(tmp_path), configurations, agents)
    workspaces = WorkspaceService(WorkspaceRepository(tmp_path), tmp_path)
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    runner = WaitingRunner()
    engine = RunEngine(
        store,
        workflows,
        configurations,
        ArtifactStore(tmp_path),
        lambda platform: runner,
        tmp_path,
        workspaces,
    )
    workflow = workflows.create(
        WorkflowDraft(
            name="中断流程",
            nodes=[AgentNode(id="n1", name="节点", prompt="执行任务")],
        )
    )
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await asyncio.wait_for(runner.started.wait(), 2)

    await engine.shutdown()

    assert (await store.get_run(run.id)).status == "interrupted"
    assert (await store.get_node_runs(run.id))[0].status == "interrupted"
    assert not engine.tasks


@pytest.mark.asyncio
async def test_run_detail_keeps_definition_snapshot(tmp_path):
    engine, store, workflow, runner = setup(tmp_path)
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"succeeded"})
    engine.workflows.update(
        workflow.id,
        WorkflowDraft(
            name="改名后的流程",
            revision=workflow.revision,
            nodes=workflow.nodes,
            edges=workflow.edges,
        ),
    )
    detail = await engine.detail(run.id)
    assert detail.workflow is not None
    assert detail.workflow.name == "测试流程"
    assert detail.workflow.revision == workflow.revision
    assert [attempt.attempt_no for attempt in detail.attempts] == [1, 1]
