# 编排模型发现、草稿凭据解析和指定保存版本的单模型测试。
# @author tianjun
from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING

from pydantic import ValidationError

from asomforge.configuration.checks.contracts import (
    CheckOutcome,
    CheckResult,
    ModelCheckDetails,
)
from asomforge.configuration.errors import ConfigurationError, validation_message
from asomforge.configuration.models.contracts import (
    ModelConfig,
    ModelConnectionFailure,
    ModelDiscoverRequest,
    ModelEntry,
    ModelProbeRequest,
    SavedModelProbeRequest,
)
from asomforge.configuration.ports import ModelProbe

if TYPE_CHECKING:
    from asomforge.configuration.resources.contracts import Resource
    from asomforge.configuration.resources.service import ConfigurationService


class ModelConnectionService:
    """编排模型发现、草稿解析和保存版本测试。"""

    def __init__(
        self,
        service: ConfigurationService,
        probe: ModelProbe,
        root: Path,
        timeout: float,
        slots: asyncio.Semaphore,
    ):
        """注入资源服务、模型探针、超时与共享并发槽位。"""
        self.service = service
        self.probe = probe
        self.root = root
        self.timeout = timeout
        self.slots = slots

    def draft_config(self, request: ModelDiscoverRequest) -> ModelConfig:
        """解析草稿配置，并按需回填已保存的 API Key。"""
        config = request.config.model_copy(deep=True)
        if request.resource_id is not None:
            with self.service.repository.transaction():
                resource = self.service.repository.get("models", request.resource_id)
                if resource.kind != "models":
                    raise ConfigurationError("引用资源不是模型连接", 404)
                if resource.revision != request.revision:
                    raise ConfigurationError("连接已被修改，请刷新后再使用已保存凭据", 409)
                if not config.api_key and not request.clear_api_key:
                    config.api_key = self.service.resolved(resource).get("api_key", "")
        if request.clear_api_key:
            config.api_key = ""
        return config

    def select(
        self, config: ModelConfig, model_id: str | None, reasoning_effort: str | None
    ) -> ModelEntry:
        """选择待测模型并校验文本与推理档位。"""
        selected = (model_id if model_id is not None else config.default_model_id).strip()
        model = next((item for item in config.models if item.id == selected), None)
        if model is None:
            raise ConfigurationError("请先在模型目录中添加并选择要测试的模型")
        if "text" not in model.input_modalities:
            raise ConfigurationError("本次文本测试要求模型声明 text 输入")
        if reasoning_effort is not None:
            if config.protocol == "anthropic-messages":
                raise ConfigurationError("Anthropic 协议暂不支持推理档位参数")
            if (
                not isinstance(model.reasoning_efforts, dict)
                or reasoning_effort not in model.reasoning_efforts
            ):
                raise ConfigurationError("所选推理档位未在该模型中声明")
        return model

    def draft(self, request: ModelProbeRequest) -> tuple:
        """准备未保存连接的测试参数。"""
        config = self.draft_config(request)
        model = self.select(config, request.model_id, request.reasoning_effort)
        return config, model, request.reasoning_effort, None

    def saved(self, resource_id: str, request: SavedModelProbeRequest) -> tuple:
        """读取保存版本并准备测试参数。"""
        with self.service.repository.transaction():
            resource = self.service.repository.get("models", resource_id)
            if resource.kind != "models":
                raise ConfigurationError("资源不是模型连接", 404)
            if resource.revision != request.revision:
                raise ConfigurationError("连接已被修改，请刷新后再测试", 409)
            config = ModelConfig.model_validate(self.service.resolved(resource))
            model = self.select(config, request.model_id, request.reasoning_effort)
        return config, model, request.reasoning_effort, resource

    async def discover(self, request: ModelDiscoverRequest) -> list[ModelEntry]:
        """调用模型探针读取目录，并转换超时或失败。"""
        config = self.draft_config(request)
        try:
            async with asyncio.timeout(self.timeout), self.slots:
                return await self.probe.discover(config, self.timeout)
        except TimeoutError as error:
            raise ConfigurationError("模型发现超时，已关闭本次连接", 504) from error
        except ModelConnectionFailure as error:
            raise ConfigurationError(
                error.message, 504 if error.code == "timeout" else 502
            ) from error

    async def run(
        self,
        config: ModelConfig,
        model: ModelEntry,
        reasoning_effort: str | None,
        resource: Resource | None,
    ) -> CheckResult:
        """执行文本测试，记录延迟并按版本登记结果。"""
        started = monotonic()
        try:
            async with asyncio.timeout(self.timeout), self.slots:
                outcome = await self.probe.generate(config, model, reasoning_effort, self.timeout)
        except TimeoutError:
            outcome = CheckOutcome(
                status="failed",
                code="timeout",
                message="模型测试超时（包含排队），已关闭本次连接",
            )
        except ModelConnectionFailure as error:
            outcome = error.result()
        outcome = CheckOutcome.model_validate(outcome)
        details = ModelCheckDetails(
            **outcome.details.model_dump(),
            model_id=model.id,
            latency_ms=round((monotonic() - started) * 1000),
            persisted=resource is not None,
            model_name=model.name or None,
            reasoning_effort=reasoning_effort,
        )
        result = CheckResult(
            status=outcome.status,
            code=outcome.code,
            message=outcome.message,
            resource_id=resource.id if resource else "",
            revision=resource.revision if resource else 0,
            cwd=str(self.root.resolve()),
            checked_at=datetime.now(UTC),
            details=details,
        )
        result.model_dump_json(exclude_unset=True)
        if resource is not None:
            # 网络操作先结束，再进入当前版本的事务登记。
            details.persisted = self.service.record_check(resource, result)
            result.details.persisted = details.persisted
        return result

    async def run_default(self, resource: Resource) -> CheckResult:
        """测试默认模型，配置错误转为失败结果。"""
        try:
            config = ModelConfig.model_validate(self.service.resolved(resource))
            model = self.select(config, None, None)
        except (ConfigurationError, ValidationError) as error:
            message = (
                error.message
                if isinstance(error, ConfigurationError)
                else validation_message(error)
            )
            return CheckResult(
                status="failed",
                code="configuration",
                message=message,
                resource_id=resource.id,
                revision=resource.revision,
                cwd=str(self.root.resolve()),
                checked_at=datetime.now(UTC),
                details=ModelCheckDetails(
                    model_id=resource.config.get("default_model_id", ""),
                    latency_ms=0,
                    persisted=False,
                ),
            )
        return await self.run(config, model, None, resource)
