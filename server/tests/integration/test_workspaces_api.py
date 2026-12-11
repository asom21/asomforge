# 验证工作区登记、默认工作区保护、运行绑定和删除约束。
# @author tianjun
import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from asomforge.main import create_app
from asomforge.runner.contracts import NodeRun, Run
from asomforge.runner.store import RunStore


def setup_client(tmp_path):
    """创建带默认工作区的应用和测试客户端。"""
    app = create_app(tmp_path)
    return app, TestClient(app, base_url="http://127.0.0.1")


def draft(root_path: str, revision: int | None = None):
    """构造项目工作区草稿。"""
    return {
        "name": "示例项目",
        "root_path": root_path,
        "mode": "worktree",
        "revision": revision,
    }


def test_default_workspace_is_seeded_and_protected(tmp_path):
    _, client = setup_client(tmp_path)
    workspaces = client.get("/api/workspaces").json()
    assert [item["id"] for item in workspaces] == ["default"]
    default = workspaces[0]
    assert default["kind"] == "scratch"
    assert default["mode"] == "shared"

    blocked = client.delete("/api/workspaces/default")
    assert blocked.status_code == 409
    assert "默认工作区" in blocked.json()["detail"]


def test_project_workspace_create_update_and_delete(tmp_path):
    _, client = setup_client(tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    created = client.post("/api/workspaces", json=draft(str(project)))
    assert created.status_code == 201, created.text
    workspace = created.json()
    assert workspace["kind"] == "project"
    assert workspace["revision"] == 1

    duplicate = client.post("/api/workspaces", json=draft(str(project)))
    assert duplicate.status_code == 409

    updated = client.put(
        f"/api/workspaces/{workspace['id']}",
        json={**draft(str(project)), "name": "改名项目", "mode": "shared", "revision": 1},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "改名项目"
    assert updated.json()["mode"] == "shared"

    conflict = client.put(
        f"/api/workspaces/{workspace['id']}",
        json={**draft(str(project)), "revision": 1},
    )
    assert conflict.status_code == 409

    removed = client.delete(f"/api/workspaces/{workspace['id']}")
    assert removed.status_code == 204
    assert len(client.get("/api/workspaces").json()) == 1


def test_workspace_with_runs_cannot_be_deleted(tmp_path):
    _, client = setup_client(tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    workspace = client.post("/api/workspaces", json=draft(str(project))).json()

    async def seed():
        """写入一条绑定该工作区的运行记录。"""
        store = RunStore(tmp_path / "runs" / "runs.sqlite3")
        now = datetime.now(UTC)
        run = Run(
            id=str(uuid4()),
            workflow_id="workflow",
            workflow_revision=1,
            title="已有运行",
            input="任务",
            status="succeeded",
            workspace_id=workspace["id"],
            created_at=now,
            started_at=now,
        )
        node = NodeRun(
            id=str(uuid4()),
            run_id=run.id,
            node_id="n1",
            name="节点",
            status="succeeded",
            created_at=now,
        )
        await store.create_run(run, [node], "{}")

    asyncio.run(seed())
    response = client.delete(f"/api/workspaces/{workspace['id']}")
    assert response.status_code == 409
    assert "运行记录" in response.json()["detail"]


def test_runs_can_be_filtered_by_workspace(tmp_path):
    _, client = setup_client(tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    workspace = client.post("/api/workspaces", json=draft(str(project))).json()

    async def seed():
        """写入两个不同工作区的运行记录。"""
        store = RunStore(tmp_path / "runs" / "runs.sqlite3")
        now = datetime.now(UTC)
        for workspace_id, title in (("default", "默认任务"), (workspace["id"], "项目任务")):
            run = Run(
                id=str(uuid4()),
                workflow_id="workflow",
                workflow_revision=1,
                title=title,
                input="任务",
                status="succeeded",
                workspace_id=workspace_id,
                created_at=now,
                started_at=now,
            )
            node = NodeRun(
                id=str(uuid4()),
                run_id=run.id,
                node_id="n1",
                name="节点",
                status="succeeded",
                created_at=now,
            )
            await store.create_run(run, [node], "{}")

    asyncio.run(seed())
    runs = client.get("/api/runs", params={"workspace_id": workspace["id"]}).json()
    assert [run["title"] for run in runs] == ["项目任务"]
    assert runs[0]["workspace_id"] == workspace["id"]
