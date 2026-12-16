# 提供工作区的查询、创建、编辑和删除接口。
# @author tianjun
from fastapi import APIRouter

from asomforge.configuration.errors import ConfigurationError
from asomforge.organization.service import InstanceService
from asomforge.runner.store import RunStore
from asomforge.workspace.contracts import DEFAULT_WORKSPACE_ID, Workspace, WorkspaceDraft
from asomforge.workspace.service import WorkspaceService


def workspace_router(
    service: WorkspaceService, runs: RunStore, instances: InstanceService
) -> APIRouter:
    """创建工作区路由。"""
    router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])

    @router.get("", response_model=list[Workspace])
    def list_workspaces():
        """列出全部工作区，默认工作区排在最前。"""
        return service.list()

    @router.post("", response_model=Workspace, status_code=201)
    def create_workspace(draft: WorkspaceDraft):
        """登记一个新的项目工作区。"""
        return service.create(draft)

    @router.get("/{workspace_id}", response_model=Workspace)
    def get_workspace(workspace_id: str):
        """读取单个工作区。"""
        return service.get(workspace_id)

    @router.put("/{workspace_id}", response_model=Workspace)
    def update_workspace(workspace_id: str, draft: WorkspaceDraft):
        """校验 revision 后更新工作区。"""
        return service.update(workspace_id, draft)

    @router.delete("/{workspace_id}", status_code=204)
    async def delete_workspace(workspace_id: str):
        """删除没有组织实例、运行记录和对话的项目工作区。"""
        if workspace_id == DEFAULT_WORKSPACE_ID:
            raise ConfigurationError("默认工作区不能删除", 409)
        if instances.references_workspace(workspace_id):
            raise ConfigurationError("工作区仍有组织实例，不能删除", 409)
        if await runs.has_runs_in_workspace(workspace_id):
            raise ConfigurationError("工作区仍有运行记录，不能删除", 409)
        if await runs.has_chat_conversations_in_workspace(workspace_id):
            raise ConfigurationError("工作区仍有对话记录，不能删除", 409)
        service.delete(workspace_id)

    return router
