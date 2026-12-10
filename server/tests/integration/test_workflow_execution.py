# 验证线性执行、CLI 提问回答、失败重试和原生会话恢复。
# @author tianjun
import asyncio

import pytest

from asomforge.configuration.resources.contracts import Draft
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.infrastructure.files import FileRepository
from asomforge.runner.artifacts import ArtifactStore
from asomforge.runner.contracts import (
    AgentMessage,
    AgentRunResult,
    AnswerRequest,
    RunCreate,
    SessionRequest,
)
from asomforge.runner.engine import RunEngine
from asomforge.runner.store import RunStore
from asomforge.workflow.contracts import (
    AgentNode,
    Edge,
    HandoffContract,
    WorkflowDraft,
)
from asomforge.workflow.repository import WorkflowRepository
from asomforge.workflow.service import WorkflowService


class FakeRunner:
    def __init__(self, ask: bool = False, fail_node: str | None = None, interrupt: bool = False):
        self.ask = ask
        self.fail_node = fail_node
        self.interrupt = interrupt
        self.failed = False
        self.inputs: list[str] = []
        self.sessions: list[str] = []

    async def run(self, context, emit, ask):
        self.inputs.append(context.input_text)
        self.sessions.append(context.session_id)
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
):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    configurations = ConfigurationService(FileRepository(tmp_path))
    skill = configurations.save(
        "skills",
        Draft(config={"content": "---\nname: test-skill\ndescription: 测试技能\n---\n# Skill"}),
    )
    workflows = WorkflowService(WorkflowRepository(tmp_path), configurations)
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    runner = FakeRunner(ask, fail_node, interrupt)
    engine = RunEngine(
        store,
        workflows,
        configurations,
        ArtifactStore(tmp_path),
        lambda platform: runner,
        tmp_path,
    )
    workflow = workflows.create(
        WorkflowDraft(
            name="测试流程",
            workspace_path=str(workspace),
            nodes=[
                AgentNode(
                    id="n1",
                    name="需求分析",
                    prompt="分析需求",
                    skill_ids=[skill.id],
                    allow_questions=ask,
                ),
                AgentNode(
                    id="n2",
                    name="任务执行",
                    prompt="执行任务",
                    allow_questions=False,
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
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    configurations = ConfigurationService(FileRepository(tmp_path))
    workflows = WorkflowService(WorkflowRepository(tmp_path), configurations)
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    runner = WaitingRunner()
    engine = RunEngine(
        store,
        workflows,
        configurations,
        ArtifactStore(tmp_path),
        lambda platform: runner,
        tmp_path,
    )
    workflow = workflows.create(
        WorkflowDraft(
            name="中断流程",
            workspace_path=str(workspace),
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
            workspace_path=workflow.workspace_path,
            nodes=workflow.nodes,
            edges=workflow.edges,
        ),
    )
    detail = await engine.detail(run.id)
    assert detail.workflow is not None
    assert detail.workflow.name == "测试流程"
    assert detail.workflow.revision == workflow.revision
    assert [attempt.attempt_no for attempt in detail.attempts] == [1, 1]
