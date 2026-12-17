# 验证 Skill、Prompt 持久化、版本冲突和已删除分类的边界。
# @author tianjun
from fastapi.testclient import TestClient

from asomforge.main import create_app


def test_skill_name_and_description_are_derived_from_frontmatter(tmp_path):
    client = TestClient(create_app(tmp_path, tmp_path / "workspace"), base_url="http://127.0.0.1")
    response = client.post(
        "/api/configurations/skills",
        json={
            "config": {
                "content": (
                    "---\nname: local-review\ndescription: Review local changes\n---\n\n# Review"
                )
            }
        },
    )

    assert response.status_code == 201, response.text
    assert response.json()["name"] == "local-review"
    assert response.json()["description"] == "Review local changes"


def test_prompt_survives_restart(tmp_path):
    client = TestClient(create_app(tmp_path, tmp_path / "workspace"), base_url="http://127.0.0.1")
    saved = client.post(
        "/api/configurations/prompts",
        json={
            "name": "需求分析",
            "config": {"content": "分析 {{goal}}", "variables": ["goal"]},
        },
    )
    assert saved.status_code == 201, saved.text
    resource = saved.json()
    reopened = TestClient(create_app(tmp_path, tmp_path / "workspace"), base_url="http://127.0.0.1")
    assert reopened.get("/api/configurations/prompts").json()[0]["name"] == "需求分析"
    changed = reopened.put(
        f"/api/configurations/prompts/{resource['id']}",
        json={
            "name": "新名称",
            "revision": resource["revision"],
            "config": {"content": "测试", "variables": []},
        },
    )
    assert changed.status_code == 200
    assert changed.json()["id"] == resource["id"]
    assert changed.json()["revision"] == 2
    conflict = client.put(
        f"/api/configurations/prompts/{resource['id']}",
        json={
            "name": "过期修改",
            "revision": 1,
            "config": {"content": "错误", "variables": []},
        },
    )
    assert conflict.status_code == 409


def test_prompt_variables_are_derived_from_body_even_when_legacy_declarations_disagree(tmp_path):
    client = TestClient(create_app(tmp_path, tmp_path / "workspace"), base_url="http://127.0.0.1")
    response = client.post(
        "/api/configurations/prompts",
        json={
            "name": "任务提示",
            "config": {"content": "整理 {{goal}} 和 {{context}}。", "variables": ["old"]},
        },
    )

    assert response.status_code == 201, response.text
    assert response.json()["config"]["variables"] == ["goal", "context"]


def test_removed_mcp_and_model_kinds_are_not_writable(tmp_path):
    client = TestClient(create_app(tmp_path, tmp_path / "workspace"), base_url="http://127.0.0.1")

    assert client.get("/api/configurations/mcp").status_code == 404
    assert client.get("/api/configurations/models").status_code == 404
    assert (
        client.post(
            "/api/configurations/tools",
            json={"name": "工具", "config": {}},
        ).status_code
        == 404
    )


def test_invalid_prompt_does_not_create_files(tmp_path):
    client = TestClient(create_app(tmp_path, tmp_path / "workspace"), base_url="http://127.0.0.1")
    response = client.post(
        "/api/configurations/prompts",
        json={"name": "错误输入", "config": {"content": ""}},
    )
    assert response.status_code == 422
    assert not list((tmp_path / "config" / "prompts").glob("*.json"))
