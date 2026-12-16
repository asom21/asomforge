# 以本地 JSON 文件保存定时任务配置。
# @author tianjun
import json
from pathlib import Path
from uuid import UUID

from asomforge.configuration.errors import ConfigurationError
from asomforge.infrastructure.files import atomic_json
from asomforge.schedule.contracts import ScheduledTask


class ScheduleRepository:
    """实现 doc/schedules 下的定时任务文件仓储。"""

    def __init__(self, root: Path):
        """创建并保存定时任务目录。"""
        self.directory = root / "schedules"
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, task_id: str) -> Path:
        """校验任务 ID 并返回文件路径。"""
        try:
            UUID(task_id)
        except ValueError as error:
            raise ConfigurationError("定时任务不存在", 404) from error
        return self.directory / f"{task_id}.json"

    def list(self) -> list[ScheduledTask]:
        """按更新时间倒序列出全部定时任务。"""
        tasks = [self._read(path) for path in self.directory.glob("*.json") if path.is_file()]
        return sorted(tasks, key=lambda item: item.updated_at, reverse=True)

    def get(self, task_id: str) -> ScheduledTask:
        """按 ID 读取定时任务。"""
        path = self._path(task_id)
        if not path.is_file():
            raise ConfigurationError("定时任务不存在", 404)
        return self._read(path)

    def save(self, task: ScheduledTask) -> ScheduledTask:
        """原子写入定时任务配置。"""
        atomic_json(self._path(task.id), task.model_dump(mode="json"))
        return task

    def delete(self, task_id: str) -> None:
        """删除定时任务配置。"""
        path = self._path(task_id)
        if not path.is_file():
            raise ConfigurationError("定时任务不存在", 404)
        path.unlink()

    def _read(self, path: Path) -> ScheduledTask:
        """读取并校验单个定时任务文件。"""
        try:
            return ScheduledTask.model_validate(json.loads(path.read_text("utf-8")))
        except (ValueError, OSError) as error:
            raise ConfigurationError(f"定时任务文件不可读：{path.name}", 422) from error
