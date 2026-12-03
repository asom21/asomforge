# 提供 Workflow 的增删改查和运行列表接口。
# @author tianjun
from fastapi import APIRouter

from asomforge.configuration.errors import ConfigurationError
from asomforge.execution.contracts import RunSummary
from asomforge.execution.store import RunStore
from asomforge.workflow.contracts import Workflow, WorkflowDraft
from asomforge.workflow.service import WorkflowService


def workflow_router(service: WorkflowService, runs: RunStore) -> APIRouter:
    """创建 Workflow 路由。"""
    router = APIRouter(prefix="/api/workflows", tags=["workflows"])

    @router.get("", response_model=list[Workflow])
    def list_workflows():
        """列出全部 Workflow。"""
        return service.list()

    @router.post("", response_model=Workflow, status_code=201)
    def create_workflow(draft: WorkflowDraft):
        """创建并保存新的 Workflow。"""
        return service.create(draft)

    @router.get("/{workflow_id}", response_model=Workflow)
    def get_workflow(workflow_id: str):
        """读取单个 Workflow。"""
        return service.get(workflow_id)

    @router.put("/{workflow_id}", response_model=Workflow)
    async def update_workflow(workflow_id: str, draft: WorkflowDraft):
        """校验 revision 后保存 Workflow，活动运行期间拒绝修改。"""
        if await runs.has_active_runs(workflow_id):
            raise ConfigurationError("存在运行中或等待回答的任务，流程定义已锁定", 409)
        return service.update(workflow_id, draft)

    @router.delete("/{workflow_id}", status_code=204)
    async def delete_workflow(workflow_id: str):
        """删除没有活动 Run 的 Workflow。"""
        if await runs.has_active_runs(workflow_id):
            raise ConfigurationError("存在运行中或等待回答的 Run，不能删除 Workflow", 409)
        service.delete(workflow_id)

    @router.get("/{workflow_id}/runs", response_model=list[RunSummary])
    async def list_workflow_runs(workflow_id: str):
        """列出某个 Workflow 的运行摘要。"""
        service.get(workflow_id)
        return await runs.list_runs(workflow_id)

    return router
