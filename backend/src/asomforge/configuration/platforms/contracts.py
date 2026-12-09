# 定义 Claude Code、Codex 两个固定平台的设置、检测与试运行契约。
# @author tianjun
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

PlatformId = Literal["claude_code", "codex"]
PLATFORMS: tuple[PlatformId, ...] = ("claude_code", "codex")
PLATFORM_LABELS: dict[PlatformId, str] = {
    "claude_code": "Claude Code",
    "codex": "Codex",
}
PLATFORM_MODELS: dict[PlatformId, list[str]] = {
    "claude_code": [
        "fable",
        "opus",
        "sonnet",
        "haiku",
        "claude-fable-5-2",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
    ],
    "codex": ["gpt-6.1-sol", "gpt-5.3-codex"],
}


class PlatformContract(BaseModel):
    """固定平台契约基类，禁止未知字段并校验赋值。"""

    model_config = ConfigDict(
        extra="forbid", validate_assignment=True, revalidate_instances="always"
    )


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
    default_model: str = ""
    models: list[str] = Field(default_factory=list)
    last_test: PlatformTestResult | None = None


class PlatformSettingsUpdate(PlatformContract):
    """接收平台设置的保存草稿。"""

    platform: PlatformId
    revision: Annotated[int, Field(ge=0)]
    executable_path: str = ""
    default_model: str = ""


class PlatformCatalog(PlatformContract):
    """返回两个固定平台的设置列表。"""

    platforms: list[PlatformSettings]


class PlatformDetection(PlatformContract):
    """记录平台安装、认证与模型摘要。"""

    platform: PlatformId
    available: bool
    executable_path: str = ""
    version: str = ""
    authenticated: bool | None = None
    provider: str = ""
    model: str = ""
    models: list[str] = Field(default_factory=list)
    message: str = ""
