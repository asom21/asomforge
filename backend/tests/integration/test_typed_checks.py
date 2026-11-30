# 验证检查编排全程返回领域结果，并在未登记路径仍执行严格校验。
# @author tianjun
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from asomforge.configuration.checks.contracts import (
    CheckOutcome,
    CheckResult,
    McpCheckDetails,
)
from asomforge.configuration.resources.contracts import Draft
from asomforge.main import build_services, create_app


def save_mcp(app):
    return app.state.service.save("mcp", Draft(name="typed", config={"command": "fixture"}))


@pytest.mark.asyncio
async def test_check_service_returns_typed_result_and_records_details(tmp_path, monkeypatch):
    async def connected(*args):
        return CheckOutcome(
            status="passed",
            code="connected",
            message="已连接",
            details=McpCheckDetails(transport="stdio", protocol="v1", tools=0),
        )

    monkeypatch.setattr("asomforge.runtimes.mcp.check_mcp", connected)
    app = create_app(tmp_path)
    resource = save_mcp(app)
    result = await build_services(app.state.service, tmp_path, 1, 1)[0].run(resource)
    assert isinstance(result, CheckResult)
    assert result.details.tools == 0
    stored = app.state.service.repository.get("mcp", resource.id).last_check
    assert stored == result


@pytest.mark.asyncio
async def test_invalid_result_is_checked_even_after_resource_deleted(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    resource = save_mcp(app)

    async def invalid(*args):
        app.state.service.delete("mcp", resource.id)
        return {"status": "passsed", "code": "connected", "message": "不合法"}

    monkeypatch.setattr("asomforge.runtimes.mcp.check_mcp", invalid)
    with pytest.raises(ValidationError):
        await build_services(app.state.service, tmp_path, 1, 1)[0].run(resource)


def test_legacy_details_rejected_without_rewriting(tmp_path):
    app = create_app(tmp_path)
    resource = app.state.service.save(
        "models",
        Draft(
            name="typed", config={"base_url": "http://localhost/v1", "models": [{"id": "alpha"}]}
        ),
    )
    path = tmp_path / "config" / "models" / f"{resource.id}.json"
    data = resource.model_dump(mode="json")
    data["last_check"] = dict(
        status="passed",
        code="discovered",
        message="旧发现",
        resource_id=resource.id,
        revision=1,
        cwd=str(tmp_path),
        checked_at=datetime.now(UTC).isoformat(),
        details={"models": 1},
    )
    import json

    from fastapi.testclient import TestClient

    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.get(f"/api/configurations/models/{resource.id}").status_code == 422
    assert client.get("/api/configurations/models").status_code == 422
    assert path.read_bytes() == before
