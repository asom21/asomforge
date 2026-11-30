# 编排 MCP 与模型检查，控制超时、并发并登记类型化结果。
import asyncio
from datetime import UTC, datetime
from pathlib import Path

import anyio
import httpx
from mcp.shared.exceptions import McpError

from asomforge.application.configurations import ConfigurationService
from asomforge.application.model_connections import ModelConnectionService
from asomforge.domain.checks import CheckOutcome, CheckResult
from asomforge.domain.configurations import ConfigurationError, Resource
from asomforge.runtimes.mcp import check_mcp


def exception_leaves(error: BaseException):
    if isinstance(error, BaseExceptionGroup):
        for child in error.exceptions:
            yield from exception_leaves(child)
    else:
        yield error


class CheckService:
    def __init__(self, service: ConfigurationService, root: Path, timeout: float, concurrency: int):
        if timeout <= 0 or concurrency <= 0:
            raise ValueError("检查超时和并发上限必须为正数")
        self.service = service
        self.root = root
        self.timeout = timeout
        self.slots = asyncio.Semaphore(concurrency)

    async def run(self, resource: Resource) -> CheckResult:
        if resource.kind == "models":
            return await ModelConnectionService(self).run_default(resource)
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
        # Only errors from the runtime adapter describe the remote connection or executable.
        try:
            return await check_mcp(config, cwd, self.timeout)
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
