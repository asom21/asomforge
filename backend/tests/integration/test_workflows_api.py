# 验证 Workflow 接口、revision 冲突、线性图校验和活动运行锁定。
# @author tianjun
import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from asomforge.configuration.resources.contracts import Draft
from asomforge.execution.contracts import NodeRun, Run
from asomforge.execution.store import RunStore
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


def test_workflow_update_blocked_during_active_run(tmp_path):
    _, client, model = setup_client(tmp_path)
    workflow = client.post("/api/workflows", json=draft(model.id)).json()

    async def seed():
        """插入一条执行中的 Run，模拟活动运行。"""
        store = RunStore(tmp_path / "runs" / "runs.sqlite3")
        now = datetime.now(UTC)
        run = Run(
            id=str(uuid4()),
            workflow_id=workflow["id"],
            workflow_revision=1,
            title="活动运行",
            input="继续",
            status="running",
            created_at=now,
            started_at=now,
        )
        node = NodeRun(
            id=str(uuid4()),
            run_id=run.id,
            node_id="n1",
            name="需求分析",
            order_index=0,
            status="ready",
            created_at=now,
        )
        await store.create_run(run, [node], workflow_snapshot="{}")

    asyncio.run(seed())
    blocked = client.put(
        f"/api/workflows/{workflow['id']}",
        json=draft(model.id, revision=1),
    )
    assert blocked.status_code == 409
    assert "已锁定" in blocked.json()["detail"]
