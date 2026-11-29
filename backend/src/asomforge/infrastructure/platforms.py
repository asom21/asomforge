# 将两个固定运行平台的设置与最新试运行结果保存到本地文件。
import json
from pathlib import Path
from threading import RLock

from asomforge.domain.configurations import ConfigurationError
from asomforge.domain.platforms import PLATFORMS, PlatformId, PlatformSettings, PlatformTestResult
from asomforge.infrastructure.files import atomic_json


class PlatformFileRepository:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.settings_dir = self.root / "config" / "platforms" / "settings"
        self.lock = RLock()

    def list(self) -> list[PlatformSettings]:
        return [self.get(platform) for platform in PLATFORMS]

    def get(self, platform: PlatformId) -> PlatformSettings:
        path = self.settings_dir / f"{platform}.json"
        if not path.exists():
            return PlatformSettings(
                platform=platform,
                profile="headless" if platform == "deepseek_harness" else "",
            )
        try:
            return PlatformSettings.model_validate(json.loads(path.read_text("utf-8")))
        except (ValueError, OSError) as error:
            raise ConfigurationError(f"{platform} 设置文件不可读，请检查本地数据目录") from error

    def save(self, settings: PlatformSettings) -> PlatformSettings:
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
        with self.lock:
            current = self.get(platform)
            if current.revision != result.revision:
                return False
            current.last_test = result
            atomic_json(self.settings_dir / f"{platform}.json", current.model_dump(mode="json"))
            return True
