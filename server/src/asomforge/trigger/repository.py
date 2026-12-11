# 以本地 JSON 文件保存项目定时触发配置。
# @author tianjun
import json
from pathlib import Path
from uuid import UUID

from asomforge.configuration.errors import ConfigurationError
from asomforge.infrastructure.files import atomic_json
from asomforge.trigger.contracts import Trigger


class TriggerRepository:
    """实现 doc/triggers 下的定时触发文件仓储。"""

    def __init__(self, root: Path):
        """创建并保存定时触发目录。"""
        self.directory = root / "triggers"
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, trigger_id: str) -> Path:
        """校验触发 ID 并返回文件路径。"""
        try:
            UUID(trigger_id)
        except ValueError as error:
            raise ConfigurationError("定时触发不存在", 404) from error
        return self.directory / f"{trigger_id}.json"

    def list(self) -> list[Trigger]:
        """按更新时间倒序列出全部定时触发。"""
        triggers = [self._read(path) for path in self.directory.glob("*.json") if path.is_file()]
        return sorted(triggers, key=lambda item: item.updated_at, reverse=True)

    def get(self, trigger_id: str) -> Trigger:
        """按 ID 读取定时触发。"""
        path = self._path(trigger_id)
        if not path.is_file():
            raise ConfigurationError("定时触发不存在", 404)
        return self._read(path)

    def save(self, trigger: Trigger) -> Trigger:
        """原子写入定时触发配置。"""
        atomic_json(self._path(trigger.id), trigger.model_dump(mode="json"))
        return trigger

    def delete(self, trigger_id: str) -> None:
        """删除定时触发配置。"""
        path = self._path(trigger_id)
        if not path.is_file():
            raise ConfigurationError("定时触发不存在", 404)
        path.unlink()

    def _read(self, path: Path) -> Trigger:
        """读取并校验单个定时触发文件。"""
        try:
            return Trigger.model_validate(json.loads(path.read_text("utf-8")))
        except (ValueError, OSError) as error:
            raise ConfigurationError(f"定时触发文件不可读：{path.name}", 422) from error
