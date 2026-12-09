# 提供配置增删改查、启用切换和 Skill 文件列表接口。
# @author tianjun
from fastapi import APIRouter, HTTPException

from asomforge.configuration.resources.contracts import (
    KINDS,
    Draft,
    EnabledChange,
    Kind,
    Resource,
)
from asomforge.configuration.resources.service import ConfigurationService


def require_kind(value: str) -> Kind:
    """校验配置分类，未开放的类型返回 404。"""
    if value not in KINDS:
        raise HTTPException(404, "该配置类型暂未开放")
    return value


def resource_router(service: ConfigurationService) -> APIRouter:
    """创建配置资源的增删改查路由。"""
    router = APIRouter(prefix="/api/configurations", tags=["configurations"])
    repository = service.repository

    @router.get("/{kind}", response_model=list[Resource])
    def list_resources(kind: str):
        """按类型列出已保存的配置资源。"""
        return repository.list(require_kind(kind))

    @router.post("/{kind}", response_model=Resource, status_code=201)
    def create_resource(kind: str, draft: Draft):
        """校验并保存新配置，返回保存后的资源。"""
        return service.save(require_kind(kind), draft)

    @router.get("/{kind}/{resource_id}", response_model=Resource)
    def get_resource(kind: str, resource_id: str):
        """按 ID 读取单个配置资源。"""
        return repository.get(require_kind(kind), resource_id)

    @router.put("/{kind}/{resource_id}", response_model=Resource)
    def update_resource(kind: str, resource_id: str, draft: Draft):
        """校验 revision 后更新已有配置。"""
        return service.save(require_kind(kind), draft, resource_id)

    @router.patch("/{kind}/{resource_id}", response_model=Resource)
    def set_enabled(kind: str, resource_id: str, change: EnabledChange):
        """按 revision 切换资源启用状态。"""
        return service.set_enabled(require_kind(kind), resource_id, change)

    @router.delete("/{kind}/{resource_id}", status_code=204)
    def delete_resource(kind: str, resource_id: str):
        """删除配置资源及其 Skill 文件。"""
        service.delete(require_kind(kind), resource_id)

    @router.get("/skills/{resource_id}/files")
    def skill_files(resource_id: str):
        """列出 Skill 包内的配套文件与大小。"""
        return [
            {"path": path, "size": len(content)}
            for path, content in repository.asset_files(resource_id).items()
        ]

    return router
