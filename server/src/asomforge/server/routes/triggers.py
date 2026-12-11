# 提供项目定时触发的查询、创建、编辑、删除和 Webhook 入口。
# @author tianjun
from fastapi import APIRouter

from asomforge.configuration.errors import ConfigurationError
from asomforge.runner.contracts import Run
from asomforge.runner.engine import RunEngine
from asomforge.trigger.contracts import Trigger, TriggerDraft
from asomforge.trigger.scheduler import start_trigger
from asomforge.trigger.service import TriggerService


def trigger_router(service: TriggerService, engine: RunEngine) -> APIRouter:
    """创建定时触发路由。"""
    router = APIRouter(prefix="/api/triggers", tags=["triggers"])

    @router.get("", response_model=list[Trigger])
    def list_triggers(workspace_id: str | None = None):
        """按工作区列出定时触发。"""
        return service.list(workspace_id)

    @router.post("", response_model=Trigger, status_code=201)
    def create_trigger(draft: TriggerDraft):
        """创建定时触发。"""
        return service.create(draft)

    @router.get("/{trigger_id}", response_model=Trigger)
    def get_trigger(trigger_id: str):
        """读取单个定时触发。"""
        return service.get(trigger_id)

    @router.put("/{trigger_id}", response_model=Trigger)
    def update_trigger(trigger_id: str, draft: TriggerDraft):
        """校验 revision 后更新定时触发。"""
        return service.update(trigger_id, draft)

    @router.delete("/{trigger_id}", status_code=204)
    def delete_trigger(trigger_id: str):
        """删除定时触发。"""
        service.delete(trigger_id)

    @router.post("/hooks/{token}", response_model=Run, status_code=201)
    async def fire_webhook(token: str):
        """按触发配置立即启动一次普通 Run，供本机脚本调用。"""
        trigger = service.get_by_webhook_token(token)
        if not trigger.enabled:
            raise ConfigurationError("定时触发已停用", 409)
        return await start_trigger(engine, trigger)

    return router
