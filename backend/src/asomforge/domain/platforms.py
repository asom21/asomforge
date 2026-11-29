# 定义固定运行平台的设置、自动发现结果与试运行记录。
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

PlatformId = Literal["codex", "deepseek_harness"]
PLATFORMS: tuple[PlatformId, ...] = ("codex", "deepseek_harness")


class PlatformContract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlatformTestResult(PlatformContract):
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
    platform: PlatformId
    revision: Annotated[int, Field(ge=0)] = 0
    executable_path: str = ""
    config_dir: str = ""
    data_dir: str = ""
    cwd: str = ""
    profile: str = ""
    last_test: PlatformTestResult | None = None


class PlatformSettingsUpdate(PlatformContract):
    platform: PlatformId
    revision: Annotated[int, Field(ge=0)]
    executable_path: str = ""
    config_dir: str = ""
    data_dir: str = ""
    cwd: str = ""


class LegacyPlatform(PlatformContract):
    id: str
    name: str
    platform: PlatformId
    command: str = ""
    cwd: str = ""
    revision: int


class PlatformCatalog(PlatformContract):
    platforms: list[PlatformSettings]
    legacy: list[LegacyPlatform]


class PlatformDetection(PlatformContract):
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
