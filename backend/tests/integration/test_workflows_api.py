# 验证 Workflow 接口、revision 冲突和线性图校验。
# @author tianjun
from fastapi.testclient import TestClient

from asomforge.configuration.resources.contracts import Draft
from asomforge.main import create_app


def setup_client(tmp_path):
    app = create_app(tmp_path)
    service = app.state.service
    model = service.save(
        "models",
        Draft(
            name="测试模型",
            config={
                "base_url": "https://example.com/v1",
                "models": [{"id": "test-model"}],
                "default_model_id": "test-model",
            },
        ),
    )
    return app, TestClient(app, base_url="http://127.0.0.1"), model


def draft(model_id: str, revision: int | None = None):
    return {
        "name": "测试流程",
        "revision": revision,
        "nodes": [
            {
                "id": "n1",
                "name": "需求分析",
                "prompt": "分析需求",
                "model_id": model_id,
            },
            {
                "id": "n2",
                "name": "任务执行",
                "prompt": "执行任务",
                "model_id": model_id,
            },
        ],
        "edges": [
            {
                "id": "e1",
                "source": "n1",
                "target": "n2",
                "contract": {"format": "text"},
            }
        ],
    }


def test_workflow_create_read_and_revision_conflict(tmp_path):
    _, client, model = setup_client(tmp_path)
    created = client.post("/api/workflows", json=draft(model.id))
    assert created.status_code == 201, created.text
    workflow = created.json()
    assert workflow["revision"] == 1
    assert client.get("/api/workflows").json()[0]["id"] == workflow["id"]
    updated = client.put(
        f"/api/workflows/{workflow['id']}",
        json=draft(model.id, revision=1),
    )
    assert updated.status_code == 200
    assert updated.json()["revision"] == 2
    conflict = client.put(
        f"/api/workflows/{workflow['id']}",
        json=draft(model.id, revision=1),
    )
    assert conflict.status_code == 409


def test_branching_workflow_is_rejected(tmp_path):
    _, client, model = setup_client(tmp_path)
    payload = draft(model.id)
    payload["nodes"].append(
        {
            "id": "n3",
            "name": "第三节点",
            "prompt": "继续",
            "model_id": model.id,
        }
    )
    payload["edges"].append(
        {"id": "e2", "source": "n1", "target": "n3", "contract": {"format": "text"}}
    )
    response = client.post("/api/workflows", json=payload)
    assert response.status_code == 422
