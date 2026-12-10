# 将两个固定运行平台的设置与最新试运行结果保存到本地文件。
# @author tianjun
import json
from pathlib import Path
from threading import RLock

from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.platforms.contracts import (
    PLATFORMS,
    PlatformId,
    PlatformSettings,
    PlatformTestResult,
)
from asomforge.infrastructure.files import atomic_json


class PlatformFileRepository:
    """把固定平台设置和最近试运行结果保存到本地。"""

    def __init__(self, root: Path):
        """解析数据根目录并创建写锁。"""
        self.root = root.resolve()
        self.settings_dir = self.root / "config" / "platforms" / "settings"
        self.lock = RLock()

    def list(self) -> list[PlatformSettings]:
        """读取两个固定平台的设置。"""
        return [self.get(platform) for platform in PLATFORMS]

    def get(self, platform: PlatformId) -> PlatformSettings:
        """读取单个平台设置，缺省时返回默认值。"""
        path = self.settings_dir / f"{platform}.json"
        if not path.exists():
            return PlatformSettings(platform=platform)
        try:
            data = json.loads(path.read_text("utf-8"))
            try:
                return PlatformSettings.model_validate(data)
            except ValueError:
                # 旧版本保存了已删除的平台字段，只保留当前契约内的键。
                known = {name: data[name] for name in PlatformSettings.model_fields if name in data}
                known["last_test"] = None
                return PlatformSettings.model_validate(known)
        except (ValueError, OSError) as error:
            raise ConfigurationError(f"{platform} 设置文件不可读，请检查本地数据目录") from error

    def save(self, settings: PlatformSettings) -> PlatformSettings:
        """校验 revision 后保存平台设置。"""
        with self.lock:
            current = self.get(settings.platform)
            if current.revision != settings.revision:
                raise ConfigurationError("平台设置已变化，请刷新后重试", 409)
            updated = settings.model_copy(
                update={"revision": current.revision + 1, "last_test": None}
            )
            atomic_json(
                self.settings_dir / f"{settings.platform}.json",
                updated.model_dump(mode="json"),
            )
            return updated

    def record_test(self, result: PlatformTestResult, platform: PlatformId) -> bool:
        """仅在版本匹配时登记试运行结果。"""
        with self.lock:
            current = self.get(platform)
            if current.revision != result.revision:
                return False
            current.last_test = result
            atomic_json(self.settings_dir / f"{platform}.json", current.model_dump(mode="json"))
            return True
