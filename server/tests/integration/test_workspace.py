# 验证组织实例 worktree 生命周期、非 git 回退和启动中断状态核查。
# @author tianjun
import shutil
import sqlite3
import subprocess
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from asomforge.runner.contracts import Attempt, NodeRun, Run, RuntimeRequest
from asomforge.runner.store import RunStore
from asomforge.runner.workspace import (
    prepare_instance_workspace,
    remove_instance_workspace,
    worktree_is_dirty,
)


def git(cwd, *args):
    """执行测试用 git 命令。"""
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def init_repo(path):
    """初始化带一次提交的 git 仓库。"""
    path.mkdir()
    git(path, "init")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "Test")
    (path / "README.md").write_text("hello", "utf-8")
    git(path, "add", "README.md")
    git(path, "commit", "-m", "init")


def make_run(workspace_id: str = "default", status: str = "running") -> Run:
    """构造满足新契约的测试运行记录。"""
    now = datetime.now(UTC)
    return Run(
        id=str(uuid4()),
        organization_id="organization",
        organization_revision=1,
        instance_id="instance",
        workspace_id=workspace_id,
        title="任务",
        input="任务",
        status=status,
        created_at=now,
        started_at=now,
    )


def make_visit(run_id: str, status: str = "running") -> NodeRun:
    """构造测试节点访问记录。"""
    return NodeRun(
        id=str(uuid4()),
        run_id=run_id,
        node_id="n1",
        visit_no=1,
        name="节点",
        status=status,
        created_at=datetime.now(UTC),
    )


@pytest.mark.asyncio
async def test_instance_worktree_is_stable_and_removed_keeping_branch(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git 不可用")
    project = tmp_path / "project"
    init_repo(project)

    workspace = await prepare_instance_workspace(tmp_path, "instance-12345678", str(project))
    assert workspace.kind == "worktree"
    assert workspace.is_git
    assert workspace.path.is_dir()
    assert workspace.path != project
    assert workspace.branch == "asomforge/org-instance"
    assert (workspace.path / "README.md").read_text("utf-8") == "hello"

    again = await prepare_instance_workspace(tmp_path, "instance-12345678", str(project))
    assert again.path == workspace.path
    assert again.branch == workspace.branch

    (workspace.path / "README.md").write_text("changed", "utf-8")
    assert await worktree_is_dirty(workspace.path)
    await remove_instance_workspace(str(project), workspace.path)
    assert not workspace.path.exists()
    branches = subprocess.run(
        ["git", "branch", "--list", workspace.branch],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert workspace.branch in branches


@pytest.mark.asyncio
async def test_non_git_project_falls_back_to_shared_directory(tmp_path):
    project = tmp_path / "plain"
    project.mkdir()
    workspace = await prepare_instance_workspace(tmp_path, "instance-1", str(project))
    assert workspace.kind == "shared"
    assert not workspace.is_git
    assert workspace.path == project.resolve()
    assert workspace.branch == ""


@pytest.mark.asyncio
async def test_startup_marks_unfinished_runs_and_requests_interrupted(tmp_path):
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    run = make_run()
    node = make_visit(run.id)
    await store.create_run(run, node, "{}", "{}")
    attempt = Attempt(
        id=str(uuid4()),
        node_run_id=node.id,
        attempt_no=1,
        platform="claude_code",
        status="running",
        started_at=datetime.now(UTC),
    )
    await store.create_attempt(attempt)
    await store.update_node_run(node.id, current_attempt_id=attempt.id)

    await store.interrupt_unfinished()

    assert (await store.get_run(run.id)).status == "interrupted"
    assert (await store.get_node_run(node.id)).status == "interrupted"
    assert (await store.get_attempt(attempt.id)).status == "interrupted"


@pytest.mark.asyncio
async def test_old_database_schema_is_rebuilt_for_organization_runs(tmp_path):
    path = tmp_path / "runs" / "runs.sqlite3"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE messages (id TEXT PRIMARY KEY, run_id TEXT NOT NULL, "
            "node_run_id TEXT NOT NULL, attempt_id TEXT NOT NULL, seq INTEGER NOT NULL, "
            "role TEXT NOT NULL, content TEXT NOT NULL, tool_name TEXT, tool_call_id TEXT, "
            "tool_calls TEXT, created_at TEXT NOT NULL)"
        )
        db.execute("CREATE TABLE runs (id TEXT PRIMARY KEY, workflow_id TEXT)")
    store = RunStore(path)
    assert await store.list_runs() == []
    with sqlite3.connect(path) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(messages)")}
        version = db.execute("PRAGMA user_version").fetchone()[0]
        run_columns = {row[1] for row in db.execute("PRAGMA table_info(runs)")}
    assert "conversation_id" in columns
    assert version == 2
    assert "organization_id" in run_columns
    assert "workflow_id" not in run_columns


async def seed_pending_request(store: RunStore, request_id: str) -> RuntimeRequest:
    """插入一个等待回答的 Run、节点与运行时请求。"""
    run = make_run(status="waiting_input")
    node = make_visit(run.id, status="waiting_input")
    await store.create_run(run, node, "{}", "{}")
    attempt = Attempt(
        id=str(uuid4()),
        node_run_id=node.id,
        attempt_no=1,
        platform="claude_code",
        status="waiting_input",
        started_at=datetime.now(UTC),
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
