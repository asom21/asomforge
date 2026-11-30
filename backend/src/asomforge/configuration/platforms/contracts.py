# 定义固定运行平台设置、检测结果与目录契约。
# @author tianjun
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import Field

from asomforge.configuration.checks.contracts import CheckContract

PlatformId = Literal["codex", "deepseek_harness"]
PLATFORMS: tuple[PlatformId, ...] = ("codex", "deepseek_harness")


class PlatformContract(CheckContract):
    """固定平台契约基类。"""

    pass


class PlatformTestResult(PlatformContract):
    """记录平台试运行结果。"""

    status: Literal["passed", "limited", "failed"]
    code: str
    message: str
    revision: int
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    duration_ms: int = 0
    cwd: str = ""
    version: str = ""
    provider: str = ""
    model: str = ""
    persisted: bool = True


class PlatformSettings(PlatformContract):
    """保存单个固定平台的本地设置。"""

    platform: PlatformId
    revision: Annotated[int, Field(ge=0)] = 0
    executable_path: str = ""
    config_dir: str = ""
    data_dir: str = ""
    cwd: str = ""
    profile: str = ""
    last_test: PlatformTestResult | None = None


class PlatformSettingsUpdate(PlatformContract):
    """接收平台设置的保存草稿。"""

    platform: PlatformId
    revision: Annotated[int, Field(ge=0)]
    executable_path: str = ""
    config_dir: str = ""
    data_dir: str = ""
    cwd: str = ""


class PlatformCatalog(PlatformContract):
    """返回两个固定平台的设置列表。"""

    platforms: list[PlatformSettings]


class PlatformDetection(PlatformContract):
    """记录平台安装、认证与模型摘要。"""

    platform: PlatformId
    available: bool
    executable_path: str = ""
    config_dir: str = ""
    data_dir: str = ""
    profile: str = ""
    version: str = ""
    authenticated: bool | None = None
    provider: str = ""
    model: str = ""
    protocol: str = ""
    message: str
