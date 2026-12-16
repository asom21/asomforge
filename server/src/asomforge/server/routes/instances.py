# 提供工作区组织实例的查询、安装、升级和删除接口。
# @author tianjun
from fastapi import APIRouter

from asomforge.organization.contracts import (
    InstanceDraft,
    InstanceUpgrade,
    OrganizationInstance,
)
from asomforge.organization.service import InstanceService


def instance_router(service: InstanceService) -> APIRouter:
    """创建组织实例路由。"""
    router = APIRouter(prefix="/api/instances", tags=["instances"])

    @router.get("", response_model=list[OrganizationInstance])
    def list_instances(workspace_id: str | None = None):
        """按工作区列出组织实例。"""
        return service.list(workspace_id)

    @router.post("", response_model=OrganizationInstance, status_code=201)
    async def create_instance(draft: InstanceDraft):
        """在工作区安装组织模板并创建固定工作树。"""
        return await service.create(draft)

    @router.get("/{instance_id}", response_model=OrganizationInstance)
    def get_instance(instance_id: str):
        """读取单个组织实例。"""
        return service.get(instance_id)

    @router.post("/{instance_id}/upgrade", response_model=OrganizationInstance)
    async def upgrade_instance(instance_id: str, request: InstanceUpgrade):
        """在实例空闲时显式升级到指定的组织版本。"""
        return await service.upgrade(instance_id, request.organization_revision)

    @router.delete("/{instance_id}", status_code=204)
    async def delete_instance(instance_id: str, force: bool = False):
        """删除空闲的组织实例，必要时确认丢弃工作树修改。"""
        await service.delete(instance_id, force=force)

    return router
