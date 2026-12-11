# 汇总需要用户处理的运行事项并补充工作区名称。
# @author tianjun
from fastapi import APIRouter

from asomforge.runner.contracts import InboxItem
from asomforge.runner.store import RunStore
from asomforge.workspace.service import WorkspaceService


def inbox_router(store: RunStore, workspaces: WorkspaceService) -> APIRouter:
    """创建收件箱路由。"""
    router = APIRouter(prefix="/api", tags=["inbox"])

    @router.get("/inbox", response_model=list[InboxItem])
    async def list_inbox(workspace_id: str | None = None):
        """列出待回答、待确认和失败的运行事项。"""
        names = {workspace.id: workspace.name for workspace in workspaces.list()}
        items = await store.list_inbox(workspace_id)
        return [
            item.model_copy(update={"workspace_name": names.get(item.workspace_id, "")})
            for item in items
        ]

    return router
