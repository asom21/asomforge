# 管理定时任务配置并计算到期时间。
# @author tianjun
from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from asomforge.configuration.errors import ConfigurationError
from asomforge.organization.service import InstanceService
from asomforge.schedule.contracts import LastRunStatus, ScheduledTask, ScheduledTaskDraft
from asomforge.schedule.cron import next_after as cron_next
from asomforge.schedule.cron import validate as validate_cron
from asomforge.schedule.repository import ScheduleRepository


class ScheduleService:
    """处理跨工作区定时任务的创建、更新、删除和到期判断。"""

    def __init__(self, repository: ScheduleRepository, instances: InstanceService):
        """注入定时任务仓储和组织实例服务。"""
        self.repository = repository
        self.instances = instances

    def list(self, workspace_id: str | None = None) -> list[ScheduledTask]:
        """按工作区筛选定时任务。"""
        tasks = self.repository.list()
        if not workspace_id:
            return tasks
        return [
            item
            for item in tasks
            if self.instances.get(item.organization_instance_id).workspace_id == workspace_id
        ]

    def get(self, task_id: str) -> ScheduledTask:
        """按 ID 读取定时任务。"""
        return self.repository.get(task_id)

    def create(self, draft: ScheduledTaskDraft) -> ScheduledTask:
        """校验实例和排期后创建定时任务。"""
        self.instances.get(draft.organization_instance_id)
        self._validate_schedule(draft)
        now = datetime.now(UTC)
        task = ScheduledTask(
            id=str(uuid4()),
            name=draft.name,
            organization_instance_id=draft.organization_instance_id,
            title=draft.title.strip(),
            input=draft.input,
            schedule_type=draft.schedule_type,
            interval_minutes=draft.interval_minutes,
            cron=draft.cron,
            webhook_token=secrets.token_hex(16),
            enabled=draft.enabled,
            created_at=now,
            updated_at=now,
        )
        return self.repository.save(task)

    def update(self, task_id: str, draft: ScheduledTaskDraft) -> ScheduledTask:
        """校验 revision、实例和排期后更新定时任务。"""
        current = self.repository.get(task_id)
        if draft.revision != current.revision:
            raise ConfigurationError("定时任务已被修改，请刷新后再保存", 409)
        self.instances.get(draft.organization_instance_id)
        self._validate_schedule(draft)
        task = current.model_copy(
            update={
                "name": draft.name,
                "organization_instance_id": draft.organization_instance_id,
                "title": draft.title.strip(),
                "input": draft.input,
                "schedule_type": draft.schedule_type,
                "interval_minutes": draft.interval_minutes,
                "cron": draft.cron,
                "enabled": draft.enabled,
                "revision": current.revision + 1,
                "updated_at": datetime.now(UTC),
            }
        )
        return self.repository.save(task)

    def delete(self, task_id: str) -> None:
        """删除定时任务。"""
        self.repository.delete(task_id)

    def references_instance(self, instance_id: str) -> bool:
        """判断是否有定时任务引用该组织实例。"""
        return any(item.organization_instance_id == instance_id for item in self.repository.list())

    def get_by_webhook_token(self, token: str) -> ScheduledTask:
        """按 Webhook 令牌读取定时任务。"""
        for task in self.repository.list():
            if task.webhook_token and secrets.compare_digest(task.webhook_token, token):
                return task
        raise ConfigurationError("Webhook 地址无效", 404)

    def due(self, now: datetime | None = None) -> list[ScheduledTask]:
        """返回已启用且到达下一次执行时间的任务。"""
        moment = now or datetime.now(UTC)
        due = []
        for task in self.repository.list():
            if not task.enabled:
                continue
            base = task.last_run_at or task.created_at
            if task.schedule_type == "cron":
                if not task.cron:
                    continue
                try:
                    next_run = cron_next(task.cron, base)
                except ValueError:
                    continue
                if moment >= next_run:
                    due.append(task)
                continue
            if moment >= base + timedelta(minutes=task.interval_minutes):
                due.append(task)
        return due

    def mark_ran(
        self,
        task_id: str,
        status: LastRunStatus,
        message: str = "",
        now: datetime | None = None,
    ) -> ScheduledTask:
        """记录一次到期的执行结果，避免同一周期重复启动。"""
        task = self.repository.get(task_id)
        updated = task.model_copy(
            update={
                "last_run_at": now or datetime.now(UTC),
                "last_status": status,
                "last_message": message,
            }
        )
        return self.repository.save(updated)

    def _validate_schedule(self, draft: ScheduledTaskDraft) -> None:
        """校验 cron 排期可以解析并能在合理时间内命中。"""
        if draft.schedule_type != "cron":
            return
        try:
            validate_cron(draft.cron)
            cron_next(draft.cron, datetime.now(UTC))
        except ValueError as error:
            raise ConfigurationError(f"cron 表达式不合法：{error}", 422) from error
