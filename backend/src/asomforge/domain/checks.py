# 定义适配器检查结论、类型化详情、资源检查结果及进行中事件。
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
    model_config = ConfigDict(
        extra="forbid", validate_assignment=True, revalidate_instances="always"
    )


class CheckDetails(CheckContract):
    @model_serializer(mode="wrap")
    def omit_absent_options(self, handler):
        return {key: value for key, value in handler(self).items() if value is not None}


class EmptyCheckDetails(CheckDetails):
    pass


class McpCheckDetails(CheckDetails):
    transport: Literal["stdio", "http", "sse"]
    protocol: StrictStr
    tools: NonNegativeInt | None = None
    resources: NonNegativeInt | None = None
    prompts: NonNegativeInt | None = None


class ModelResponseDetails(CheckDetails):
    response_preview: Annotated[StrictStr, Field(max_length=240)] | None = None


class ModelCheckDetails(ModelResponseDetails):
    mode: Literal["generation"] = "generation"
    model_id: StrictStr
    latency_ms: NonNegativeInt
    persisted: StrictBool
    model_name: StrictStr | None = None
    reasoning_effort: Literal["off", "minimal", "low", "medium", "high", "xhigh"] | None = None


class CheckOutcome(CheckContract):
    status: CheckStatus
    code: StrictStr
    message: StrictStr
    details: EmptyCheckDetails | McpCheckDetails | ModelCheckDetails | ModelResponseDetails = Field(
        default_factory=EmptyCheckDetails
    )


class CheckResult(CheckOutcome):
    resource_id: StrictStr
    revision: NonNegativeInt
    cwd: StrictStr
    checked_at: datetime
    details: EmptyCheckDetails | McpCheckDetails | ModelCheckDetails = Field(
        default_factory=EmptyCheckDetails
    )

    @classmethod
    def internal_error(
        cls, resource_id: str = "", revision: int = 0, cwd: str = ""
    ) -> "CheckResult":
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
    status: Literal["running"] = "running"
    message: StrictStr = "正在连接并检查配置…"
