# 验证 Workflow 线性执行、产物交接、人工提问和回答继续。
# @author tianjun
import asyncio

import pytest

from asomforge.configuration.resources.contracts import Draft
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.execution.artifacts import ArtifactStore
from asomforge.execution.contracts import AgentMessage, AgentRunResult, AnswerRequest, RunCreate
from asomforge.execution.engine import RunEngine
from asomforge.execution.store import RunStore
from asomforge.infrastructure.files import FileRepository
from asomforge.workflow.contracts import (
    AgentNode,
    Edge,
    HandoffContract,
    WorkflowDraft,
)
from asomforge.workflow.repository import WorkflowRepository
from asomforge.workflow.service import WorkflowService


class FakeRunner:
    def __init__(self, ask: bool = False, fail_node: str | None = None):
        self.ask = ask
        self.fail_node = fail_node
        self.failed = False
        self.inputs: list[str] = []

    async def start(self, context):
        self.inputs.append(context.input_text)
        if self.ask and context.allow_questions:
            return AgentRunResult(
                status="waiting_input",
                question="请补充目标",
                messages=[
                    AgentMessage(role="user", content=context.input_text),
                    AgentMessage(role="assistant", content="需要补充目标"),
                ],
            )
        if context.node.id == self.fail_node and not self.failed:
            self.failed = True
            return AgentRunResult(status="failed", error="模拟失败")
        return self._complete(context)

    async def resume(self, context, answer):
        self.inputs.append(f"answer:{answer}")
        return AgentRunResult(
            status="completed",
            final_text=f"{context.node.name}结果",
            messages=[
                AgentMessage(role="user", content=context.input_text),
                AgentMessage(role="assistant", content=f"{context.node.name}结果"),
            ],
        )

    def _complete(self, context):
        text = f"{context.node.name}结果"
        return AgentRunResult(
            status="completed",
            final_text=text,
            messages=[
                AgentMessage(role="user", content=context.input_text),
                AgentMessage(role="assistant", content=text),
            ],
        )


def setup(tmp_path, ask: bool = False, fail_node: str | None = None):
    configurations = ConfigurationService(FileRepository(tmp_path))
    model = configurations.save(
        "models",
        Draft(
            name="test-model",
            config={
                "base_url": "https://example.com/v1",
                "models": [{"id": "test-model"}],
                "default_model_id": "test-model",
            },
        ),
    )
    skill = configurations.save(
        "skills",
        Draft(config={"content": "---\nname: test-skill\ndescription: 测试技能\n---\n# Skill"}),
    )
    mcp = configurations.save(
        "mcp",
        Draft(name="test-mcp", config={"command": "python"}),
    )
    workflows = WorkflowService(WorkflowRepository(tmp_path), configurations)
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    runner = FakeRunner(ask, fail_node)
    engine = RunEngine(store, workflows, configurations, ArtifactStore(tmp_path), runner)
    workflow = workflows.create(
        WorkflowDraft(
            name="测试流程",
            nodes=[
                AgentNode(
                    id="n1",
                    name="需求分析",
                    prompt="分析需求",
                    model_id=model.id,
                    skill_ids=[skill.id],
                    mcp_ids=[mcp.id],
                    allow_questions=ask,
                ),
                AgentNode(
                    id="n2",
                    name="任务执行",
                    prompt="执行任务",
                    model_id=model.id,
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


@pytest.mark.asyncio
async def test_ask_user_pauses_and_resumes_same_node(tmp_path):
    engine, store, workflow, runner = setup(tmp_path, ask=True)
    run = await engine.start_run(workflow.id, RunCreate(input="做一个功能"))
    await wait_for(store, run.id, {"waiting_input"})
    detail = await engine.detail(run.id)
    assert detail.pending_question is not None
    assert detail.nodes[0].status == "waiting_input"
    await engine.answer(
        run.id,
        detail.nodes[0].id,
        AnswerRequest(answer="目标A"),
    )
    await wait_for(store, run.id, {"succeeded"})
    detail = await engine.detail(run.id)
    assert [node.status for node in detail.nodes] == ["succeeded", "succeeded"]
    assert "answer:目标A" in runner.inputs
    assert runner.inputs[-1] == "需求分析结果"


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
