# 验证两个固定执行平台的本地设置、版本冲突和不可新增删除约束。
import json

from fastapi.testclient import TestClient

from asomforge.domain.configurations import Draft
from asomforge.domain.platforms import PlatformDetection, PlatformTestResult
from asomforge.main import create_app


def test_platform_settings_always_exposes_two_fixed_entries_and_preserves_legacy_resources(
    tmp_path,
):
    app = create_app(tmp_path)
    legacy = app.state.service.save(
        "platforms", Draft(name="旧 Codex 设置", config={"platform": "codex", "cwd": "C:/work"})
    )
    client = TestClient(app, base_url="http://127.0.0.1")

    response = client.get("/api/platforms")

    assert response.status_code == 200
    assert [item["platform"] for item in response.json()["platforms"]] == [
        "codex",
        "deepseek_harness",
    ]
    assert client.get("/api/configurations/platforms").json()[0]["id"] == legacy.id


def test_platform_settings_save_and_revision_conflict(tmp_path):
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")
    response = client.get("/api/platforms")
    codex = next(item for item in response.json()["platforms"] if item["platform"] == "codex")

    saved = client.put(
        "/api/platforms/codex",
        json={
            "platform": "codex",
            "revision": codex["revision"],
            "executable_path": "C:/portable/codex.exe",
            "config_dir": "C:/profile/codex",
            "cwd": "C:/work",
        },
    )

    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == codex["revision"] + 1
    reread = next(
        item
        for item in client.get("/api/platforms").json()["platforms"]
        if item["platform"] == "codex"
    )
    assert reread["executable_path"] == "C:/portable/codex.exe"
    assert reread["config_dir"] == "C:/profile/codex"
    assert reread["cwd"] == "C:/work"

    conflict = client.put(
        "/api/platforms/codex",
        json={"platform": "codex", "revision": codex["revision"]},
    )
    assert conflict.status_code == 409


def test_fixed_platform_settings_cannot_be_created_deleted_or_extended(tmp_path):
    client = TestClient(create_app(tmp_path), base_url="http://127.0.0.1")

    assert (
        client.put("/api/platforms/claude", json={"platform": "codex", "revision": 0}).status_code
        == 404
    )
    assert client.post("/api/platforms", json={}).status_code == 405
    assert client.delete("/api/platforms/codex").status_code == 405
    invalid = client.put(
        "/api/platforms/codex",
        json={"platform": "deepseek_harness", "revision": 0, "data_dir": "C:/wrong"},
    )
    assert invalid.status_code == 422


def test_old_platform_resources_remain_readable_but_are_not_an_editable_platform_catalog(tmp_path):
    app = create_app(tmp_path)
    legacy = app.state.service.save(
        "platforms",
        Draft(name="旧平台配置", config={"platform": "codex", "cwd": "C:/old-work"}),
    )
    client = TestClient(app, base_url="http://127.0.0.1")

    assert client.get("/api/configurations/platforms").json()[0]["id"] == legacy.id
    assert (
        client.post(
            "/api/configurations/platforms",
            json={"name": "新条目", "config": {"platform": "claude"}},
        ).status_code
        == 405
    )
    assert client.delete(f"/api/configurations/platforms/{legacy.id}").status_code == 405
    assert client.post(f"/api/configurations/platforms/{legacy.id}/check").status_code == 422
    assert client.post("/api/imports/platforms/preview", json={"text": "{}"}).status_code == 405


def test_platform_detection_and_test_results_are_saved_for_the_current_revision(
    tmp_path, monkeypatch
):
    app = create_app(tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1")

    async def detect(settings):
        return PlatformDetection(
            platform="codex",
            available=True,
            executable_path="C:/Codex/codex.exe",
            version="1.2.3",
            authenticated=True,
            model="fixture-model",
            message="detected",
        )

    async def run(settings, timeout):
        return PlatformTestResult(
            status="passed",
            code="generation",
            message="completed",
            revision=settings.revision,
            cwd="C:/temporary",
        )

    monkeypatch.setattr("asomforge.runtimes.codex.detect_codex", detect)
    monkeypatch.setattr("asomforge.runtimes.codex.test_codex", run)
    draft = {
        "platform": "codex",
        "revision": 0,
        "executable_path": "C:/Codex/codex.exe",
    }
    assert client.put("/api/platforms/codex", json=draft).status_code == 200
    assert client.post("/api/platforms/codex/detect").json()["model"] == "fixture-model"

    response = client.post("/api/platforms/codex/test")
    events = [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]
    assert events[-1]["status"] == "passed"
    saved = next(
        item
        for item in client.get("/api/platforms").json()["platforms"]
        if item["platform"] == "codex"
    )
    assert saved["last_test"]["revision"] == saved["revision"] == 1


def test_detection_can_validate_an_unsaved_manual_path_without_persisting_it(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1")

    async def detect(settings):
        assert settings.executable_path == "C:/manual/codex.exe"
        return PlatformDetection(
            platform="codex",
            available=False,
            executable_path=settings.executable_path,
            message="not executable",
        )

    monkeypatch.setattr("asomforge.runtimes.codex.detect_codex", detect)
    revision = client.get("/api/platforms").json()["platforms"][0]["revision"]
    response = client.post(
        "/api/platforms/codex/detect",
        json={
            "platform": "codex",
            "revision": revision,
            "executable_path": "C:/manual/codex.exe",
        },
    )

    assert response.status_code == 200
    assert response.json()["available"] is False
    assert client.get("/api/platforms").json()["platforms"][0]["executable_path"] == ""
