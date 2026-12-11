# 定义项目定时触发及其创建、编辑请求契约。
# @author tianjun
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

TriggerMode = Literal["fresh", "threaded"]
ScheduleType = Literal["interval", "cron"]


class TriggerContract(BaseModel):
    """定时触发模块的严格 Pydantic 基类。"""

    model_config = ConfigDict(extra="forbid")


class Trigger(TriggerContract):
    """按固定间隔或 cron 表达式在工作区运行流程模板的配置。"""

    schema_version: Literal[1] = 1
    id: str
    name: Annotated[str, Field(min_length=1, max_length=120)]
    workspace_id: str
    workflow_id: str
    title: str = ""
    input: Annotated[str, Field(min_length=1)]
    schedule_type: ScheduleType = "interval"
    interval_minutes: Annotated[int, Field(ge=1, le=10080)] = 60
    cron: str = ""
    webhook_token: str = ""
    mode: TriggerMode = "fresh"
    enabled: bool = True
    last_run_at: datetime | None = None
    revision: Annotated[int, Field(ge=1)] = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class TriggerDraft(TriggerContract):
    """创建或编辑定时触发时提交的草稿。"""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    workspace_id: str
    workflow_id: str
    title: str = ""
    input: Annotated[str, Field(min_length=1)]
    schedule_type: ScheduleType = "interval"
    interval_minutes: Annotated[int, Field(ge=1, le=10080)] = 60
    cron: str = ""
    mode: TriggerMode = "fresh"
    enabled: bool = True
    revision: int | None = None

    @model_validator(mode="after")
    def normalize(self) -> Self:
        """去掉名称、输入和 cron 的空白，并清空未使用的排期。"""
        self.name = self.name.strip()
        self.input = self.input.strip()
        self.cron = self.cron.strip()
        if not self.input:
            raise ValueError("请填写触发运行的任务说明")
        if self.schedule_type == "interval":
            self.cron = ""
        return self
