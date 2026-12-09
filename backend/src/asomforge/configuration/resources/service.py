# 保存 Skill 与 Prompt 配置、切换启用状态并处理 revision 冲突。
# @author tianjun
from datetime import UTC, datetime
from uuid import uuid4

from pydantic import ValidationError

from asomforge.configuration.errors import ConfigurationError, validation_message
from asomforge.configuration.ports import ConfigurationRepository
from asomforge.configuration.resources.contracts import (
    CONFIG_MODELS,
    Draft,
    EnabledChange,
    Kind,
    Resource,
)


class ConfigurationService:
    """保存资源、切换启用状态并校验 Skill 与 Prompt。"""

    def __init__(self, repository: ConfigurationRepository):
        """注入配置仓储。"""
        self.repository = repository

    def validate(self, kind: Kind, config: dict) -> dict:
        """按资源类型校验配置并返回规范化结果。"""
        model = CONFIG_MODELS.get(kind)
        if model is None:
            raise ConfigurationError("该配置类型不支持保存")
        try:
            return model.model_validate(config).model_dump(mode="json")
        except ValidationError as error:
            raise ConfigurationError(validation_message(error)) from error

    def save(
        self,
        kind: Kind,
        draft: Draft,
        resource_id: str | None = None,
        assets: dict[str, bytes] | None = None,
    ) -> Resource:
        """校验 revision 后原子保存资源。"""
        config = self.validate(kind, draft.config)
        name = draft.name.strip()
        description = draft.description
        if kind == "skills":
            name = config["skill_name"]
            description = config["skill_description"]
        if not name:
            raise ConfigurationError("名称不能为空")
        with self.repository.transaction():
            previous = self.repository.get(kind, resource_id) if resource_id else None
            if previous and draft.revision != previous.revision:
                raise ConfigurationError("配置已被修改，请刷新后再保存", 409)
            enabled = previous.enabled if previous else True
            if draft.enabled is not None:
                enabled = draft.enabled
            resource = Resource(
                id=resource_id or str(uuid4()),
                kind=kind,
                name=name,
                description=description,
                enabled=enabled,
                config=config,
                revision=previous.revision + 1 if previous else 1,
                created_at=previous.created_at if previous else datetime.now(UTC),
            )
            self.repository.put(resource, assets)
            return resource

    def set_enabled(self, kind: Kind, resource_id: str, change: EnabledChange) -> Resource:
        """在校验版本后切换启用状态。"""
        with self.repository.transaction():
            resource = self.repository.get(kind, resource_id)
            if change.revision != resource.revision:
                raise ConfigurationError("配置已被修改，请刷新后再操作", 409)
            if resource.enabled == change.enabled:
                return resource
            updated = resource.model_copy(
                update={
                    "enabled": change.enabled,
                    "revision": resource.revision + 1,
                    "updated_at": datetime.now(UTC),
                }
            )
            self.repository.put(updated)
            return updated

    def delete(self, kind: Kind, resource_id: str) -> None:
        """删除配置资源及其 Skill 目录。"""
        with self.repository.transaction():
            self.repository.get(kind, resource_id)
            self.repository.delete(kind, resource_id)
