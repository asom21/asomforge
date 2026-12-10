# 以本地 JSON 文件保存和读取 Workflow 定义。
# @author tianjun
import json
from pathlib import Path
from uuid import UUID

from asomforge.configuration.errors import ConfigurationError
from asomforge.infrastructure.files import atomic_json
from asomforge.workflow.contracts import Workflow, normalize_workflow_data


class WorkflowRepository:
    """实现 doc/workflows 下的 Workflow 文件仓储。"""

    def __init__(self, root: Path):
        """创建并保存 Workflow 目录。"""
        self.directory = root / "workflows"
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, workflow_id: str) -> Path:
        """校验 Workflow ID 并返回文件路径。"""
        try:
            UUID(workflow_id)
        except ValueError as error:
            raise ConfigurationError("Workflow 不存在", 404) from error
        return self.directory / f"{workflow_id}.json"

    def list(self) -> list[Workflow]:
        """按更新时间倒序列出全部 Workflow。"""
        workflows = [
            self._read(path)
            for path in self.directory.glob("*.json")
            if not path.name.startswith(".")
        ]
        return sorted(workflows, key=lambda item: item.updated_at, reverse=True)

    def get(self, workflow_id: str) -> Workflow:
        """按 ID 读取 Workflow。"""
        path = self._path(workflow_id)
        if not path.is_file():
            raise ConfigurationError("Workflow 不存在", 404)
        return self._read(path)

    def save(self, workflow: Workflow) -> Workflow:
        """原子写入 Workflow 定义。"""
        atomic_json(self._path(workflow.id), workflow.model_dump(mode="json"))
        return workflow

    def delete(self, workflow_id: str) -> None:
        """删除 Workflow 文件。"""
        path = self._path(workflow_id)
        if not path.is_file():
            raise ConfigurationError("Workflow 不存在", 404)
        path.unlink()

    def _read(self, path: Path) -> Workflow:
        """读取 Workflow，并丢弃旧版本节点字段。"""
        try:
            data = normalize_workflow_data(json.loads(path.read_text("utf-8")))
            return Workflow.model_validate(data)
        except (ValueError, KeyError, AttributeError) as error:
            raise ConfigurationError(f"Workflow 文件不可读：{path.name}", 422) from error
