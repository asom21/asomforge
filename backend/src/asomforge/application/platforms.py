# 协调固定平台设置、遗留配置展示、自动发现与试运行结果登记。
import asyncio
from time import perf_counter

from asomforge.application.configurations import ConfigurationService
from asomforge.domain.configurations import ConfigurationError
from asomforge.domain.platforms import (
    PLATFORMS,
    PlatformCatalog,
    PlatformDetection,
    PlatformId,
    PlatformSettings,
    PlatformSettingsUpdate,
    PlatformTestResult,
)
from asomforge.infrastructure.platforms import PlatformFileRepository


class PlatformService:
    def __init__(
        self,
        repository: PlatformFileRepository,
        configurations: ConfigurationService,
        timeout: float,
    ):
        self.repository = repository
        self.configurations = configurations
        self.timeout = timeout

    def list(self) -> PlatformCatalog:
        legacy = [
            {
                "id": item.id,
                "name": item.name,
                "platform": item.config.get("platform"),
                "command": item.config.get("command", ""),
                "cwd": item.config.get("cwd") or "",
                "revision": item.revision,
            }
            for item in self.configurations.repository.list("platforms")
            if item.config.get("platform") in PLATFORMS
        ]
        return PlatformCatalog(platforms=self.repository.list(), legacy=legacy)

    def save(self, platform: PlatformId, draft: PlatformSettingsUpdate) -> PlatformSettings:
        return self.repository.save(self._settings_from_draft(platform, draft))

    @staticmethod
    def _settings_from_draft(
        platform: PlatformId, draft: PlatformSettingsUpdate
    ) -> PlatformSettings:
        if draft.platform != platform:
            raise ConfigurationError("平台类型与当前设置入口不匹配")
        if platform == "codex" and draft.data_dir:
            raise ConfigurationError("Codex 使用 config_dir，不配置 Harness data_dir")
        if platform == "deepseek_harness" and draft.config_dir:
            raise ConfigurationError(
                "DeepSeek Harness 使用 data_dir 和 profile，不配置 Codex config_dir"
            )
        return PlatformSettings(
            platform=platform,
            revision=draft.revision,
            executable_path=draft.executable_path.strip(),
            config_dir=draft.config_dir.strip(),
            data_dir=draft.data_dir.strip(),
            cwd=draft.cwd.strip(),
            profile="headless" if platform == "deepseek_harness" else "",
        )

    async def detect(
        self, platform: PlatformId, draft: PlatformSettingsUpdate | None = None
    ) -> PlatformDetection:
        settings = (
            self._settings_from_draft(platform, draft) if draft else self.repository.get(platform)
        )
        try:
            async with asyncio.timeout(self.timeout):
                if platform == "codex":
                    from asomforge.runtimes.codex import detect_codex

                    return await detect_codex(settings)
                from asomforge.runtimes.harness import detect_harness

                return await detect_harness(settings)
        except TimeoutError:
            return PlatformDetection(
                platform=platform,
                available=False,
                message="平台检测超时；可检查手动填写的程序路径后重试",
            )

    async def test(self, platform: PlatformId) -> PlatformTestResult:
        settings = self.repository.get(platform)
        started = perf_counter()
        if platform == "codex":
            from asomforge.runtimes.codex import test_codex

            result = await test_codex(settings, self.timeout)
        else:
            from asomforge.runtimes.harness import test_harness

            result = await test_harness(settings, self.timeout)
        result = PlatformTestResult.model_validate(result)
        result.revision = settings.revision
        result.duration_ms = round((perf_counter() - started) * 1000)
        result.model_dump_json()
        if result.code != "internal_error":
            result.persisted = self.repository.record_test(result, platform)
        else:
            result.persisted = False
        return result
