# 验证桌面数据目录、前端产物目录解析、白名单根目录与应用的静态目录选择。
# @author tianjun
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from asomforge import main
from asomforge.desktop import paths


def write_index(directory: Path, marker: str) -> Path:
    """在目录下写入带标记的 index.html 并返回该目录。"""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "index.html").write_text(f"<html>{marker}</html>", encoding="utf-8")
    return directory


def write_project_file(data_root: Path, name: str, content: str) -> Path:
    """在数据根的工作区登记目录写入一个项目文件并返回其路径。"""
    project_dir = data_root / "workspaces" / "projects"
    project_dir.mkdir(parents=True, exist_ok=True)
    path = project_dir / name
    path.write_text(content, encoding="utf-8")
    return path


def set_home(monkeypatch, home: Path) -> None:
    """把用户主目录环境变量指向指定目录，供 expanduser 展开波浪号。"""
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))


def test_default_data_directory_uses_documents_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "documents_directory", lambda: tmp_path)
    assert paths.default_data_directory() == tmp_path / "AsomForge" / "data"


def test_resolve_data_directory_creates_default_directory(tmp_path, monkeypatch):
    default = tmp_path / "Documents" / "AsomForge" / "data"
    monkeypatch.setenv("ASOMFORGE_DATA_DIR", "")
    monkeypatch.setattr(paths, "default_data_directory", lambda: default)
    resolved = paths.resolve_data_directory(None)
    assert resolved == default
    assert resolved.is_dir()


def test_resolve_data_directory_prefers_cli_over_environment(tmp_path, monkeypatch):
    env_dir = tmp_path / "env-data"
    cli_dir = tmp_path / "cli-data"
    monkeypatch.setenv("ASOMFORGE_DATA_DIR", str(env_dir))
    resolved = paths.resolve_data_directory(cli_dir)
    assert resolved == cli_dir
    assert cli_dir.is_dir()
    assert not env_dir.exists()


def test_resolve_data_directory_prefers_environment_over_default(tmp_path, monkeypatch):
    env_dir = tmp_path / "env-data"
    default = tmp_path / "default-data"
    monkeypatch.setenv("ASOMFORGE_DATA_DIR", str(env_dir))
    monkeypatch.setattr(paths, "default_data_directory", lambda: default)
    resolved = paths.resolve_data_directory(None)
    assert resolved == env_dir
    assert env_dir.is_dir()
    assert not default.exists()


def test_resolve_data_directory_expands_user_and_returns_absolute(tmp_path, monkeypatch):
    set_home(monkeypatch, tmp_path)
    monkeypatch.delenv("ASOMFORGE_DATA_DIR", raising=False)
    expanded = paths.resolve_data_directory(Path("~/asom-data"))
    assert expanded == tmp_path / "asom-data"
    assert expanded.is_absolute()
    assert expanded.is_dir()

    monkeypatch.chdir(tmp_path)
    relative = paths.resolve_data_directory(Path("relative/data"))
    assert relative == tmp_path / "relative" / "data"
    assert relative.is_absolute()
    assert relative.is_dir()


def test_resolve_ui_directory_returns_explicit_path(tmp_path, monkeypatch):
    explicit = tmp_path / "explicit-ui"
    monkeypatch.setenv("ASOMFORGE_UI_DIR", str(tmp_path / "env-ui"))
    assert paths.resolve_ui_directory(explicit) == explicit


def test_resolve_ui_directory_uses_environment_variable(tmp_path, monkeypatch):
    env_ui = tmp_path / "env-ui"
    monkeypatch.setenv("ASOMFORGE_UI_DIR", str(env_ui))
    assert paths.resolve_ui_directory(None) == env_ui


def test_resolve_ui_directory_frozen_uses_bundle_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("ASOMFORGE_UI_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.resolve_ui_directory(None) == tmp_path / "ui" / "dist"


def test_resolve_ui_directory_frozen_without_bundle_falls_back_to_repository(monkeypatch):
    monkeypatch.delenv("ASOMFORGE_UI_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    expected = Path(paths.__file__).resolve().parents[4] / "ui" / "dist"
    assert paths.resolve_ui_directory(None) == expected


def test_resolve_ui_directory_development_uses_repository_build(monkeypatch):
    monkeypatch.delenv("ASOMFORGE_UI_DIR", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    repository_root = Path(paths.__file__).resolve().parents[4]
    expected = repository_root / "ui" / "dist"
    assert (repository_root / "ui" / "package.json").is_file()
    assert paths.resolve_ui_directory(None) == expected


def test_allowed_roots_lists_data_root_and_registered_projects(tmp_path, monkeypatch):
    set_home(monkeypatch, tmp_path)
    data_root = tmp_path / "data"
    project = tmp_path / "projects" / "alpha"
    write_project_file(
        data_root,
        "a.json",
        json.dumps({"id": "a", "name": "Alpha", "kind": "project", "root_path": str(project)}),
    )
    write_project_file(
        data_root,
        "b.json",
        json.dumps({"id": "b", "name": "Duplicate", "root_path": str(project)}),
    )
    write_project_file(
        data_root,
        "c.json",
        json.dumps({"id": "c", "name": "Tilde", "root_path": "~/tilde-project"}),
    )
    assert paths.allowed_roots(data_root) == [
        data_root.resolve(),
        project.resolve(),
        (tmp_path / "tilde-project").resolve(),
    ]


def test_allowed_roots_skips_broken_or_incomplete_files(tmp_path):
    data_root = tmp_path / "data"
    project = tmp_path / "project"
    write_project_file(data_root, "broken.json", "{not json")
    write_project_file(data_root, "missing.json", json.dumps({"name": "No Root"}))
    write_project_file(data_root, "blank.json", json.dumps({"root_path": "   "}))
    write_project_file(data_root, "number.json", json.dumps({"root_path": 42}))
    write_project_file(data_root, "list.json", json.dumps(["not", "object"]))
    write_project_file(data_root, "valid.json", json.dumps({"root_path": str(project)}))
    assert paths.allowed_roots(data_root) == [data_root.resolve(), project.resolve()]


def test_allowed_roots_without_project_directory_only_contains_data_root(tmp_path):
    data_root = tmp_path / "data"
    assert paths.allowed_roots(data_root) == [data_root.resolve()]


def test_create_app_serves_explicit_ui_directory(tmp_path):
    ui_dir = write_index(tmp_path / "ui", "explicit-ui")
    app = main.create_app(tmp_path / "data", tmp_path / "workspace", ui_dir=ui_dir)
    client = TestClient(app, base_url="http://127.0.0.1")
    response = client.get("/")
    assert response.status_code == 200
    assert "explicit-ui" in response.text


def test_create_app_uses_ui_directory_environment_variable(tmp_path, monkeypatch):
    env_ui = write_index(tmp_path / "env-ui", "env-ui")
    monkeypatch.setenv("ASOMFORGE_UI_DIR", str(env_ui))
    app = main.create_app(tmp_path / "data", tmp_path / "workspace")
    client = TestClient(app, base_url="http://127.0.0.1")
    response = client.get("/")
    assert response.status_code == 200
    assert "env-ui" in response.text


def test_create_app_prefers_ui_dir_argument_over_environment(tmp_path, monkeypatch):
    explicit_ui = write_index(tmp_path / "explicit-ui", "explicit-ui")
    env_ui = write_index(tmp_path / "env-ui", "env-ui")
    monkeypatch.setenv("ASOMFORGE_UI_DIR", str(env_ui))
    app = main.create_app(tmp_path / "data", tmp_path / "workspace", ui_dir=explicit_ui)
    client = TestClient(app, base_url="http://127.0.0.1")
    response = client.get("/")
    assert response.status_code == 200
    assert "explicit-ui" in response.text
    assert "env-ui" not in response.text


def test_create_app_falls_back_to_project_ui_build(tmp_path, monkeypatch):
    monkeypatch.delenv("ASOMFORGE_UI_DIR", raising=False)
    fake_main = tmp_path / "server" / "src" / "asomforge" / "main.py"
    # 用临时仓库根验证默认前端产物目录，避免依赖本机 ui/dist 构建产物。
    monkeypatch.setattr(main, "__file__", str(fake_main))
    write_index(tmp_path / "ui" / "dist", "project-ui")
    app = main.create_app(tmp_path / "data", tmp_path / "workspace")
    client = TestClient(app, base_url="http://127.0.0.1")
    response = client.get("/")
    assert response.status_code == 200
    assert "project-ui" in response.text


def test_create_app_without_ui_directory_skips_static_mount(tmp_path):
    app = main.create_app(tmp_path / "data", tmp_path / "workspace", ui_dir=tmp_path / "missing")
    assert all(route.path != "" for route in app.routes)
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.get("/").status_code == 404
