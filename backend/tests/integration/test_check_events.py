# 验证类型化 SSE、安全内部错误、不登记和生成事件契约。
# @author tianjun
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from asomforge.configuration.resources.contracts import Draft
from asomforge.main import create_app


def frames(response):
    return [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]


@pytest.mark.parametrize(
    "failure", ["raise", "bad_status", "bad_details", "save", "forged_instance", "credential_read"]
)
def test_invalid_and_unexpected_results_emit_safe_terminal_without_persistence(
    tmp_path, monkeypatch, caplog, failure
):
    app = create_app(tmp_path)
    resource = app.state.service.save("mcp", Draft(name="fixture", config={"command": "fixture"}))
    original_files = {p: p.read_bytes() for p in tmp_path.rglob("*.json")}
    secret = "credential-marker-must-never-leak"

    async def broken(*args):
        if failure == "raise":
            raise TypeError(secret)
        if failure == "forged_instance":
            from asomforge.configuration.checks.contracts import CheckOutcome

            return CheckOutcome.model_construct(status="broken", code="connected", message=secret)
        return {
            "status": "bad" if failure == "bad_status" else "passed",
            "code": "connected",
            "message": "ok",
            "details": {"toolz": 1} if failure == "bad_details" else {},
        }

    monkeypatch.setattr("asomforge.runtimes.mcp.check_mcp", broken)
    if failure == "save":

        def bad_save(*args):
            raise OSError(secret)

        monkeypatch.setattr(app.state.service, "record_check", bad_save)
    if failure == "credential_read":

        def bad_read():
            raise PermissionError(secret)

        monkeypatch.setattr(app.state.service.repository, "read_secrets", bad_read)
    client = TestClient(app, base_url="http://127.0.0.1")
    response = client.post(f"/api/configurations/mcp/{resource.id}/check")
    events = frames(response)
    assert response.headers["content-type"].startswith("text/event-stream")
    assert [e["status"] for e in events] == ["running", "failed"]
    assert events[-1]["code"] == "internal_error"
    assert events[-1]["resource_id"] == resource.id
    assert events[-1]["revision"] == resource.revision
    assert secret not in response.text
    assert secret not in caplog.text
    assert "内部" in events[-1]["message"]
    assert app.state.service.repository.get("mcp", resource.id).last_check is None
    assert {p: p.read_bytes() for p in original_files} == original_files


@pytest.mark.parametrize("saved", [False, True])
def test_model_internal_failure_never_persists(tmp_path, monkeypatch, saved):
    app = create_app(tmp_path)

    async def broken(*args):
        raise TypeError("model-provider-secret")

    monkeypatch.setattr("asomforge.runtimes.model_http.generation.generate_text", broken)
    client = TestClient(app, base_url="http://127.0.0.1")
    config = {"base_url": "http://localhost/v1", "models": [{"id": "alpha"}]}
    if saved:
        resource = client.post(
            "/api/configurations/models", json={"name": "fixture", "config": config}
        ).json()
        response = client.post(
            f"/api/configurations/models/{resource['id']}/test",
            json={"revision": 1, "model_id": "alpha"},
        )
    else:
        response = client.post(
            "/api/model-connections/test", json={"config": config, "model_id": "alpha"}
        )
    events = frames(response)
    assert events[-1]["code"] == "internal_error"
    assert events[-1]["revision"] == (1 if saved else 0)
    assert "model-provider-secret" not in response.text
    resources = client.get("/api/configurations/models").json()
    if saved:
        assert resources[0]["last_check"] is None
        assert resources[0]["model_checks"] == {}
    else:
        assert resources == []


def test_platform_internal_failure_preserves_shape(tmp_path, monkeypatch):
    app = create_app(tmp_path)

    async def broken(*args):
        raise RuntimeError("provider-output-secret")

    monkeypatch.setattr("asomforge.runtimes.codex.smoke.test_codex", broken)
    client = TestClient(app, base_url="http://127.0.0.1")
    saved = client.put("/api/platforms/codex", json={"platform": "codex", "revision": 0}).json()
    events = frames(client.post("/api/platforms/codex/test"))
    assert events[-1]["code"] == "internal_error"
    assert events[-1]["revision"] == saved["revision"]
    assert events[-1]["persisted"] is False
    assert events[-1]["duration_ms"] == 0
    assert "resource_id" not in events[-1]
    assert "provider-output-secret" not in json.dumps(events)
    assert client.get("/api/platforms").json()["platforms"][0]["last_test"] is None


@pytest.mark.asyncio
async def test_sse_cancellation_is_not_internal_error():
    from starlette.requests import Request

    from asomforge.api.checks import check_stream
    from asomforge.configuration.checks.contracts import CheckResult

    cancelled = asyncio.Event()

    async def pending():
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    async def receive():
        return {"type": "http.disconnect"}

    def error_result():
        pytest.fail("取消不能构造internal_error")

    stream = check_stream(Request({"type": "http"}, receive), pending, CheckResult, error_result)
    iterator = stream.body_iterator
    assert '"running"' in await anext(iterator)
    await asyncio.sleep(0)
    await iterator.aclose()
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_closing_stream_consumes_already_failed_task():
    from starlette.requests import Request

    from asomforge.api.checks import check_stream
    from asomforge.configuration.checks.contracts import CheckResult

    loop = asyncio.get_running_loop()
    reported = []
    previous = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: reported.append(context))

    async def broken():
        raise RuntimeError("must-not-leak-on-disconnect")

    def error_result():
        pytest.fail("客户端关闭后不发送终态")

    try:
        stream = check_stream(Request({"type": "http"}), broken, CheckResult, error_result)
        iterator = stream.body_iterator
        await anext(iterator)
        await asyncio.sleep(0)
        await iterator.aclose()
        await asyncio.sleep(0)
        assert reported == []
    finally:
        loop.set_exception_handler(previous)


@pytest.mark.asyncio
async def test_cancel_cleanup_failure_is_consumed_and_safely_logged(caplog):
    from starlette.requests import Request

    from asomforge.api.checks import check_stream
    from asomforge.configuration.checks.contracts import CheckResult

    started = asyncio.Event()

    async def pending():
        try:
            started.set()
            await asyncio.Event().wait()
        finally:
            raise RuntimeError("cleanup-credential-marker")

    def error_result():
        pytest.fail("取消时不能构造终态")

    stream = check_stream(Request({"type": "http"}), pending, CheckResult, error_result)
    iterator = stream.body_iterator
    await anext(iterator)
    await started.wait()
    await iterator.aclose()
    assert "RuntimeError" in caplog.text
    assert "cleanup-credential-marker" not in caplog.text


def test_openapi_exposes_event_models(tmp_path):
    schema = create_app(tmp_path).openapi()
    for path in (
        "/api/configurations/{kind}/{resource_id}/check",
        "/api/model-connections/test",
        "/api/platforms/{platform}/test",
    ):
        content = schema["paths"][path]["post"]["responses"]["200"]["content"]
        assert "application/json" not in content
        refs = content["text/event-stream"]["schema"]["anyOf"]
        assert {"$ref": "#/components/schemas/CheckRunningEvent"} in refs
        terminal = "PlatformTestResult" if path.startswith("/api/platforms/") else "CheckResult"
        assert {"$ref": f"#/components/schemas/{terminal}"} in refs
        assert terminal in schema["components"]["schemas"]
