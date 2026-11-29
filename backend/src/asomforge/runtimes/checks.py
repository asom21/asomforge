# 编排各类配置检查，控制超时、并发及结果保存。
import asyncio
from datetime import UTC, datetime
from pathlib import Path

import httpx

from asomforge.application.configurations import ConfigurationService
from asomforge.application.model_connections import ModelConnectionService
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

    async def run(self, resource: Resource) -> dict:
        if resource.kind in ("skills", "prompts"):
            raise ConfigurationError("该配置类型没有独立检查操作")
        if resource.kind == "models":
            return await ModelConnectionService(self).run_default(resource)
        cwd = Path(resource.config.get("cwd") or self.root).expanduser()
        if not cwd.is_absolute():
            cwd = self.root / cwd
        cwd = str(cwd.resolve())
        metadata = {
            "resource_id": resource.id,
            "revision": resource.revision,
            "cwd": cwd,
            "checked_at": datetime.now(UTC).isoformat(),
        }
        try:
            async with asyncio.timeout(self.timeout), self.slots:
                config = self.service.resolved(resource)
                if not Path(cwd).is_dir():
                    raise ConfigurationError("工作目录不存在或不是目录")
                self.service.validate(resource.kind, config)
                if resource.kind == "mcp":
                    result = await check_mcp(config, cwd, self.timeout)
        except (TimeoutError, httpx.TimeoutException):
            result = {
                "status": "failed",
                "code": "timeout",
                "message": "检查超时，已关闭本次连接与进程",
            }
        except FileNotFoundError:
            result = {
                "status": "failed",
                "code": "not_installed",
                "message": "未安装程序或命令路径不可用",
            }
        except ConfigurationError as error:
            result = {"status": "failed", "code": "configuration", "message": error.message}
        except Exception as error:
            # Transport and child-process exceptions may contain credentials or raw output.
            result = {
                "status": "failed",
                "code": "connection",
                "message": "连接或协议检查失败，请核对地址、传输类型和程序配置",
            }
            if any(
                isinstance(item, httpx.HTTPStatusError) and item.response.status_code in (401, 403)
                for item in exception_leaves(error)
            ):
                result = {
                    "status": "failed",
                    "code": "auth",
                    "message": "服务拒绝认证，请检查凭据与权限",
                }
        result.update(metadata)
        self.service.record_check(resource, result)
        return result
