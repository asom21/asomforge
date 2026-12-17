# 验证定时任务接口、引用校验、revision 冲突和 Webhook 入口。
# @author tianjun
from fastapi.testclient import TestClient

from asomforge.main import create_app


def setup_client(tmp_path):
    """创建测试客户端。"""
    app = create_app(tmp_path, tmp_path / "workspace")
    return TestClient(app, base_url="http://127.0.0.1")


def organization_payload():
    """构造单成员组织模板。"""
    return {
        "name": "定时组织",
        "nodes": [{"id": "n1", "name": "执行", "prompt": "执行任务"}],
        "edges": [],
    }


def create_instance(client, name="定时实例"):
    """在默认工作区创建一个组织实例。"""
    organization = client.post("/api/organizations", json=organization_payload()).json()
    instance = client.post(
        "/api/instances",
        json={"name": name, "organization_id": organization["id"], "workspace_id": "default"},
    )
    assert instance.status_code == 201, instance.text
    return organization, instance.json()


def schedule_payload(instance_id: str, revision: int | None = None, **overrides):
    """构造定时任务草稿，可覆盖排期字段。"""
    payload = {
        "name": "每小时检查",
        "organization_instance_id": instance_id,
        "title": "定时检查",
        "input": "检查当前项目状态",
        "schedule_type": "interval",
        "interval_minutes": 60,
        "cron": "",
        "enabled": True,
        "revision": revision,
    }
    payload.update(overrides)
    return payload


def test_schedule_create_update_and_delete(tmp_path):
    client = setup_client(tmp_path)
    organization, instance = create_instance(client)
    created = client.post("/api/schedules", json=schedule_payload(instance["id"]))
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["revision"] == 1
    assert (
        client.get("/api/schedules", params={"workspace_id": "default"}).json()[0]["id"]
        == task["id"]
    )

    updated = client.put(
        f"/api/schedules/{task['id']}",
        json={**schedule_payload(instance["id"], 1), "interval_minutes": 30},
    )
    assert updated.status_code == 200
    assert updated.json()["interval_minutes"] == 30
    assert updated.json()["revision"] == 2

    conflict = client.put(
        f"/api/schedules/{task['id']}",
        json=schedule_payload(instance["id"], 1),
    )
    assert conflict.status_code == 409

    blocked = client.delete(f"/api/instances/{instance['id']}")
    assert blocked.status_code == 409
    assert "定时任务" in blocked.json()["detail"]
    assert client.delete(f"/api/schedules/{task['id']}").status_code == 204
    assert client.get("/api/schedules").json() == []
    assert client.delete(f"/api/instances/{instance['id']}").status_code == 204
    assert client.delete(f"/api/organizations/{organization['id']}").status_code == 204


def test_schedule_cron_schedule_and_validation(tmp_path):
    client = setup_client(tmp_path)
    _, instance = create_instance(client)
    created = client.post(
        "/api/schedules",
        json=schedule_payload(
            instance["id"], schedule_type="cron", cron="*/5 * * * *", interval_minutes=60
        ),
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["schedule_type"] == "cron"
    assert task["cron"] == "*/5 * * * *"
    assert len(task["webhook_token"]) == 32

    invalid = client.post(
        "/api/schedules",
        json=schedule_payload(instance["id"], schedule_type="cron", cron="60 * * * *"),
    )
    assert invalid.status_code == 422
    assert "cron" in invalid.json()["detail"]
    empty = client.post(
        "/api/schedules",
        json=schedule_payload(instance["id"], schedule_type="cron", cron=""),
    )
    assert empty.status_code == 422

    updated = client.put(
        f"/api/schedules/{task['id']}",
        json=schedule_payload(instance["id"], 1, schedule_type="interval", interval_minutes=15),
    )
    assert updated.status_code == 200
    assert updated.json()["schedule_type"] == "interval"
    assert updated.json()["cron"] == ""
    assert updated.json()["webhook_token"] == task["webhook_token"]


def test_webhook_requires_valid_token_and_enabled_schedule(tmp_path):
    client = setup_client(tmp_path)
    assert client.post("/api/schedules/hooks/missing").status_code == 404
    _, instance = create_instance(client)
    disabled = client.post(
        "/api/schedules", json=schedule_payload(instance["id"], enabled=False)
    ).json()
    blocked = client.post(f"/api/schedules/hooks/{disabled['webhook_token']}")
    assert blocked.status_code == 409


def test_schedule_rejects_unknown_instance(tmp_path):
    client = setup_client(tmp_path)
    response = client.post(
        "/api/schedules",
        json=schedule_payload("00000000-0000-0000-0000-000000000000"),
    )
    assert response.status_code == 404
