# 解析桌面应用的数据目录、前端产物目录与桌面桥可访问的根目录白名单。
# @author tianjun
import os
import sys
from pathlib import Path

from asomforge.workspace.repository import WorkspaceRepository
from asomforge.workspace.service import documents_directory

DEFAULT_PORT = 17801


def resource_root() -> Path:
    """返回冻结包资源目录或仓库根目录，用于定位随应用分发的文件。"""
    bundle_root = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle_root:
        return Path(bundle_root)
    return Path(__file__).resolve().parents[4]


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
    return resource_root() / "ui" / "dist"


def allowed_roots(data_root: Path) -> list[Path]:
    """返回由数据根与已登记项目目录组成的白名单，按原顺序去重。"""
    root = data_root.expanduser().resolve()
    roots = [root]
    for root_path in WorkspaceRepository(root).list_root_paths():
        if not root_path.strip():
            continue
        resolved = Path(root_path.strip()).expanduser().resolve()
        if resolved not in roots:
            roots.append(resolved)
    return roots
