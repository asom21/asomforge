# 验证独立对话的创建、筛选和引用保护接口。
# @author tianjun
from fastapi.testclient import TestClient

from asomforge.main import create_app


def setup_client(tmp_path):
    """创建测试客户端。"""
    app = create_app(tmp_path, tmp_path / "workspace")
    return TestClient(app, base_url="http://127.0.0.1")


def create_agent(client):
    """通过接口创建一个可被对话引用的 Agent 配置。"""
    response = client.post(
        "/api/agents",
        json={"name": "聊天 Agent", "platform": "codex", "prompt": "你是聊天助手。"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_chat_create_list_and_node_conversation_filter(tmp_path):
    client = setup_client(tmp_path)
    agent = create_agent(client)
    created = client.post(
        "/api/chats",
        json={"workspace_id": "default", "agent_profile_id": agent["id"], "title": "需求讨论"},
    )
    assert created.status_code == 201, created.text
    chat = created.json()
    assert chat["kind"] == "chat"
    assert chat["title"] == "需求讨论"
    assert chat["agent_name"] == "聊天 Agent"

    listed = client.get("/api/chats", params={"workspace_id": "default"}).json()
    assert [item["id"] for item in listed] == [chat["id"]]
    assert listed[0]["message_count"] == 0
    assert listed[0]["status"] == ""

    detail = client.get(f"/api/chats/{chat['id']}")
    assert detail.status_code == 200
    assert detail.json()["messages"] == []
    assert detail.json()["pending_request"] is None

    assert client.get("/api/conversations").json() == []
    assert client.get(f"/api/conversations/{chat['id']}").status_code == 404
    assert client.get("/api/chats", params={"workspace_id": "missing"}).json() == []
    assert client.get(f"/api/chats/{chat['id']}").json()["conversation"]["kind"] == "chat"


def test_chat_rejects_unknown_references(tmp_path):
    client = setup_client(tmp_path)
    agent = create_agent(client)
    missing_workspace = client.post(
        "/api/chats", json={"workspace_id": "missing", "agent_profile_id": agent["id"]}
    )
    assert missing_workspace.status_code == 404
    missing_agent = client.post(
        "/api/chats", json={"workspace_id": "default", "agent_profile_id": "missing"}
    )
    assert missing_agent.status_code == 404


def test_chat_blocks_agent_and_workspace_deletion(tmp_path):
    client = setup_client(tmp_path)
    project = tmp_path / "project"
    project.mkdir()
    workspace = client.post(
        "/api/workspaces",
        json={"name": "项目", "root_path": str(project)},
    ).json()
    agent = create_agent(client)
    chat = client.post(
        "/api/chats",
        json={"workspace_id": workspace["id"], "agent_profile_id": agent["id"]},
    ).json()

    assert client.delete(f"/api/agents/{agent['id']}").status_code == 409
    assert client.delete(f"/api/workspaces/{workspace['id']}").status_code == 409

    assert client.delete(f"/api/chats/{chat['id']}").status_code == 204
    assert client.delete(f"/api/agents/{agent['id']}").status_code == 204
    assert client.delete(f"/api/workspaces/{workspace['id']}").status_code == 204
