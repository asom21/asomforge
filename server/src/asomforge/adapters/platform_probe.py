# 将固定平台的检测与试运行路由到 Claude Code 或 Codex 适配器。
# @author tianjun
from asomforge.adapters.claude import detect as claude_detect
from asomforge.adapters.claude import smoke as claude_smoke
from asomforge.adapters.codex import detect as codex_detect
from asomforge.adapters.codex import smoke as codex_smoke
from asomforge.configuration.platforms.contracts import (
    PlatformDetection,
    PlatformId,
    PlatformSettings,
    PlatformTestResult,
)


class RuntimePlatformProbe:
    """把固定平台请求路由到 Claude Code 或 Codex 适配器。"""

    def models(self, platform: PlatformId) -> list[str]:
        """返回对应适配器声明的模型候选。"""
        if platform == "claude_code":
            return claude_detect.claude_models()
        return codex_detect.codex_models("")

    async def detect(self, platform: PlatformId, settings: PlatformSettings) -> PlatformDetection:
        """调用对应平台的检测适配器。"""
        if platform == "claude_code":
            return await claude_detect.detect_claude(settings)
        return await codex_detect.detect_codex(settings)

    async def test(
        self, platform: PlatformId, settings: PlatformSettings, timeout: float
    ) -> PlatformTestResult:
        """调用对应平台的隔离试运行适配器。"""
        if platform == "claude_code":
            return await claude_smoke.test_claude(settings, timeout)
        return await codex_smoke.test_codex(settings, timeout)
