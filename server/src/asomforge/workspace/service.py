# 维护默认工作区和项目工作区，并为 Run 解析执行目录。
# @author tianjun
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from asomforge.configuration.errors import ConfigurationError
from asomforge.workspace.contracts import (
    DEFAULT_WORKSPACE_ID,
    Workspace,
    WorkspaceDraft,
    WorkspaceMode,
)
from asomforge.workspace.repository import WorkspaceRepository


class WorkspaceService:
    """管理本地工作区登记，并保证默认工作区始终可用。"""

    def __init__(self, repository: WorkspaceRepository, data_root: Path):
        """注入仓储和数据根目录，并确保默认工作区存在。"""
        self.repository = repository
        self.data_root = data_root
        self._ensure_default()

    def _default_root(self) -> Path:
        """返回默认工作区的托管目录。"""
        return (self.data_root / "workspaces" / "default").resolve()

    def _ensure_default(self) -> Workspace:
        """创建默认工作区登记和托管目录。"""
        try:
            workspace = self.repository.get(DEFAULT_WORKSPACE_ID)
        except ConfigurationError as error:
            if error.status != 404:
                raise
            root = self._default_root()
            root.mkdir(parents=True, exist_ok=True)
            now = datetime.now(UTC)
            workspace = Workspace(
                id=DEFAULT_WORKSPACE_ID,
                name="默认工作区",
                kind="scratch",
                root_path=str(root),
                mode="shared",
                created_at=now,
                updated_at=now,
            )
            self.repository.save(workspace)
            return workspace
        Path(workspace.root_path).mkdir(parents=True, exist_ok=True)
        return workspace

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
            mode=draft.mode,
            created_at=now,
            updated_at=now,
        )
        return self.repository.save(workspace)

    def update(self, workspace_id: str, draft: WorkspaceDraft) -> Workspace:
        """校验 revision 后更新工作区名称、目录和隔离方式。"""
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
                "mode": draft.mode,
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

    def ensure_legacy(self, root_path: str, mode: WorkspaceMode) -> Workspace | None:
        """把旧 Workflow 上绑定的目录登记成项目工作区。"""
        if not root_path.strip():
            return None
        try:
            path = Path(root_path).expanduser().resolve()
        except OSError:
            return None
        if not path.is_dir():
            return None
        existing = self.repository.find_by_root_path(str(path))
        if existing is not None:
            return existing
        now = datetime.now(UTC)
        workspace = Workspace(
            id=str(uuid4()),
            name=path.name or "项目工作区",
            kind="project",
            root_path=str(path),
            mode=mode,
            created_at=now,
            updated_at=now,
        )
        return self.repository.save(workspace)

    def resolve_for_run(
        self,
        workspace_id: str | None,
        legacy_path: str = "",
        legacy_mode: WorkspaceMode = "worktree",
    ) -> Workspace:
        """为一次 Run 选择工作区，显式选择优先于旧流程绑定。"""
        if workspace_id:
            return self.get(workspace_id)
        migrated = self.ensure_legacy(legacy_path, legacy_mode)
        if migrated is not None:
            return migrated
        return self.get(DEFAULT_WORKSPACE_ID)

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
