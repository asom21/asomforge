# 验证组织运行：交接生效、循环图、持久会话、验收、上限、互斥和自动恢复。
# @author tianjun
import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from asomforge.agent.repository import AgentRepository
from asomforge.agent.service import AgentProfileService
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.infrastructure.files import FileRepository
from asomforge.organization.contracts import (
    AgentNode,
    Edge,
    InstanceDraft,
    OrganizationDraft,
)
from asomforge.organization.repository import InstanceRepository, OrganizationRepository
from asomforge.organization.service import InstanceService, OrganizationService
from asomforge.runner import engine as engine_module
from asomforge.runner.artifacts import ArtifactStore
from asomforge.runner.contracts import (
    AgentMessage,
    AgentRunResult,
    AnswerRequest,
    ReviewRequest,
    RunCreate,
    SessionRequest,
)
from asomforge.runner.engine import RESUME_PROMPT, RunEngine
from asomforge.runner.store import RunStore
from asomforge.schedule.contracts import ScheduledTaskDraft
from asomforge.schedule.repository import ScheduleRepository
from asomforge.schedule.scheduler import ScheduleScheduler
from asomforge.schedule.service import ScheduleService
from asomforge.workspace.contracts import WorkspaceDraft
from asomforge.workspace.repository import WorkspaceRepository
from asomforge.workspace.service import WorkspaceService


class FakeRunner:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []
        self.counts: dict[str, int] = {}

    async def run(self, context, emit, ask):
        self.calls.append(context)
        count = self.counts.get(context.node.id, 0) + 1
        self.counts[context.node.id] = count
        return await self.handler(context, emit, ask, count)


def node(node_id: str, mode: str = "auto", **overrides) -> AgentNode:
    payload = {
        "id": node_id,
        "name": overrides.pop("name", node_id.upper()),
        "prompt": overrides.pop("prompt", f"{node_id} 的职责"),
        "platform": "claude_code",
        "completion_mode": mode,
        "allow_questions": False,
    }
    payload.update(overrides)
    return AgentNode(**payload)


def edge(source: str, target: str, edge_id: str | None = None) -> Edge:
    return Edge(id=edge_id or f"{source}-{target}", source=source, target=target)


def ok(context, text: str | None = None) -> AgentRunResult:
    session = context.session_id or f"session-{context.node.id}"
    return AgentRunResult(
        status="completed", final_text=text or f"{context.node.name}产物", session_id=session
    )


def setup(tmp_path):
    configurations = ConfigurationService(FileRepository(tmp_path))
    agents = AgentProfileService(AgentRepository(tmp_path), configurations)
    organizations = OrganizationService(OrganizationRepository(tmp_path), configurations, agents)
    workspaces = WorkspaceService(WorkspaceRepository(tmp_path), tmp_path, tmp_path / "workspace")
    instances = InstanceService(InstanceRepository(tmp_path), organizations, workspaces, tmp_path)
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    instances.bind_runtime(store.has_active_run, store.cleanup_instance_conversations)
    return {
        "configurations": configurations,
        "organizations": organizations,
        "workspaces": workspaces,
        "instances": instances,
        "store": store,
    }


def make_engine(env, runner):
    return RunEngine(
        env["store"],
        env["organizations"],
        env["instances"],
        env["configurations"],
        ArtifactStore(env["store"].path.parents[1]),
        lambda platform: runner,
    )


async def make_instance(env, nodes, edges, name="实例", mode="auto", workspace_id="default"):
    if isinstance(nodes, list) and nodes and isinstance(nodes[0], str):
        nodes = [node(item, mode) for item in nodes]
    organization = env["organizations"].create(
        OrganizationDraft(name=f"{name}组织", nodes=nodes, edges=edges)
    )
    instance = await env["instances"].create(
        InstanceDraft(name=name, organization_id=organization.id, workspace_id=workspace_id)
    )
    return organization, instance


async def wait_status(store: RunStore, run_id: str, statuses: set[str], timeout: float = 15):
    async with asyncio.timeout(timeout):
        while True:
            run = await store.get_run(run_id)
            if run.status in statuses:
                return run
            await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_confirm_handoff_delivers_package_and_persistent_sessions(tmp_path):
    env = setup(tmp_path)
    calls: list = []

    async def handler(context, emit, ask, count):
        calls.append(context)
        if context.node.id == "a":
            await context.propose_handoff("b", "完成分析", ["要点1"])
        return ok(context)

    runner = FakeRunner(handler)
    engine = make_engine(env, runner)
    _, instance = await make_instance(
        env,
        [node("a", "confirm", name="分析"), node("b")],
        [edge("a", "b")],
    )
    run = await engine.start_run(instance.id, RunCreate(input="做任务"))
    await wait_status(env["store"], run.id, {"waiting_review"})
    detail = await engine.detail(run.id)
    assert detail.nodes[0].status == "waiting_review"
    assert detail.handoffs[0].status == "proposed"
    assert any(item.kind == "review" for item in await env["store"].list_inbox())
    with pytest.raises(ConfigurationError) as blocked:
        await engine.start_run(instance.id, RunCreate(input="并发任务"))
    assert blocked.value.status == 409

    await engine.review(run.id, detail.nodes[0].id, ReviewRequest(action="approve"))
    await wait_status(env["store"], run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert [(item.node_id, item.status) for item in detail.nodes] == [
        ("a", "handed_off"),
        ("b", "succeeded"),
    ]
    assert detail.handoffs[0].status == "consumed"
    child = calls[-1]
    assert child.node.id == "b"
    assert "来自「分析」" in child.input_text
    assert "完成分析" in child.input_text
    assert "要点1" in child.input_text
    assert "分析产物" in child.input_text
    assert "角色" in child.input_text
    assert "交接提示" in child.input_text
    conversation_a = await env["store"].get_conversation(detail.nodes[0].conversation_id)
    conversation_b = await env["store"].get_conversation(detail.nodes[1].conversation_id)
    assert conversation_a.session_id == "session-a"
    assert conversation_b.session_id == "session-b"

    run2 = await engine.start_run(instance.id, RunCreate(input="第二任务"))
    async with asyncio.timeout(15):
        while runner.counts.get("a", 0) < 2:
            await asyncio.sleep(0.01)
    assert calls[-1].input_text == "第二任务"
    assert calls[-1].session_id == "session-a"
    await engine.cancel(run2.id)
    await engine.shutdown()


@pytest.mark.asyncio
async def test_cycle_reuses_same_node_session_across_visits(tmp_path):
    env = setup(tmp_path)
    inputs: dict[str, list[str]] = {}

    async def handler(context, emit, ask, count):
        inputs.setdefault(context.node.id, []).append(context.input_text)
        if context.node.id == "a":
            await context.propose_handoff("b", "开始", [])
        elif context.node.id == "b" and count == 1:
            await context.propose_handoff("c", "甲", [])
            await context.propose_handoff("d", "终点", [])
        elif context.node.id == "b":
            await context.propose_handoff("d", "复核", [])
        elif context.node.id == "c":
            await context.propose_handoff("b", "回到 b", [])
        return ok(context)

    runner = FakeRunner(handler)
    engine = make_engine(env, runner)
    _, instance = await make_instance(
        env,
        ["a", "b", "c", "d"],
        [edge("a", "b"), edge("b", "c"), edge("b", "d"), edge("c", "b")],
    )
    run = await engine.start_run(instance.id, RunCreate(input="循环任务"))
    await wait_status(env["store"], run.id, {"succeeded", "failed"})
    detail = await engine.detail(run.id)
    assert detail.run.status == "succeeded", (detail.run.error, [n.error for n in detail.nodes])
    visits = [(item.node_id, item.visit_no, item.status) for item in detail.nodes]
    assert ("b", 1, "handed_off") in visits
    assert ("b", 2, "handed_off") in visits
    assert ("c", 1, "handed_off") in visits
    assert ("d", 1, "succeeded") in visits
    assert ("d", 2, "succeeded") in visits
    b_contexts = [call for call in runner.calls if call.node.id == "b"]
    assert [call.session_id for call in b_contexts] == ["", "session-b"]
    assert "来自「C」" in inputs["b"][1]
    assert "回到 b" in inputs["b"][1]
    await engine.shutdown()


@pytest.mark.asyncio
async def test_handoff_overwrites_target_and_rejects_invalid_target(tmp_path):
    env = setup(tmp_path)

    async def handler(context, emit, ask, count):
        if context.node.id == "a":
            await context.propose_handoff("b", "第一版", [])
            await context.propose_handoff("b", "第二版", [])
            with pytest.raises(ValueError):
                await context.propose_handoff("missing", "无效", [])
            with pytest.raises(ValueError):
                await context.propose_handoff("a", "自己", [])
        return ok(context)

    engine = make_engine(env, FakeRunner(handler))
    _, instance = await make_instance(env, ["a", "b"], [edge("a", "b")])
    run = await engine.start_run(instance.id, RunCreate(input="覆盖"))
    await wait_status(env["store"], run.id, {"succeeded", "failed"})
    detail = await engine.detail(run.id)
    assert detail.run.status == "succeeded"
    assert len(detail.handoffs) == 1
    assert detail.handoffs[0].summary == "第二版"
    await engine.shutdown()


@pytest.mark.asyncio
async def test_missing_handoff_corrects_then_fails(tmp_path):
    env = setup(tmp_path)

    async def retry_handler(context, emit, ask, count):
        if context.node.id == "a" and count == 3:
            await context.propose_handoff("b", "终于交接", [])
        return ok(context)

    engine = make_engine(env, FakeRunner(retry_handler))
    _, instance = await make_instance(env, ["a", "b"], [edge("a", "b")])
    run = await engine.start_run(instance.id, RunCreate(input="纠正"))
    await wait_status(env["store"], run.id, {"succeeded", "failed"})
    detail = await engine.detail(run.id)
    assert detail.run.status == "succeeded"
    assert detail.nodes[0].attempt_count == 3
    assert any("没有产生最终文本" not in msg.content for msg in detail.messages)
    assert any("handoff" in msg.content for msg in detail.messages)

    async def broken_handler(context, emit, ask, count):
        return ok(context)

    broken_runner = FakeRunner(broken_handler)
    broken_engine = make_engine(env, broken_runner)
    project = tmp_path / "project"
    project.mkdir()
    workspace = env["workspaces"].create(WorkspaceDraft(name="项目", root_path=str(project)))
    _, second_instance = await make_instance(
        env, ["a", "b"], [edge("a", "b")], name="实例二", workspace_id=workspace.id
    )
    failed = await broken_engine.start_run(second_instance.id, RunCreate(input="失败"))
    await wait_status(env["store"], failed.id, {"failed"})
    detail = await broken_engine.detail(failed.id)
    assert detail.nodes[0].status == "failed"
    assert detail.nodes[0].attempt_count == 3
    assert "已重试 2 次" in (detail.nodes[0].error or "")
    assert any(item.kind == "failed" for item in await env["store"].list_inbox())
    await engine.shutdown()
    await broken_engine.shutdown()


@pytest.mark.asyncio
async def test_review_changes_discards_proposals_and_reuses_session(tmp_path):
    env = setup(tmp_path)
    a_inputs: list[str] = []

    async def handler(context, emit, ask, count):
        if context.node.id == "a":
            a_inputs.append(context.input_text)
            await context.propose_handoff("b", "旧摘要" if count == 1 else "新摘要", [])
        return ok(context)

    runner = FakeRunner(handler)
    engine = make_engine(env, runner)
    _, instance = await make_instance(env, [node("a", "confirm"), node("b")], [edge("a", "b")])
    run = await engine.start_run(instance.id, RunCreate(input="评审"))
    await wait_status(env["store"], run.id, {"waiting_review"})
    detail = await engine.detail(run.id)
    await engine.review(
        run.id,
        detail.nodes[0].id,
        ReviewRequest(action="changes", feedback="请重做"),
    )
    await wait_status(env["store"], run.id, {"waiting_review"})
    detail = await engine.detail(run.id)
    proposed = [item for item in detail.handoffs if item.source_node_run_id == detail.nodes[0].id]
    assert len(proposed) == 1
    assert proposed[0].summary == "新摘要"
    assert a_inputs == ["评审", "请重做"]
    assert detail.nodes[0].attempt_count == 2
    await engine.review(run.id, detail.nodes[0].id, ReviewRequest(action="approve"))
    await wait_status(env["store"], run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert "新摘要" in runner.calls[-1].input_text
    assert "旧摘要" not in runner.calls[-1].input_text
    await engine.shutdown()


@pytest.mark.asyncio
async def test_edge_limit_pauses_and_resolves_from_inbox(tmp_path):
    env = setup(tmp_path)

    async def handler(context, emit, ask, count):
        if context.node.id == "a":
            await context.propose_handoff("b", "开始", [])
        elif context.node.id == "b":
            await context.propose_handoff("c", "继续", [])
        elif context.node.id == "c":
            await context.propose_handoff("b", "回来", [])
        return ok(context)

    engine = make_engine(env, FakeRunner(handler))
    _, instance = await make_instance(
        env, ["a", "b", "c"], [edge("a", "b"), edge("b", "c"), edge("c", "b")]
    )
    run = await engine.start_run(instance.id, RunCreate(input="上限"))
    await wait_status(env["store"], run.id, {"waiting_limit"})
    detail = await engine.detail(run.id)
    paused = next(item for item in detail.nodes if item.limit_pause)
    assert paused.limit_pause["violations"][0]["kind"] == "edge"
    assert paused.limit_pause["violations"][0]["limit"] == 3
    inbox = await env["store"].list_inbox()
    assert any(item.kind == "limit" and item.node_run_id == paused.id for item in inbox)
    assert not any(item.kind == "review" and item.node_run_id == paused.id for item in inbox)
    before = len(detail.nodes)
    await engine.resolve_limit(run.id, paused.id)
    async with asyncio.timeout(15):
        while True:
            detail = await engine.detail(run.id)
            if len(detail.nodes) > before or detail.run.status == "failed":
                break
            await asyncio.sleep(0.01)
    assert len(detail.nodes) > before
    await engine.cancel(run.id)
    await engine.shutdown()


@pytest.mark.asyncio
async def test_activation_limit_pauses_with_kind_activations(tmp_path, monkeypatch):
    monkeypatch.setattr(engine_module, "ACTIVATION_LIMIT", 4)
    monkeypatch.setattr(engine_module, "EDGE_HANDOFF_LIMIT", 100)
    env = setup(tmp_path)

    async def handler(context, emit, ask, count):
        if context.node.id == "a":
            await context.propose_handoff("b", "开始", [])
        elif context.node.id == "b":
            await context.propose_handoff("c", "继续", [])
        elif context.node.id == "c":
            await context.propose_handoff("b", "回来", [])
        return ok(context)

    engine = make_engine(env, FakeRunner(handler))
    _, instance = await make_instance(
        env, ["a", "b", "c"], [edge("a", "b"), edge("b", "c"), edge("c", "b")]
    )
    run = await engine.start_run(instance.id, RunCreate(input="激活上限"))
    await wait_status(env["store"], run.id, {"waiting_limit"})
    detail = await engine.detail(run.id)
    paused = next(item for item in detail.nodes if item.limit_pause)
    assert paused.limit_pause["violations"][0]["kind"] == "activations"
    assert paused.limit_pause["violations"][0]["limit"] == 4
    await engine.cancel(run.id)
    await engine.shutdown()


@pytest.mark.asyncio
async def test_question_answer_and_failure_retry(tmp_path):
    env = setup(tmp_path)
    failed_once = False

    async def a_handler(context, emit, ask, count):
        nonlocal failed_once
        if context.node.id == "a":
            answer = await ask(
                SessionRequest(request_id="q-1", kind="question", prompt="请补充目标", options=[])
            )
            await context.propose_handoff("b", "给b", [])
            await context.propose_handoff("c", "给c", [])
            return ok(context, f"A结果：{answer.text}")
        if context.node.id == "b" and not failed_once:
            failed_once = True
            return AgentRunResult(status="failed", error="模拟失败")
        return ok(context)

    engine = make_engine(env, FakeRunner(a_handler))
    _, instance = await make_instance(env, ["a", "b", "c"], [edge("a", "b"), edge("a", "c")])
    run = await engine.start_run(instance.id, RunCreate(input="提问"))
    await wait_status(env["store"], run.id, {"waiting_input"})
    detail = await engine.detail(run.id)
    request = detail.pending_request
    assert request is not None
    assert any(item.kind == "request" for item in await env["store"].list_inbox())
    await engine.answer(run.id, AnswerRequest(request_id=request.request_id, text="完成登录"))
    await wait_status(env["store"], run.id, {"failed"})
    detail = await engine.detail(run.id)
    failed_node = next(item for item in detail.nodes if item.status == "failed")
    assert failed_node.node_id == "b", detail.run.error
    assert any(
        item.status in ("canceled", "succeeded", "handed_off")
        for item in detail.nodes
        if item.node_id == "c"
    ), [(item.node_id, item.status) for item in detail.nodes]
    assert any(item.kind == "failed" for item in await env["store"].list_inbox())
    a_visit = next(item for item in detail.nodes if item.node_id == "a")
    a_artifact = next(item for item in detail.artifacts if item.id == a_visit.output_artifact_id)
    assert "完成登录" in (tmp_path / a_artifact.path).read_text(encoding="utf-8")

    await engine.retry(run.id, failed_node.id)
    await wait_status(env["store"], run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    retried = next(item for item in detail.nodes if item.id == failed_node.id)
    assert retried.status == "succeeded"
    await engine.shutdown()


@pytest.mark.asyncio
async def test_interrupted_run_auto_recovers_with_saved_session(tmp_path):
    env = setup(tmp_path)
    gate = asyncio.Event()

    async def first_handler(context, emit, ask, count):
        if context.input_text == "第二次" and count == 2:
            await emit(AgentMessage(role="assistant", content="处理中"))
            await gate.wait()
        return ok(context, "第一次产物" if context.input_text != "第二次" else "第二次产物")

    first_runner = FakeRunner(first_handler)
    engine = make_engine(env, first_runner)
    _, instance = await make_instance(env, ["a"], [])
    run1 = await engine.start_run(instance.id, RunCreate(input="第一次"))
    await wait_status(env["store"], run1.id, {"succeeded"})
    run2 = await engine.start_run(instance.id, RunCreate(input="第二次"))
    async with asyncio.timeout(15):
        while True:
            visits = await env["store"].get_node_runs(run2.id)
            if visits and visits[0].status == "running" and first_runner.counts.get("a", 0) >= 2:
                break
            await asyncio.sleep(0.01)
    await engine.shutdown()
    assert (await env["store"].get_run(run2.id)).status == "interrupted"

    second_env = setup_from_existing(env)
    resumed_calls = []

    async def second_handler(context, emit, ask, count):
        resumed_calls.append(context)
        return ok(context, "恢复产物")

    second_engine = make_engine(second_env, FakeRunner(second_handler))
    assert await second_engine.recover_interrupted() == 1
    resumed = await wait_status(env["store"], run2.id, {"succeeded"})
    assert resumed.auto_recovered is True
    assert resumed_calls[0].session_id == "session-a"
    assert resumed_calls[0].input_text == RESUME_PROMPT
    assert await second_engine.recover_interrupted() == 0
    await second_engine.shutdown()


def setup_from_existing(env):
    """复用同一批服务对象，模拟应用重启后的新引擎。"""
    env["instances"].bind_runtime(
        env["store"].has_active_run, env["store"].cleanup_instance_conversations
    )
    return env


@pytest.mark.asyncio
async def test_schedule_skips_when_instance_busy(tmp_path):
    env = setup(tmp_path)
    gate = asyncio.Event()

    async def handler(context, emit, ask, count):
        await gate.wait()
        return ok(context)

    engine = make_engine(env, FakeRunner(handler))
    _, instance = await make_instance(env, ["a"], [])
    schedules = ScheduleService(ScheduleRepository(tmp_path), env["instances"])
    task = schedules.create(
        ScheduledTaskDraft(
            name="忙时跳过",
            organization_instance_id=instance.id,
            input="定时输入",
            interval_minutes=1,
        )
    )
    run = await engine.start_run(instance.id, RunCreate(input="占位"))
    async with asyncio.timeout(15):
        while not (await env["store"].get_node_runs(run.id))[0].status == "running":
            await asyncio.sleep(0.01)
    scheduler = ScheduleScheduler(schedules, engine, 0.1)
    started = await scheduler.run_due(datetime.now(UTC) + timedelta(minutes=2))
    assert started == 0
    saved = schedules.get(task.id)
    assert saved.last_status == "skipped"
    assert "正在执行任务" in saved.last_message
    assert len(await env["store"].list_runs(instance_id=instance.id)) == 1
    gate.set()
    await wait_status(env["store"], run.id, {"succeeded"})
    await engine.shutdown()
