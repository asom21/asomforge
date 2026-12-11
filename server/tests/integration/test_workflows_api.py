# 验证 Workflow 接口、revision 冲突、有向图校验和活动运行锁定。
# @author tianjun
import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from asomforge.main import create_app
from asomforge.runner.contracts import NodeRun, Run
from asomforge.runner.store import RunStore


def setup_client(tmp_path):
    app = create_app(tmp_path)
    return app, TestClient(app, base_url="http://127.0.0.1")


def draft(revision: int | None = None):
    return {
        "name": "测试流程",
        "revision": revision,
        "nodes": [
            {
                "id": "n1",
                "name": "需求分析",
                "prompt": "分析需求",
                "platform": "codex",
            },
            {
                "id": "n2",
                "name": "任务执行",
                "prompt": "执行任务",
                "platform": "claude_code",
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
    _, client = setup_client(tmp_path)
    created = client.post("/api/workflows", json=draft())
    assert created.status_code == 201, created.text
    workflow = created.json()
    assert workflow["revision"] == 1
    assert client.get("/api/workflows").json()[0]["id"] == workflow["id"]
    updated = client.put(
        f"/api/workflows/{workflow['id']}",
        json=draft(revision=1),
    )
    assert updated.status_code == 200
    assert updated.json()["revision"] == 2
    conflict = client.put(
        f"/api/workflows/{workflow['id']}",
        json=draft(revision=1),
    )
    assert conflict.status_code == 409


def branch_payload():
    """构造一个分叉并汇合的四节点流程。"""
    payload = draft()
    payload["nodes"] = [
        {"id": "n1", "name": "起点", "prompt": "分发"},
        {"id": "n2", "name": "分支甲", "prompt": "甲"},
        {"id": "n3", "name": "分支乙", "prompt": "乙"},
        {"id": "n4", "name": "汇合", "prompt": "汇总"},
    ]
    payload["edges"] = [
        {"id": "e1", "source": "n1", "target": "n2", "contract": {"format": "text"}},
        {"id": "e2", "source": "n1", "target": "n3", "contract": {"format": "text"}},
        {"id": "e3", "source": "n2", "target": "n4", "contract": {"format": "text"}},
        {"id": "e4", "source": "n3", "target": "n4", "contract": {"format": "text"}},
    ]
    return payload


def test_branching_workflow_is_accepted(tmp_path):
    _, client = setup_client(tmp_path)
    response = client.post("/api/workflows", json=branch_payload())
    assert response.status_code == 201, response.text
    assert len(response.json()["edges"]) == 4


def test_workflow_rejects_multiple_roots_and_cycles(tmp_path):
    _, client = setup_client(tmp_path)
    multiple_roots = branch_payload()
    multiple_roots["edges"] = [edge for edge in multiple_roots["edges"] if edge["id"] != "e1"]
    multiple_roots["edges"] = [edge for edge in multiple_roots["edges"] if edge["id"] != "e2"]
    assert client.post("/api/workflows", json=multiple_roots).status_code == 422

    cycle = branch_payload()
    cycle["edges"].append(
        {"id": "e5", "source": "n4", "target": "n2", "contract": {"format": "text"}}
    )
    response = client.post("/api/workflows", json=cycle)
    assert response.status_code == 422
    assert "环" in response.text


def test_workflow_rejects_inconsistent_branch_contracts_and_text_conditions(tmp_path):
    _, client = setup_client(tmp_path)
    mixed = branch_payload()
    mixed["edges"][1]["contract"] = {"format": "json"}
    assert client.post("/api/workflows", json=mixed).status_code == 422

    conditional_text = branch_payload()
    conditional_text["edges"][0]["condition"] = {"field": "status", "equals": "ok"}
    assert client.post("/api/workflows", json=conditional_text).status_code == 422

    conditional_json = branch_payload()
    for edge in conditional_json["edges"]:
        if edge["source"] == "n1":
            edge["contract"] = {"format": "json"}
    conditional_json["edges"][0]["condition"] = {"field": "status", "equals": "ok"}
    conditional_json["edges"][1]["condition"] = {"field": "status", "equals": "fail"}
    accepted = client.post("/api/workflows", json=conditional_json)
    assert accepted.status_code == 201, accepted.text


def test_workflow_update_blocked_during_active_run(tmp_path):
    _, client = setup_client(tmp_path)
    workflow = client.post("/api/workflows", json=draft()).json()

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
        json=draft(revision=1),
    )
    assert blocked.status_code == 409
    assert "已锁定" in blocked.json()["detail"]
