# 定义检查结论、类型化详情与进行中事件。
# @author tianjun
from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    model_serializer,
)

INTERNAL_ERROR_MESSAGE = "检查未完成，服务内部发生错误，请重试或查看本地诊断日志"
CheckStatus = Literal["passed", "limited", "failed"]
NonNegativeInt = Annotated[StrictInt, Field(ge=0)]


class CheckContract(BaseModel):
    """检查结果契约基类，禁止未知字段并校验赋值。"""

    model_config = ConfigDict(
        extra="forbid", validate_assignment=True, revalidate_instances="always"
    )


class CheckDetails(CheckContract):
    """检查详情基类，序列化时省略空值。"""

    @model_serializer(mode="wrap")
    def omit_absent_options(self, handler):
        """序列化时省略值为 None 的可选字段。"""
        return {key: value for key, value in handler(self).items() if value is not None}


class EmptyCheckDetails(CheckDetails):
    """表示没有额外详情的检查结果。"""

    pass


class McpCheckDetails(CheckDetails):
    """记录 MCP 协议、能力数量等发现结果。"""

    transport: Literal["stdio", "http", "sse"]
    protocol: StrictStr
    tools: NonNegativeInt | None = None
    resources: NonNegativeInt | None = None
    prompts: NonNegativeInt | None = None


class ModelResponseDetails(CheckDetails):
    """记录模型响应预览。"""

    response_preview: Annotated[StrictStr, Field(max_length=240)] | None = None


class ModelCheckDetails(ModelResponseDetails):
    """记录模型测试的生成元数据。"""

    mode: Literal["generation"] = "generation"
    model_id: StrictStr
    latency_ms: NonNegativeInt
    persisted: StrictBool
    model_name: StrictStr | None = None
    reasoning_effort: Literal["off", "minimal", "low", "medium", "high", "xhigh"] | None = None


class CheckOutcome(CheckContract):
    """适配器返回的检查结论。"""

    status: CheckStatus
    code: StrictStr
    message: StrictStr
    details: EmptyCheckDetails | McpCheckDetails | ModelCheckDetails | ModelResponseDetails = Field(
        default_factory=EmptyCheckDetails
    )


class CheckResult(CheckOutcome):
    """关联资源版本的完整检查结果。"""

    resource_id: StrictStr
    revision: NonNegativeInt
    cwd: StrictStr
    checked_at: datetime
    details: EmptyCheckDetails | McpCheckDetails | ModelCheckDetails = Field(
        default_factory=EmptyCheckDetails
    )

    @classmethod
    def internal_error(cls, resource_id: str = "", revision: int = 0, cwd: str = "") -> CheckResult:
        """构造脱敏的内部错误终态。"""
        return cls(
            status="failed",
            code="internal_error",
            message=INTERNAL_ERROR_MESSAGE,
            resource_id=resource_id,
            revision=revision,
            cwd=cwd,
            checked_at=datetime.now(UTC),
        )


class CheckRunningEvent(CheckContract):
    """检查进行中的 SSE 事件。"""

    status: Literal["running"] = "running"
    message: StrictStr = "正在连接并检查配置…"
