# 验证定时触发 CRUD、引用校验和 revision 冲突。
# @author tianjun
from fastapi.testclient import TestClient

from asomforge.main import create_app


def setup_client(tmp_path):
    """创建测试客户端。"""
    app = create_app(tmp_path)
    return TestClient(app, base_url="http://127.0.0.1")


def workflow_payload():
    """构造单节点流程模板。"""
    return {
        "name": "定时流程",
        "nodes": [{"id": "n1", "name": "执行", "prompt": "执行任务"}],
        "edges": [],
    }


def trigger_payload(workflow_id: str, revision: int | None = None, **overrides):
    """构造定时触发草稿，可覆盖排期字段。"""
    payload = {
        "name": "每小时检查",
        "workspace_id": "default",
        "workflow_id": workflow_id,
        "title": "定时检查",
        "input": "检查当前项目状态",
        "schedule_type": "interval",
        "interval_minutes": 60,
        "cron": "",
        "mode": "fresh",
        "enabled": True,
        "revision": revision,
    }
    payload.update(overrides)
    return payload


def test_trigger_create_update_and_delete(tmp_path):
    client = setup_client(tmp_path)
    workflow = client.post("/api/workflows", json=workflow_payload()).json()
    created = client.post("/api/triggers", json=trigger_payload(workflow["id"]))
    assert created.status_code == 201, created.text
    trigger = created.json()
    assert trigger["revision"] == 1
    assert (
        client.get("/api/triggers", params={"workspace_id": "default"}).json()[0]["id"]
        == trigger["id"]
    )

    updated = client.put(
        f"/api/triggers/{trigger['id']}",
        json={**trigger_payload(workflow["id"], 1), "interval_minutes": 30},
    )
    assert updated.status_code == 200
    assert updated.json()["interval_minutes"] == 30
    assert updated.json()["revision"] == 2

    conflict = client.put(
        f"/api/triggers/{trigger['id']}",
        json=trigger_payload(workflow["id"], 1),
    )
    assert conflict.status_code == 409

    removed = client.delete(f"/api/triggers/{trigger['id']}")
    assert removed.status_code == 204
    assert client.get("/api/triggers").json() == []


def test_trigger_blocks_workflow_and_workspace_deletion(tmp_path):
    client = setup_client(tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    workspace = client.post(
        "/api/workspaces",
        json={"name": "项目", "root_path": str(project), "mode": "shared"},
    ).json()
    workflow = client.post("/api/workflows", json=workflow_payload()).json()
    trigger = client.post(
        "/api/triggers",
        json={**trigger_payload(workflow["id"]), "workspace_id": workspace["id"]},
    ).json()

    workflow_blocked = client.delete(f"/api/workflows/{workflow['id']}")
    assert workflow_blocked.status_code == 409
    workspace_blocked = client.delete(f"/api/workspaces/{workspace['id']}")
    assert workspace_blocked.status_code == 409

    assert client.delete(f"/api/triggers/{trigger['id']}").status_code == 204
    assert client.delete(f"/api/workflows/{workflow['id']}").status_code == 204
    assert client.delete(f"/api/workspaces/{workspace['id']}").status_code == 204


def test_trigger_cron_schedule_and_validation(tmp_path):
    client = setup_client(tmp_path)
    workflow = client.post("/api/workflows", json=workflow_payload()).json()
    created = client.post(
        "/api/triggers",
        json=trigger_payload(
            workflow["id"], schedule_type="cron", cron="*/5 * * * *", interval_minutes=60
        ),
    )
    assert created.status_code == 201, created.text
    trigger = created.json()
    assert trigger["schedule_type"] == "cron"
    assert trigger["cron"] == "*/5 * * * *"
    assert len(trigger["webhook_token"]) == 32

    invalid = client.post(
        "/api/triggers",
        json=trigger_payload(workflow["id"], schedule_type="cron", cron="60 * * * *"),
    )
    assert invalid.status_code == 422
    assert "cron" in invalid.json()["detail"]
    empty = client.post(
        "/api/triggers",
        json=trigger_payload(workflow["id"], schedule_type="cron", cron=""),
    )
    assert empty.status_code == 422

    updated = client.put(
        f"/api/triggers/{trigger['id']}",
        json=trigger_payload(workflow["id"], 1, schedule_type="interval", interval_minutes=15),
    )
    assert updated.status_code == 200
    assert updated.json()["schedule_type"] == "interval"
    assert updated.json()["cron"] == ""
    assert updated.json()["webhook_token"] == trigger["webhook_token"]


def test_webhook_requires_valid_token_and_enabled_trigger(tmp_path):
    client = setup_client(tmp_path)
    workflow = client.post("/api/workflows", json=workflow_payload()).json()
    assert client.post("/api/triggers/hooks/missing").status_code == 404
    disabled = client.post(
        "/api/triggers", json=trigger_payload(workflow["id"], enabled=False)
    ).json()
    blocked = client.post(f"/api/triggers/hooks/{disabled['webhook_token']}")
    assert blocked.status_code == 409


def test_trigger_rejects_unknown_workspace_or_workflow(tmp_path):
    client = setup_client(tmp_path)
    missing_workspace = client.post(
        "/api/triggers",
        json={**trigger_payload("missing"), "workspace_id": "missing"},
    )
    assert missing_workspace.status_code == 404

    workflow = client.post("/api/workflows", json=workflow_payload()).json()
    missing_workflow = client.post(
        "/api/triggers",
        json={**trigger_payload("missing"), "workflow_id": "missing"},
    )
    assert missing_workflow.status_code == 404
    assert workflow["id"]
