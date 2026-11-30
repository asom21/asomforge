# 编排 MCP 与模型检查，控制超时、并发并登记类型化结果。
# @author tianjun
from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import anyio
import httpx
from mcp.shared.exceptions import McpError

from asomforge.configuration.checks.contracts import CheckOutcome, CheckResult
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.ports import McpProbe

if TYPE_CHECKING:
    from asomforge.configuration.models.service import ModelConnectionService
    from asomforge.configuration.resources.contracts import Resource
    from asomforge.configuration.resources.service import ConfigurationService


def exception_leaves(error: BaseException):
    """递归展开异常组，逐个返回底层异常。"""
    if isinstance(error, BaseExceptionGroup):
        for child in error.exceptions:
            yield from exception_leaves(child)
    else:
        yield error


class CheckService:
    """编排 MCP 与模型检查，控制并发并登记结果。"""

    def __init__(
        self,
        service: ConfigurationService,
        models: ModelConnectionService,
        mcp_probe: McpProbe,
        root: Path,
        timeout: float,
        slots: asyncio.Semaphore,
    ):
        """注入资源服务、模型服务、探针和共享并发槽位。"""
        self.service = service
        self.models = models
        self.mcp_probe = mcp_probe
        self.root = root
        self.timeout = timeout
        self.slots = slots

    async def run(self, resource: Resource) -> CheckResult:
        """按资源类型执行检查，超时或配置错误转为失败结果。"""
        if resource.kind == "models":
            return await self.models.run_default(resource)
        if resource.kind != "mcp":
            raise ConfigurationError("该配置类型没有独立检查操作")
        cwd = Path(resource.config.get("cwd") or self.root).expanduser()
        if not cwd.is_absolute():
            cwd = self.root / cwd
        cwd = str(cwd.resolve())
        checked_at = datetime.now(UTC)
        try:
            async with asyncio.timeout(self.timeout), self.slots:
                config = self.service.resolved(resource)
                if not Path(cwd).is_dir():
                    raise ConfigurationError("工作目录不存在或不是目录")
                self.service.validate(resource.kind, config)
                outcome = await self._mcp_outcome(config, cwd)
        except (TimeoutError, httpx.TimeoutException):
            outcome = CheckOutcome(
                status="failed", code="timeout", message="检查超时，已关闭本次连接与进程"
            )
        except ConfigurationError as error:
            outcome = CheckOutcome(status="failed", code="configuration", message=error.message)
        outcome = CheckOutcome.model_validate(outcome)
        result = CheckResult(
            **outcome.model_dump(exclude_unset=True),
            resource_id=resource.id,
            revision=resource.revision,
            cwd=cwd,
            checked_at=checked_at,
        )
        result.model_dump_json(exclude_unset=True)
        self.service.record_check(resource, result)
        return result

    async def _mcp_outcome(self, config: dict, cwd: str) -> CheckOutcome:
        """调用 MCP 探针，并把连接类异常映射为检查结论。"""
        # 只有运行时适配器的错误才描述远端连接或可执行程序。
        try:
            return await self.mcp_probe.check(config, cwd, self.timeout)
        except (TimeoutError, httpx.TimeoutException):
            raise
        except FileNotFoundError:
            return CheckOutcome(
                status="failed", code="not_installed", message="未安装程序或命令路径不可用"
            )
        except Exception as error:
            leaves = list(exception_leaves(error))
            expected_errors = (
                httpx.HTTPError,
                OSError,
                McpError,
                anyio.EndOfStream,
                anyio.BrokenResourceError,
                anyio.ClosedResourceError,
            )
            if not all(isinstance(item, expected_errors) for item in leaves):
                raise
            if any(
                isinstance(item, httpx.HTTPStatusError) and item.response.status_code in (401, 403)
                for item in leaves
            ):
                return CheckOutcome(
                    status="failed", code="auth", message="服务拒绝认证，请检查凭据与权限"
                )
            return CheckOutcome(
                status="failed",
                code="connection",
                message="连接或协议检查失败，请核对地址、传输类型和程序配置",
            )
