# 验证保存失败、导入元数据、来源副本和本机访问边界。
# @author tianjun
import json

import pytest
from fastapi.testclient import TestClient

from asomforge.configuration.resources.contracts import Draft
from asomforge.main import create_app


def test_failed_resource_write_keeps_old_resource(tmp_path, monkeypatch):
    service = create_app(tmp_path, tmp_path / "workspace").state.service
    old = service.save("prompts", Draft(name="original", config={"content": "old"}))

    def failed_write(*args):
        raise OSError("controlled disk failure")

    monkeypatch.setattr(service.repository, "put", failed_write)
    with pytest.raises(OSError):
        service.save(
            "prompts",
            Draft(name="changed", revision=1, config={"content": "new"}),
            old.id,
        )
    assert service.repository.get("prompts", old.id).name == "original"
    assert service.repository.get("prompts", old.id).config["content"] == "old"


def test_batch_import_reports_invalid_item_and_saves_valid_item(tmp_path):
    client = TestClient(create_app(tmp_path, tmp_path / "workspace"), base_url="http://127.0.0.1")
    response = client.post(
        "/api/imports/prompts/commit",
        json={
            "text": json.dumps(
                {
                    "resources": [
                        {"name": "valid", "config": {"content": "hello"}},
                        {"name": "invalid", "config": {"content": ""}},
                    ]
                }
            )
        },
    )
    assert [row["status"] for row in response.json()["results"]] == ["saved", "failed"]
    assert len(client.get("/api/configurations/prompts").json()) == 1


def test_external_origins_cannot_write_local_configurations(tmp_path):
    client = TestClient(create_app(tmp_path, tmp_path / "workspace"), base_url="http://127.0.0.1")
    response = client.post(
        "/api/configurations/prompts",
        headers={"Origin": "https://example.com"},
        json={"name": "external", "config": {"content": "no"}},
    )
    assert response.status_code == 403
    assert client.get("/api/configurations/prompts").json() == []


def test_source_backup_failure_reports_the_configuration_that_was_saved(tmp_path, monkeypatch):
    app = create_app(tmp_path, tmp_path / "workspace")
    client = TestClient(app, base_url="http://127.0.0.1")

    def fail_backup(*args):
        raise OSError("controlled backup failure")

    monkeypatch.setattr(app.state.service.repository, "preserve_source", fail_backup)
    response = client.post(
        "/api/imports/prompts/commit",
        json={"text": json.dumps({"name": "example", "config": {"content": "hello"}})},
    )
    row = response.json()["results"][0]
    assert row["status"] == "saved"
    assert row["warning"]
    assert len(client.get("/api/configurations/prompts").json()) == 1


@pytest.mark.parametrize("extra", [{"schema_version": 2}, {"kind": "models"}])
def test_native_import_rejects_incompatible_resource_metadata(tmp_path, extra):
    client = TestClient(create_app(tmp_path, tmp_path / "workspace"), base_url="http://127.0.0.1")
    response = client.post(
        "/api/imports/prompts/preview",
        json={
            "text": json.dumps(
                {
                    "name": "wrong format",
                    "config": {"content": "hello"},
                    **extra,
                }
            )
        },
    )
    assert response.status_code == 422
