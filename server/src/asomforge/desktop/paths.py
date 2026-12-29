# 解析桌面应用的数据目录、前端产物目录与桌面桥可访问的根目录白名单。
# @author tianjun
import json
import os
import sys
from pathlib import Path

from asomforge.workspace.service import documents_directory

DEFAULT_PORT = 17801


def default_data_directory() -> Path:
    """返回用户文档目录下的默认桌面数据目录。"""
    return documents_directory() / "AsomForge" / "data"


def resolve_data_directory(cli_value: Path | None = None) -> Path:
    """按命令行、环境变量、默认目录依次确定数据目录并创建它。"""
    configured = os.getenv("ASOMFORGE_DATA_DIR", "")
    if cli_value is not None:
        candidate = cli_value
    elif configured:
        candidate = Path(configured)
    else:
        candidate = default_data_directory()
    directory = candidate.expanduser().absolute()
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def resolve_ui_directory(explicit: Path | None = None) -> Path:
    """按显式参数、环境变量、冻结包或仓库位置确定前端产物目录。"""
    if explicit is not None:
        return explicit
    configured = os.getenv("ASOMFORGE_UI_DIR", "")
    if configured:
        return Path(configured).expanduser()
    bundle_root = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle_root:
        return Path(bundle_root) / "ui" / "dist"
    return Path(__file__).resolve().parents[4] / "ui" / "dist"


def allowed_roots(data_root: Path) -> list[Path]:
    """返回由数据根与已登记项目目录组成的白名单，按原顺序去重。"""
    root = data_root.expanduser().resolve()
    roots = [root]
    project_dir = root / "workspaces" / "projects"
    for path in sorted(project_dir.glob("*.json")):
        root_path = _read_project_root(path)
        if root_path is None:
            continue
        resolved = Path(root_path).expanduser().resolve()
        if resolved not in roots:
            roots.append(resolved)
    return roots


def _read_project_root(path: Path) -> str | None:
    """读取工作区登记文件里的非空 root_path，无法读取时返回 None。"""
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    root_path = data.get("root_path")
    if not isinstance(root_path, str) or not root_path.strip():
        return None
    return root_path.strip()
