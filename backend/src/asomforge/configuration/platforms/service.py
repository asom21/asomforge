# 协调固定平台设置、检测与试运行结果登记。
# @author tianjun
import asyncio
from time import perf_counter

from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.platforms.contracts import (
    PlatformCatalog,
    PlatformDetection,
    PlatformId,
    PlatformSettings,
    PlatformSettingsUpdate,
    PlatformTestResult,
)
from asomforge.configuration.ports import PlatformProbe, PlatformSettingsStore


class PlatformService:
    """协调固定平台设置、检测和试运行登记。"""

    def __init__(self, repository: PlatformSettingsStore, probe: PlatformProbe, timeout: float):
        """注入设置仓储、平台探针与超时。"""
        self.repository = repository
        self.probe = probe
        self.timeout = timeout

    def list(self) -> PlatformCatalog:
        """返回两个固定平台及其最近结果。"""
        return PlatformCatalog(platforms=self.repository.list())

    def save(self, platform: PlatformId, draft: PlatformSettingsUpdate) -> PlatformSettings:
        """校验草稿并保存平台设置。"""
        return self.repository.save(self._settings_from_draft(platform, draft))

    @staticmethod
    def _settings_from_draft(
        platform: PlatformId, draft: PlatformSettingsUpdate
    ) -> PlatformSettings:
        """把保存草稿转换为平台设置并校验字段。"""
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
        """调用平台探针，超时转为不可用结果。"""
        settings = (
            self._settings_from_draft(platform, draft) if draft else self.repository.get(platform)
        )
        try:
            async with asyncio.timeout(self.timeout):
                return await self.probe.detect(platform, settings)
        except TimeoutError:
            return PlatformDetection(
                platform=platform,
                available=False,
                message="平台检测超时；可检查手动填写的程序路径后重试",
            )

    async def test(self, platform: PlatformId) -> PlatformTestResult:
        """执行隔离试运行并登记当前版本结果。"""
        settings = self.repository.get(platform)
        started = perf_counter()
        result = await self.probe.test(platform, settings, self.timeout)
        result = PlatformTestResult.model_validate(result)
        result.revision = settings.revision
        result.duration_ms = round((perf_counter() - started) * 1000)
        result.model_dump_json()
        if result.code != "internal_error":
            result.persisted = self.repository.record_test(result, platform)
        else:
            result.persisted = False
        return result
