# 验证 Agent 配置 CRUD、revision、Skill 校验和引用保护。
# @author tianjun
from fastapi.testclient import TestClient

from asomforge.main import create_app


def setup_client(tmp_path):
    """创建测试客户端。"""
    app = create_app(tmp_path, tmp_path / "workspace")
    return TestClient(app, base_url="http://127.0.0.1")


def draft(revision: int | None = None):
    """构造 Agent 配置草稿。"""
    return {
        "name": "需求分析 Agent",
        "description": "分析任务目标",
        "platform": "claude_code",
        "prompt": "你负责分析需求并输出结构化说明。",
        "model": "",
        "skill_ids": [],
        "permission_mode": "approval",
        "allow_questions": True,
        "revision": revision,
    }


def test_agent_profile_create_update_and_revision_conflict(tmp_path):
    client = setup_client(tmp_path)
    created = client.post("/api/agents", json=draft())
    assert created.status_code == 201, created.text
    agent = created.json()
    assert agent["revision"] == 1
    assert agent["card"]["role"] == "需求分析 Agent"
    assert "分析任务目标" in agent["card"]["summary"]
    assert agent["card"]["needs"]
    assert agent["card"]["outputs"]
    assert agent["card"]["handoff_hint"]
    assert client.get("/api/agents").json()[0]["id"] == agent["id"]

    updated = client.put(
        f"/api/agents/{agent['id']}",
        json={**draft(1), "name": "改名 Agent"},
    )
    assert updated.status_code == 200
    assert updated.json()["revision"] == 2
    assert updated.json()["name"] == "改名 Agent"
    assert updated.json()["card"]["role"] == "改名 Agent"

    conflict = client.put(f"/api/agents/{agent['id']}", json=draft(1))
    assert conflict.status_code == 409


def test_agent_profile_rejects_missing_skill(tmp_path):
    client = setup_client(tmp_path)
    response = client.post(
        "/api/agents", json={**draft(), "skill_ids": ["00000000-0000-0000-0000-000000000000"]}
    )
    assert response.status_code == 422
    assert "Skill" in response.json()["detail"]


def test_agent_profile_cannot_be_deleted_while_referenced(tmp_path):
    client = setup_client(tmp_path)
    agent = client.post("/api/agents", json=draft()).json()
    organization = client.post(
        "/api/organizations",
        json={
            "name": "引用 Agent 的组织",
            "nodes": [{"id": "n1", "profile_id": agent["id"], "name": "分析"}],
            "edges": [],
        },
    )
    assert organization.status_code == 201, organization.text
    blocked = client.delete(f"/api/agents/{agent['id']}")
    assert blocked.status_code == 409
    assert "引用" in blocked.json()["detail"]

    client.delete(f"/api/organizations/{organization.json()['id']}")
    removed = client.delete(f"/api/agents/{agent['id']}")
    assert removed.status_code == 204
    assert client.get("/api/agents").json() == []


def test_organization_rejects_missing_agent_profile(tmp_path):
    client = setup_client(tmp_path)
    response = client.post(
        "/api/organizations",
        json={
            "name": "缺失 Agent",
            "nodes": [{"id": "n1", "profile_id": "missing", "name": "分析"}],
            "edges": [],
        },
    )
    assert response.status_code == 404
