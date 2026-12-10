# 协调固定平台设置、检测、模型列表与试运行结果登记。
# @author tianjun
import asyncio
from time import perf_counter

from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.platforms.contracts import (
    PLATFORM_MODELS,
    PlatformCatalog,
    PlatformDetection,
    PlatformId,
    PlatformSettings,
    PlatformSettingsUpdate,
    PlatformTestResult,
)
from asomforge.configuration.ports import PlatformProbe, PlatformSettingsStore


class PlatformService:
    """协调 Claude Code、Codex 的设置、检测和试运行。"""

    def __init__(self, repository: PlatformSettingsStore, probe: PlatformProbe, timeout: float):
        """注入设置仓储、平台探针与超时。"""
        self.repository = repository
        self.probe = probe
        self.timeout = timeout

    def list(self) -> PlatformCatalog:
        """返回两个固定平台及其模型候选。"""
        platforms = [self._with_models(item) for item in self.repository.list()]
        return PlatformCatalog(platforms=platforms)

    def save(self, platform: PlatformId, draft: PlatformSettingsUpdate) -> PlatformSettings:
        """校验草稿并保存平台设置。"""
        return self._with_models(self.repository.save(self._settings_from_draft(platform, draft)))

    @staticmethod
    def _with_models(settings: PlatformSettings) -> PlatformSettings:
        """附加适配器声明的模型候选，不写入用户设置文件。"""
        return settings.model_copy(update={"models": PLATFORM_MODELS[settings.platform]})

    @staticmethod
    def _settings_from_draft(
        platform: PlatformId, draft: PlatformSettingsUpdate
    ) -> PlatformSettings:
        """把保存草稿转换为平台设置并校验字段。"""
        if draft.platform != platform:
            raise ConfigurationError("平台类型与当前设置入口不匹配")
        return PlatformSettings(
            platform=platform,
            revision=draft.revision,
            executable_path=draft.executable_path.strip(),
            default_model=draft.default_model.strip(),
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
        try:
            async with asyncio.timeout(self.timeout):
                result = await self.probe.test(platform, settings, self.timeout)
        except TimeoutError:
            result = PlatformTestResult(
                status="failed",
                code="timeout",
                message="平台试运行超时，请检查认证和本机版本",
                revision=settings.revision,
            )
        result = PlatformTestResult.model_validate(result)
        result.revision = settings.revision
        result.duration_ms = round((perf_counter() - started) * 1000)
        if result.code != "internal_error":
            result.persisted = self.repository.record_test(result, platform)
        else:
            result.persisted = False
        return result
