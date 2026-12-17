# 验证组织模板接口、协作图校验、版本冲突和组织实例生命周期。
# @author tianjun
import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from asomforge.main import create_app
from asomforge.runner.contracts import NodeRun, Run
from asomforge.runner.store import RunStore


def setup_client(tmp_path):
    """创建带临时数据目录的应用和测试客户端。"""
    app = create_app(tmp_path, tmp_path / "workspace")
    return app, TestClient(app, base_url="http://127.0.0.1")


def org_draft(revision: int | None = None):
    """构造一个双成员组织草稿。"""
    return {
        "name": "测试组织",
        "description": "负责交付",
        "revision": revision,
        "nodes": [
            {"id": "n1", "name": "需求分析", "prompt": "分析需求", "platform": "claude_code"},
            {"id": "n2", "name": "任务执行", "prompt": "执行任务", "platform": "claude_code"},
        ],
        "edges": [{"id": "e1", "source": "n1", "target": "n2"}],
    }


def branch_payload():
    """构造一个允许成环的组织图。"""
    payload = org_draft()
    payload["nodes"] = [
        {"id": "n1", "name": "起点", "prompt": "分发"},
        {"id": "n2", "name": "分支甲", "prompt": "甲"},
        {"id": "n3", "name": "分支乙", "prompt": "乙"},
        {"id": "n4", "name": "汇合", "prompt": "汇总"},
    ]
    payload["edges"] = [
        {"id": "e1", "source": "n1", "target": "n2"},
        {"id": "e2", "source": "n1", "target": "n3"},
        {"id": "e3", "source": "n2", "target": "n4"},
        {"id": "e4", "source": "n3", "target": "n4"},
        {"id": "e5", "source": "n4", "target": "n2"},
    ]
    return payload


def test_organization_create_read_and_revision_conflict(tmp_path):
    _, client = setup_client(tmp_path)
    created = client.post("/api/organizations", json=org_draft())
    assert created.status_code == 201, created.text
    organization = created.json()
    assert organization["revision"] == 1
    assert organization["edges"][0]["source_handle"] == "right"
    assert organization["edges"][0]["target_handle"] == "left"
    assert client.get("/api/organizations").json()[0]["id"] == organization["id"]
    updated = client.put(
        f"/api/organizations/{organization['id']}",
        json=org_draft(revision=1),
    )
    assert updated.status_code == 200
    assert updated.json()["revision"] == 2
    conflict = client.put(
        f"/api/organizations/{organization['id']}",
        json=org_draft(revision=1),
    )
    assert conflict.status_code == 409


def test_organization_graph_allows_cycles_and_branches(tmp_path):
    _, client = setup_client(tmp_path)
    response = client.post("/api/organizations", json=branch_payload())
    assert response.status_code == 201, response.text
    assert len(response.json()["edges"]) == 5


def test_organization_graph_validation_rules(tmp_path):
    _, client = setup_client(tmp_path)
    bad_handle = org_draft()
    bad_handle["edges"][0]["source_handle"] = "middle"
    assert client.post("/api/organizations", json=bad_handle).status_code == 422

    multiple_roots = branch_payload()
    multiple_roots["edges"] = [
        {"id": "e3", "source": "n2", "target": "n4"},
        {"id": "e4", "source": "n3", "target": "n4"},
    ]
    assert client.post("/api/organizations", json=multiple_roots).status_code == 422

    self_loop = org_draft()
    self_loop["edges"].append({"id": "e2", "source": "n1", "target": "n1"})
    assert client.post("/api/organizations", json=self_loop).status_code == 422

    duplicate = org_draft()
    duplicate["edges"].append({"id": "e2", "source": "n1", "target": "n2"})
    assert client.post("/api/organizations", json=duplicate).status_code == 422

    unknown = org_draft()
    unknown["edges"].append({"id": "e2", "source": "n2", "target": "missing"})
    assert client.post("/api/organizations", json=unknown).status_code == 422

    codex = org_draft()
    codex["nodes"][1]["platform"] = "codex"
    response = client.post("/api/organizations", json=codex)
    assert response.status_code == 422
    assert "Claude" in response.json()["detail"]


def test_organization_rejects_contract_and_condition_fields(tmp_path):
    _, client = setup_client(tmp_path)
    payload = org_draft()
    payload["edges"][0]["contract"] = {"format": "text"}
    assert client.post("/api/organizations", json=payload).status_code == 422

    payload = org_draft()
    payload["edges"][0]["condition"] = {"field": "status", "equals": "ok"}
    assert client.post("/api/organizations", json=payload).status_code == 422


def test_organization_edge_handles_roundtrip(tmp_path):
    _, client = setup_client(tmp_path)
    payload = org_draft()
    payload["edges"][0]["source_handle"] = "bottom"
    payload["edges"][0]["target_handle"] = "top"
    response = client.post("/api/organizations", json=payload)
    assert response.status_code == 201, response.text
    edge = response.json()["edges"][0]
    assert edge["source_handle"] == "bottom"
    assert edge["target_handle"] == "top"


def test_instance_install_upgrade_and_delete_guards(tmp_path):
    _, client = setup_client(tmp_path)
    project = tmp_path / "plain"
    project.mkdir()
    workspace = client.post(
        "/api/workspaces", json={"name": "项目", "root_path": str(project)}
    ).json()
    organization = client.post("/api/organizations", json=org_draft()).json()
    created = client.post(
        "/api/instances",
        json={
            "name": "交付组",
            "organization_id": organization["id"],
            "workspace_id": workspace["id"],
        },
    )
    assert created.status_code == 201, created.text
    instance = created.json()
    assert instance["worktree_kind"] == "shared"
    assert instance["organization_revision"] == 1
    assert instance["organization_snapshot"]["id"] == organization["id"]

    second = client.post(
        "/api/instances",
        json={
            "name": "第二组",
            "organization_id": organization["id"],
            "workspace_id": workspace["id"],
        },
    )
    assert second.status_code == 409
    assert "非 git" in second.json()["detail"]

    updated_org = client.put(
        f"/api/organizations/{organization['id']}", json=org_draft(revision=1)
    ).json()
    assert updated_org["revision"] == 2
    assert client.get(f"/api/instances/{instance['id']}").json()["organization_revision"] == 1
    upgraded = client.post(
        f"/api/instances/{instance['id']}/upgrade", json={"organization_revision": 2}
    )
    assert upgraded.status_code == 200, upgraded.text
    assert upgraded.json()["organization_revision"] == 2
    assert upgraded.json()["organization_snapshot"]["revision"] == 2

    assert client.delete(f"/api/organizations/{organization['id']}").status_code == 409
    assert client.delete(f"/api/workspaces/{workspace['id']}").status_code == 409
    assert client.delete(f"/api/instances/{instance['id']}").status_code == 204
    assert client.delete(f"/api/organizations/{organization['id']}").status_code == 204
    assert client.delete(f"/api/workspaces/{workspace['id']}").status_code == 204


def test_instance_upgrade_and_delete_blocked_by_active_run(tmp_path):
    _, client = setup_client(tmp_path)
    organization = client.post("/api/organizations", json=org_draft()).json()
    instance = client.post(
        "/api/instances",
        json={
            "name": "默认交付组",
            "organization_id": organization["id"],
            "workspace_id": "default",
        },
    ).json()
    client.put(f"/api/organizations/{organization['id']}", json=org_draft(revision=1))

    async def seed():
        """写入一条执行中的实例运行记录。"""
        store = RunStore(tmp_path / "runs" / "runs.sqlite3")
        now = datetime.now(UTC)
        run = Run(
            id=str(uuid4()),
            organization_id=organization["id"],
            organization_revision=1,
            instance_id=instance["id"],
            workspace_id="default",
            title="活动运行",
            input="继续",
            status="running",
            created_at=now,
            started_at=now,
        )
        visit = NodeRun(
            id=str(uuid4()),
            run_id=run.id,
            node_id="n1",
            visit_no=1,
            name="需求分析",
            status="running",
            created_at=now,
        )
        await store.create_run(run, visit, "{}", "{}")

    asyncio.run(seed())
    upgrade = client.post(
        f"/api/instances/{instance['id']}/upgrade", json={"organization_revision": 2}
    )
    assert upgrade.status_code == 409
    blocked = client.delete(f"/api/instances/{instance['id']}")
    assert blocked.status_code == 409
    assert "执行任务" in blocked.json()["detail"]
