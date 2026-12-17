# 维护默认工作区和项目工作区登记，默认目录独立于应用数据根。
# @author tianjun
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from asomforge.configuration.errors import ConfigurationError
from asomforge.workspace.contracts import (
    DEFAULT_WORKSPACE_ID,
    Workspace,
    WorkspaceDraft,
)
from asomforge.workspace.repository import WorkspaceRepository

logger = logging.getLogger(__name__)


def documents_directory() -> Path:
    """返回当前用户的文档目录，失败时退回用户主目录下的 Documents。"""
    if os.name == "nt":
        try:
            import ctypes

            buffer = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0:
                if buffer.value:
                    return Path(buffer.value)
        except (AttributeError, OSError):
            pass
    else:
        configured = os.getenv("XDG_DOCUMENTS_DIR")
        if configured:
            return Path(configured).expanduser()
    return Path.home() / "Documents"


def default_workspace_directory() -> Path:
    """返回未配置覆盖时的默认工作区目录。"""
    return documents_directory() / "AsomForge" / "default-workspace"


class WorkspaceService:
    """管理本地工作区登记，并保证默认工作区始终可用。"""

    def __init__(
        self,
        repository: WorkspaceRepository,
        data_root: Path,
        default_root: Path | None = None,
    ):
        """注入仓储、数据根和默认目录，并确保默认工作区存在。"""
        self.repository = repository
        self.data_root = data_root
        self.default_root = (default_root or default_workspace_directory()).expanduser().resolve()
        self._ensure_default()

    def _legacy_default_root(self) -> Path:
        """返回旧版本放在应用数据根下的默认工作区目录。"""
        return (self.data_root / "workspaces" / "default").resolve()

    def _ensure_default(self) -> Workspace:
        """创建默认工作区，或把空旧目录迁移到新的默认目录。"""
        try:
            workspace = self.repository.get(DEFAULT_WORKSPACE_ID)
        except ConfigurationError as error:
            if error.status != 404:
                raise
            return self._create_default()
        current = Path(workspace.root_path).expanduser().resolve()
        if os.path.normcase(str(current)) != os.path.normcase(str(self.default_root)):
            if self._is_removable(current):
                workspace = self._migrate_default(workspace, current)
            else:
                logger.warning("默认工作区目录非空，已保留原路径：%s", current)
        Path(workspace.root_path).mkdir(parents=True, exist_ok=True)
        return workspace

    def _create_default(self) -> Workspace:
        """在配置的默认目录创建并登记默认工作区。"""
        self.default_root.mkdir(parents=True, exist_ok=True)
        now = datetime.now(UTC)
        workspace = Workspace(
            id=DEFAULT_WORKSPACE_ID,
            name="默认工作区",
            kind="scratch",
            root_path=str(self.default_root),
            created_at=now,
            updated_at=now,
        )
        self.repository.save(workspace)
        return workspace

    def _is_removable(self, path: Path) -> bool:
        """判断旧默认目录是否不存在或为空，可安全切换登记路径。"""
        if not path.exists():
            return True
        if not path.is_dir():
            return False
        return not any(path.iterdir())

    def _migrate_default(self, workspace: Workspace, old_root: Path) -> Workspace:
        """把空旧默认目录的登记迁移到新目录，并清理旧托管目录。"""
        self.default_root.mkdir(parents=True, exist_ok=True)
        migrated = workspace.model_copy(
            update={
                "root_path": str(self.default_root),
                "revision": workspace.revision + 1,
                "updated_at": datetime.now(UTC),
            }
        )
        self.repository.save(migrated)
        if (
            os.path.normcase(str(old_root)) == os.path.normcase(str(self._legacy_default_root()))
            and old_root.is_dir()
        ):
            try:
                old_root.rmdir()
            except OSError:
                pass
        return migrated

    def list(self) -> list[Workspace]:
        """返回全部工作区，默认工作区排在最前。"""
        return self.repository.list()

    def get(self, workspace_id: str) -> Workspace:
        """按 ID 读取工作区。"""
        return self.repository.get(workspace_id)

    def create(self, draft: WorkspaceDraft) -> Workspace:
        """校验目录后登记一个新的项目工作区。"""
        root_path = self._normalize_path(draft.root_path)
        if self.repository.find_by_root_path(root_path) is not None:
            raise ConfigurationError("该目录已经登记为工作区", 409)
        now = datetime.now(UTC)
        workspace = Workspace(
            id=str(uuid4()),
            name=draft.name.strip(),
            kind="project",
            root_path=str(root_path),
            created_at=now,
            updated_at=now,
        )
        return self.repository.save(workspace)

    def update(self, workspace_id: str, draft: WorkspaceDraft) -> Workspace:
        """校验 revision 后更新工作区名称和目录。"""
        current = self.get(workspace_id)
        if current.id == DEFAULT_WORKSPACE_ID:
            raise ConfigurationError("默认工作区不能修改", 409)
        if draft.revision != current.revision:
            raise ConfigurationError("工作区已被修改，请刷新后再保存", 409)
        root_path = self._normalize_path(draft.root_path)
        other = self.repository.find_by_root_path(root_path)
        if other is not None and other.id != current.id:
            raise ConfigurationError("该目录已经登记为其他工作区", 409)
        workspace = current.model_copy(
            update={
                "name": draft.name.strip(),
                "root_path": str(root_path),
                "revision": current.revision + 1,
                "updated_at": datetime.now(UTC),
            }
        )
        return self.repository.save(workspace)

    def delete(self, workspace_id: str) -> None:
        """删除工作区登记，保留项目目录和运行记录。"""
        if workspace_id == DEFAULT_WORKSPACE_ID:
            raise ConfigurationError("默认工作区不能删除", 409)
        self.repository.delete(workspace_id)

    def _normalize_path(self, raw_path: str) -> Path:
        """展开用户目录并确认目录存在且为绝对路径。"""
        if not raw_path.strip():
            raise ConfigurationError("请填写工作区目录", 422)
        raw = Path(raw_path.strip()).expanduser()
        if not raw.is_absolute():
            raise ConfigurationError("工作区目录必须是绝对路径", 422)
        try:
            path = raw.resolve()
        except OSError as error:
            raise ConfigurationError("工作区目录不可用", 422) from error
        if not path.is_dir():
            raise ConfigurationError(f"工作区目录不存在：{path}", 422)
        return path
