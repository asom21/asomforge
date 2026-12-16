# 提供定时任务的查询、创建、编辑、删除和 Webhook 入口。
# @author tianjun
from fastapi import APIRouter

from asomforge.configuration.errors import ConfigurationError
from asomforge.runner.contracts import Run
from asomforge.runner.engine import RunEngine
from asomforge.schedule.contracts import ScheduledTask, ScheduledTaskDraft
from asomforge.schedule.scheduler import start_task
from asomforge.schedule.service import ScheduleService


def schedule_router(service: ScheduleService, engine: RunEngine) -> APIRouter:
    """创建定时任务路由。"""
    router = APIRouter(prefix="/api/schedules", tags=["schedules"])

    @router.get("", response_model=list[ScheduledTask])
    def list_schedules(workspace_id: str | None = None):
        """按工作区列出定时任务。"""
        return service.list(workspace_id)

    @router.post("", response_model=ScheduledTask, status_code=201)
    def create_schedule(draft: ScheduledTaskDraft):
        """创建绑定组织实例的定时任务。"""
        return service.create(draft)

    @router.get("/{task_id}", response_model=ScheduledTask)
    def get_schedule(task_id: str):
        """读取单个定时任务。"""
        return service.get(task_id)

    @router.put("/{task_id}", response_model=ScheduledTask)
    def update_schedule(task_id: str, draft: ScheduledTaskDraft):
        """校验 revision 后更新定时任务。"""
        return service.update(task_id, draft)

    @router.delete("/{task_id}", status_code=204)
    def delete_schedule(task_id: str):
        """删除定时任务。"""
        service.delete(task_id)

    @router.post("/hooks/{token}", response_model=Run, status_code=201)
    async def fire_webhook(token: str):
        """按定时任务配置立即启动一次普通 Run，实例忙碌时拒绝。"""
        task = service.get_by_webhook_token(token)
        if not task.enabled:
            raise ConfigurationError("定时任务已停用", 409)
        return await start_task(engine, task)

    return router
