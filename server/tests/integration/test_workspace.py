# 验证 git worktree、非 git 回退和启动中断状态核查。
# @author tianjun
import shutil
import sqlite3
import subprocess
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from asomforge.runner.contracts import Attempt, NodeRun, Run, RuntimeRequest
from asomforge.runner.store import RunStore
from asomforge.runner.workspace import prepare_workspace


def git(cwd, *args):
    """执行测试用 git 命令。"""
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.mark.asyncio
async def test_worktree_is_created_per_run_and_shared_by_nodes(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git 不可用")
    project = tmp_path / "project"
    project.mkdir()
    git(project, "init")
    git(project, "config", "user.email", "test@example.com")
    git(project, "config", "user.name", "Test")
    (project / "README.md").write_text("hello", "utf-8")
    git(project, "add", "README.md")
    git(project, "commit", "-m", "init")

    workspace = await prepare_workspace(tmp_path, "run-12345678", str(project), "worktree")

    assert workspace.mode == "worktree"
    assert workspace.is_git
    assert workspace.path.is_dir()
    assert workspace.path != project
    assert workspace.branch.startswith("asomforge/run-")
    assert (workspace.path / "README.md").read_text("utf-8") == "hello"


@pytest.mark.asyncio
async def test_non_git_project_falls_back_to_shared_directory(tmp_path):
    project = tmp_path / "plain"
    project.mkdir()
    workspace = await prepare_workspace(tmp_path, "run-1", str(project), "worktree")
    assert workspace.mode == "shared"
    assert workspace.path == project.resolve()


@pytest.mark.asyncio
async def test_startup_marks_unfinished_runs_and_requests_interrupted(tmp_path):
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    now = datetime.now(UTC)
    run = Run(
        id=str(uuid4()),
        workflow_id="workflow",
        workflow_revision=1,
        title="中断",
        input="任务",
        status="running",
        created_at=now,
        started_at=now,
    )
    node = NodeRun(
        id=str(uuid4()),
        run_id=run.id,
        node_id="n1",
        name="节点",
        status="running",
        created_at=now,
    )
    await store.create_run(run, [node], "{}")
    attempt = Attempt(
        id=str(uuid4()),
        node_run_id=node.id,
        attempt_no=1,
        platform="claude_code",
        status="running",
        started_at=now,
    )
    await store.create_attempt(attempt)
    await store.update_node_run(node.id, current_attempt_id=attempt.id)

    await store.interrupt_unfinished()

    assert (await store.get_run(run.id)).status == "interrupted"
    assert (await store.get_node_run(node.id)).status == "interrupted"
    assert (await store.get_attempt(attempt.id)).status == "interrupted"


@pytest.mark.asyncio
async def test_old_messages_table_is_migrated_before_conversation_index(tmp_path):
    path = tmp_path / "runs" / "runs.sqlite3"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE messages (id TEXT PRIMARY KEY, run_id TEXT NOT NULL, "
            "node_run_id TEXT NOT NULL, attempt_id TEXT NOT NULL, seq INTEGER NOT NULL, "
            "role TEXT NOT NULL, content TEXT NOT NULL, tool_name TEXT, tool_call_id TEXT, "
            "tool_calls TEXT, created_at TEXT NOT NULL)"
        )
    store = RunStore(path)
    await store.list_runs()
    with sqlite3.connect(path) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(messages)")}
    assert "conversation_id" in columns


async def seed_pending_request(store: RunStore, request_id: str) -> RuntimeRequest:
    """插入一个等待回答的 Run、节点与运行时请求。"""
    now = datetime.now(UTC)
    run = Run(
        id=str(uuid4()),
        workflow_id="workflow",
        workflow_revision=1,
        title="等待回答",
        input="任务",
        status="waiting_input",
        created_at=now,
        started_at=now,
    )
    node = NodeRun(
        id=str(uuid4()),
        run_id=run.id,
        node_id="n1",
        name="节点",
        status="waiting_input",
        created_at=now,
    )
    await store.create_run(run, [node], "{}")
    attempt = Attempt(
        id=str(uuid4()),
        node_run_id=node.id,
        attempt_no=1,
        platform="claude_code",
        status="waiting_input",
        started_at=now,
    )
    await store.create_attempt(attempt)
    await store.update_node_run(node.id, current_attempt_id=attempt.id)
    request = RuntimeRequest(
        id=str(uuid4()),
        run_id=run.id,
        node_run_id=node.id,
        attempt_id=attempt.id,
        request_id=request_id,
        kind="question",
        prompt="请补充信息",
        status="pending",
    )
    await store.add_request(request)
    return request


@pytest.mark.asyncio
async def test_answering_request_only_updates_its_own_run(tmp_path):
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    first = await seed_pending_request(store, "same-request")
    second = await seed_pending_request(store, "same-request")

    answered = await store.answer_request(first.id, {"answers": ["A"]})

    assert answered.id == first.id
    assert (await store.get_request(first.run_id, "same-request")).status == "answered"
    assert (await store.get_request(second.run_id, "same-request")).status == "pending"
