# 保存配置、隔离凭据、切换启用状态并登记检查结果。
# @author tianjun
from copy import deepcopy
from datetime import UTC, datetime
from uuid import uuid4

from pydantic import ValidationError

from asomforge.configuration.checks.contracts import CheckResult, ModelCheckDetails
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
    """保存资源、隔离凭据、切换启用并登记检查结果。"""

    def __init__(self, repository: ConfigurationRepository):
        """注入配置仓储。"""
        self.repository = repository

    def validate(self, kind: Kind, config: dict) -> dict:
        """按资源类型校验配置并返回规范化结果。"""
        model = CONFIG_MODELS.get(kind)
        if model is None:
            raise ConfigurationError("该配置类型不支持保存或测试")
        try:
            validated = model.model_validate(config).model_dump(mode="json")
            if kind == "models" and not validated["models"]:
                raise ConfigurationError("请至少添加一个模型后再保存或测试")
            return validated
        except ValidationError as error:
            raise ConfigurationError(validation_message(error)) from error

    def save(
        self,
        kind: Kind,
        draft: Draft,
        resource_id: str | None = None,
        assets: dict[str, bytes] | None = None,
    ) -> Resource:
        """校验 revision、写入凭据并原子保存资源。"""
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
            values = self.repository.read_secrets()
            original_values = dict(values)
            previous_refs = previous.secret_refs if previous else {}
            refs = {}
            candidates = {}
            if kind == "models":
                candidates["api_key"] = config.pop("api_key", "")
                config["api_key"] = ""
            if kind in ("mcp", "platforms"):
                for group in ("env", "headers"):
                    for key, value in config.get(group, {}).items():
                        candidates[f"{group}.{key}"] = value
                        config[group][key] = ""
            for field, value in candidates.items():
                if field in draft.clear_secrets:
                    continue
                if not value and field in previous_refs:
                    refs[field] = previous_refs[field]
                elif value or field != "api_key":
                    reference = str(uuid4())
                    values[reference] = value
                    refs[field] = reference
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
                secret_refs=refs,
                revision=previous.revision + 1 if previous else 1,
                created_at=previous.created_at if previous else datetime.now(UTC),
            )
            # 新引用先写入，资源保存失败时旧凭据仍然有效。
            self.repository.write_secrets(values)
            try:
                self.repository.put(resource, assets)
            except Exception:
                self.repository.write_secrets(original_values)
                raise
            for unused in set(previous_refs.values()) - set(refs.values()):
                values.pop(unused, None)
            self.repository.write_secrets(values)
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
                    "last_check": None,
                    "model_checks": {},
                }
            )
            self.repository.put(updated)
            return updated

    def delete(self, kind: Kind, resource_id: str) -> None:
        """删除资源及其关联的私密值。"""
        with self.repository.transaction():
            resource = self.repository.get(kind, resource_id)
            self.repository.delete(kind, resource_id)
            values = self.repository.read_secrets()
            for reference in resource.secret_refs.values():
                values.pop(reference, None)
            self.repository.write_secrets(values)

    def resolved(self, resource: Resource) -> dict:
        """把私密引用解析为实际配置值。"""
        config = deepcopy(resource.config)
        values = self.repository.read_secrets()
        for field, reference in resource.secret_refs.items():
            if reference not in values:
                raise ConfigurationError("配置引用的本机凭据不存在，请重新填写")
            if "." in field:
                group, key = field.split(".", 1)
                config.setdefault(group, {})[key] = values[reference]
            else:
                config[field] = values[reference]
        return config

    def record_check(self, resource: Resource, result: CheckResult) -> bool:
        """仅在资源版本仍匹配时登记检查结果。"""
        check = CheckResult.model_validate(result)
        if check.code == "internal_error":
            return False
        with self.repository.transaction():
            try:
                current = self.repository.get(resource.kind, resource.id)
            except ConfigurationError as error:
                if error.status == 404:
                    return False
                raise
            if current.revision != resource.revision:
                return False
            current.last_check = check
            if resource.kind == "models" and isinstance(check.details, ModelCheckDetails):
                current.model_checks[check.details.model_id] = check
            self.repository.put(current)
            return True
