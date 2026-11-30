# 将固定平台的检测与试运行路由到各自的运行时适配器。
# @author tianjun
from asomforge.configuration.platforms.contracts import (
    PlatformDetection,
    PlatformId,
    PlatformSettings,
    PlatformTestResult,
)
from asomforge.runtimes.codex import detect as codex_detect
from asomforge.runtimes.codex import smoke as codex_smoke
from asomforge.runtimes.harness import detect as harness_detect
from asomforge.runtimes.harness import smoke as harness_smoke


class RuntimePlatformProbe:
    """把固定平台请求路由到 Codex 或 Harness 适配器。"""

    async def detect(self, platform: PlatformId, settings: PlatformSettings) -> PlatformDetection:
        """调用对应平台的检测适配器。"""
        if platform == "codex":
            return await codex_detect.detect_codex(settings)
        return await harness_detect.detect_harness(settings)

    async def test(
        self, platform: PlatformId, settings: PlatformSettings, timeout: float
    ) -> PlatformTestResult:
        """调用对应平台的隔离试运行适配器。"""
        if platform == "codex":
            return await codex_smoke.test_codex(settings, timeout)
        return await harness_smoke.test_harness(settings, timeout)
