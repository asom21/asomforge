# 声明配置仓储、平台设置与平台探针接口。
# @author tianjun
from __future__ import annotations

from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from asomforge.configuration.platforms.contracts import (
        PlatformDetection,
        PlatformId,
        PlatformSettings,
        PlatformTestResult,
    )
    from asomforge.configuration.resources.contracts import Kind, Resource


class ConfigurationRepository(Protocol):
    """声明配置资源和 Skill 文件的存取接口。"""

    def transaction(self) -> AbstractContextManager: ...
    def list(self, kind: Kind) -> list[Resource]: ...
    def get(self, kind: Kind, resource_id: str) -> Resource: ...
    def put(self, resource: Resource, assets: dict[str, bytes] | None = None) -> None: ...
    def delete(self, kind: Kind, resource_id: str) -> None: ...
    def preserve_source(self, resource_id: str, source: dict) -> None: ...
    def asset_files(self, resource_id: str) -> dict[str, bytes]: ...


class PlatformSettingsStore(Protocol):
    """声明固定平台设置的存取接口。"""

    def list(self) -> list[PlatformSettings]: ...
    def get(self, platform: PlatformId) -> PlatformSettings: ...
    def save(self, settings: PlatformSettings) -> PlatformSettings: ...
    def record_test(self, result: PlatformTestResult, platform: PlatformId) -> bool: ...


class PlatformProbe(Protocol):
    """声明平台检测与试运行探针。"""

    def models(self, platform: PlatformId) -> list[str]: ...

    async def detect(
        self, platform: PlatformId, settings: PlatformSettings
    ) -> PlatformDetection: ...

    async def test(
        self, platform: PlatformId, settings: PlatformSettings, timeout: float
    ) -> PlatformTestResult: ...
