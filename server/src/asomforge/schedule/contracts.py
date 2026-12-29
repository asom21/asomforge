# 定义绑定组织实例的定时任务及其创建、编辑请求契约。
# @author tianjun
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

ScheduleType = Literal["interval", "cron"]
LastRunStatus = Literal["", "started", "skipped", "failed"]
IntervalMinutes = Annotated[int, Field(ge=1, le=10080)]


class ScheduleContract(BaseModel):
    """定时任务模块的严格 Pydantic 基类。"""

    model_config = ConfigDict(extra="forbid")


class ScheduledTask(ScheduleContract):
    """按固定间隔或 cron 表达式在组织实例上启动普通 Run 的配置。"""

    schema_version: Literal[1] = 1
    id: str
    name: Annotated[str, Field(min_length=1, max_length=120)]
    organization_instance_id: str
    title: str = ""
    input: Annotated[str, Field(min_length=1)]
    schedule_type: ScheduleType = "interval"
    interval_minutes: IntervalMinutes = 60
    cron: str = ""
    webhook_token: str = ""
    enabled: bool = True
    last_run_at: datetime | None = None
    last_status: LastRunStatus = ""
    last_message: str = ""
    revision: Annotated[int, Field(ge=1)] = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ScheduledTaskDraft(ScheduleContract):
    """创建或编辑定时任务时提交的草稿。"""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    organization_instance_id: str
    title: str = ""
    input: Annotated[str, Field(min_length=1)]
    schedule_type: ScheduleType = "interval"
    interval_minutes: IntervalMinutes = 60
    cron: str = ""
    enabled: bool = True
    revision: int | None = None

    @model_validator(mode="after")
    def normalize(self) -> Self:
        """去掉名称、输入和 cron 的空白，并清空未使用的排期。"""
        self.name = self.name.strip()
        self.input = self.input.strip()
        self.cron = self.cron.strip()
        if not self.input:
            raise ValueError("请填写定时任务的任务说明")
        if self.schedule_type == "interval":
            self.cron = ""
        return self
