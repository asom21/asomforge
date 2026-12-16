# 提供组织模板的查询、创建、编辑和删除接口。
# @author tianjun
from fastapi import APIRouter

from asomforge.configuration.errors import ConfigurationError
from asomforge.organization.contracts import Organization, OrganizationDraft
from asomforge.organization.service import InstanceService, OrganizationService


def organization_router(service: OrganizationService, instances: InstanceService) -> APIRouter:
    """创建组织模板路由。"""
    router = APIRouter(prefix="/api/organizations", tags=["organizations"])

    @router.get("", response_model=list[Organization])
    def list_organizations():
        """列出全部组织模板。"""
        return service.list()

    @router.post("", response_model=Organization, status_code=201)
    def create_organization(draft: OrganizationDraft):
        """创建并保存新的组织模板。"""
        return service.create(draft)

    @router.get("/{organization_id}", response_model=Organization)
    def get_organization(organization_id: str):
        """读取单个组织模板。"""
        return service.get(organization_id)

    @router.put("/{organization_id}", response_model=Organization)
    def update_organization(organization_id: str, draft: OrganizationDraft):
        """校验 revision 后保存组织模板。"""
        return service.update(organization_id, draft)

    @router.delete("/{organization_id}", status_code=204)
    def delete_organization(organization_id: str):
        """删除没有被组织实例引用的组织模板。"""
        if instances.references_organization(organization_id):
            raise ConfigurationError("存在引用该组织的实例，不能删除", 409)
        service.delete(organization_id)

    return router
