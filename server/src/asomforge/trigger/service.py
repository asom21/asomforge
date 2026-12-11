# 管理项目定时触发并计算到期时间。
# @author tianjun
from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from asomforge.configuration.errors import ConfigurationError
from asomforge.trigger.contracts import Trigger, TriggerDraft
from asomforge.trigger.cron import next_after as cron_next
from asomforge.trigger.cron import validate as validate_cron
from asomforge.trigger.repository import TriggerRepository
from asomforge.workflow.service import WorkflowService
from asomforge.workspace.service import WorkspaceService


class TriggerService:
    """处理定时触发的创建、更新、删除和到期判断。"""

    def __init__(
        self,
        repository: TriggerRepository,
        workflows: WorkflowService,
        workspaces: WorkspaceService,
    ):
        """注入触发仓储、流程服务和工作区服务。"""
        self.repository = repository
        self.workflows = workflows
        self.workspaces = workspaces

    def list(self, workspace_id: str | None = None) -> list[Trigger]:
        """按工作区筛选定时触发。"""
        triggers = self.repository.list()
        if not workspace_id:
            return triggers
        return [item for item in triggers if item.workspace_id == workspace_id]

    def get(self, trigger_id: str) -> Trigger:
        """按 ID 读取定时触发。"""
        return self.repository.get(trigger_id)

    def create(self, draft: TriggerDraft) -> Trigger:
        """校验工作区、流程和排期后创建定时触发。"""
        self._validate_refs(draft.workspace_id, draft.workflow_id)
        self._validate_schedule(draft)
        now = datetime.now(UTC)
        trigger = Trigger(
            id=str(uuid4()),
            name=draft.name,
            workspace_id=draft.workspace_id,
            workflow_id=draft.workflow_id,
            title=draft.title.strip(),
            input=draft.input,
            schedule_type=draft.schedule_type,
            interval_minutes=draft.interval_minutes,
            cron=draft.cron,
            webhook_token=secrets.token_hex(16),
            mode=draft.mode,
            enabled=draft.enabled,
            created_at=now,
            updated_at=now,
        )
        return self.repository.save(trigger)

    def update(self, trigger_id: str, draft: TriggerDraft) -> Trigger:
        """校验 revision、工作区、流程和排期后更新定时触发。"""
        current = self.repository.get(trigger_id)
        if draft.revision != current.revision:
            raise ConfigurationError("定时触发已被修改，请刷新后再保存", 409)
        self._validate_refs(draft.workspace_id, draft.workflow_id)
        self._validate_schedule(draft)
        trigger = current.model_copy(
            update={
                "name": draft.name,
                "workspace_id": draft.workspace_id,
                "workflow_id": draft.workflow_id,
                "title": draft.title.strip(),
                "input": draft.input,
                "schedule_type": draft.schedule_type,
                "interval_minutes": draft.interval_minutes,
                "cron": draft.cron,
                "mode": draft.mode,
                "enabled": draft.enabled,
                "revision": current.revision + 1,
                "updated_at": datetime.now(UTC),
            }
        )
        return self.repository.save(trigger)

    def delete(self, trigger_id: str) -> None:
        """删除定时触发。"""
        self.repository.delete(trigger_id)

    def references_workflow(self, workflow_id: str) -> bool:
        """判断是否有定时触发引用该流程模板。"""
        return any(item.workflow_id == workflow_id for item in self.repository.list())

    def references_workspace(self, workspace_id: str) -> bool:
        """判断是否有定时触发引用该工作区。"""
        return any(item.workspace_id == workspace_id for item in self.repository.list())

    def get_by_webhook_token(self, token: str) -> Trigger:
        """按 Webhook 令牌读取定时触发。"""
        for trigger in self.repository.list():
            if trigger.webhook_token and secrets.compare_digest(trigger.webhook_token, token):
                return trigger
        raise ConfigurationError("Webhook 地址无效", 404)

    def due(self, now: datetime | None = None) -> list[Trigger]:
        """返回已启用且到达下一次执行时间的触发。"""
        moment = now or datetime.now(UTC)
        due = []
        for trigger in self.repository.list():
            if not trigger.enabled:
                continue
            base = trigger.last_run_at or trigger.created_at
            if trigger.schedule_type == "cron":
                if not trigger.cron:
                    continue
                try:
                    next_run = cron_next(trigger.cron, base)
                except ValueError:
                    continue
                if moment >= next_run:
                    due.append(trigger)
                continue
            if moment >= base + timedelta(minutes=trigger.interval_minutes):
                due.append(trigger)
        return due

    def mark_ran(self, trigger_id: str, now: datetime | None = None) -> Trigger:
        """记录一次触发执行时间，避免同一周期重复启动。"""
        trigger = self.repository.get(trigger_id)
        updated = trigger.model_copy(update={"last_run_at": now or datetime.now(UTC)})
        return self.repository.save(updated)

    def _validate_refs(self, workspace_id: str, workflow_id: str) -> None:
        """确认工作区和流程模板都存在。"""
        self.workspaces.get(workspace_id)
        self.workflows.get(workflow_id)

    def _validate_schedule(self, draft: TriggerDraft) -> None:
        """校验 cron 排期可以解析并能在合理时间内命中。"""
        if draft.schedule_type != "cron":
            return
        try:
            validate_cron(draft.cron)
            cron_next(draft.cron, datetime.now(UTC))
        except ValueError as error:
            raise ConfigurationError(f"cron 表达式不合法：{error}", 422) from error
