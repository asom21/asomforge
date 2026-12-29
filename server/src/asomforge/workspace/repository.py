# 以本地 JSON 文件保存并读取工作区登记信息。
# @author tianjun
from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import UUID

from asomforge.configuration.errors import ConfigurationError
from asomforge.infrastructure.files import atomic_json
from asomforge.workspace.contracts import DEFAULT_WORKSPACE_ID, Workspace


class WorkspaceRepository:
    """实现 doc/workspaces/projects 下的工作区文件仓储。"""

    def __init__(self, root: Path):
        """创建并保存工作区登记目录。"""
        self.directory = root / "workspaces" / "projects"
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, workspace_id: str) -> Path:
        """校验工作区 ID 并返回登记文件路径。"""
        if workspace_id != DEFAULT_WORKSPACE_ID:
            try:
                UUID(workspace_id)
            except ValueError as error:
                raise ConfigurationError("工作区不存在", 404) from error
        return self.directory / f"{workspace_id}.json"

    def list(self) -> list[Workspace]:
        """按默认工作区优先、更新时间倒序列出全部工作区。"""
        workspaces = [self._read(path) for path in self.directory.glob("*.json") if path.is_file()]
        return sorted(
            workspaces,
            key=lambda item: (item.id != DEFAULT_WORKSPACE_ID, -item.updated_at.timestamp()),
        )

    def list_root_paths(self) -> list[str]:
        """宽松读取全部登记工作区的目录路径，跳过无法解析的文件。"""
        paths: list[str] = []
        for path in sorted(self.directory.glob("*.json")):
            try:
                paths.append(self._read(path).root_path)
            except ConfigurationError:
                continue
        return paths

    def get(self, workspace_id: str) -> Workspace:
        """按 ID 读取工作区。"""
        path = self._path(workspace_id)
        if not path.is_file():
            raise ConfigurationError("工作区不存在", 404)
        return self._read(path)

    def find_by_root_path(self, root_path: str) -> Workspace | None:
        """按规范化目录路径查找已登记的工作区。"""
        target = os.path.normcase(str(Path(root_path).resolve()))
        return next(
            (
                workspace
                for workspace in self.list()
                if os.path.normcase(str(Path(workspace.root_path).resolve())) == target
            ),
            None,
        )

    def save(self, workspace: Workspace) -> Workspace:
        """原子写入工作区登记信息。"""
        atomic_json(self._path(workspace.id), workspace.model_dump(mode="json"))
        return workspace

    def delete(self, workspace_id: str) -> None:
        """删除工作区登记文件，不删除项目目录。"""
        path = self._path(workspace_id)
        if not path.is_file():
            raise ConfigurationError("工作区不存在", 404)
        path.unlink()

    def _read(self, path: Path) -> Workspace:
        """读取并校验单个工作区文件。"""
        try:
            data = json.loads(path.read_text("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("工作区文件必须是 JSON 对象")
            data.pop("mode", None)
            return Workspace.model_validate(data)
        except (ValueError, OSError) as error:
            raise ConfigurationError(f"工作区文件不可读：{path.name}", 422) from error
