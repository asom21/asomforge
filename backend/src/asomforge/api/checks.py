# 提供类型化检查事件流，在内部错误或断开时安全反馈并清理任务。
# @author tianjun
import asyncio
import logging
import traceback
from collections.abc import Awaitable, Callable

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from asomforge.api.configurations import require_kind
from asomforge.configuration.checks.contracts import CheckResult, CheckRunningEvent
from asomforge.configuration.checks.service import CheckService
from asomforge.configuration.platforms.contracts import PlatformTestResult

logger = logging.getLogger(__name__)


def _log_internal_error(error: Exception) -> None:
    """记录内部异常类型与代码位置，不输出敏感内容。"""
    # 不记录异常原文、源码行、输入或局部变量。
    locations = " > ".join(
        f"{frame.name}:{frame.lineno}" for frame in traceback.extract_tb(error.__traceback__)
    )
    logger.error("检查内部错误 %s，位置 %s", type(error).__name__, locations)


def event_response(result_type: type[CheckResult] | type[PlatformTestResult]) -> dict:
    """声明 SSE 终态结果的 OpenAPI 响应结构。"""
    return {
        200: {
            "description": "SSE data 帧中的 JSON 为进行中事件或单个最终结果。",
            "content": {
                "text/event-stream": {
                    "schema": {
                        "anyOf": [
                            {"$ref": "#/components/schemas/CheckRunningEvent"},
                            {"$ref": f"#/components/schemas/{result_type.__name__}"},
                        ]
                    }
                }
            },
        }
    }


def check_stream[Terminal: (CheckResult, PlatformTestResult)](
    request: Request,
    run: Callable[[], Awaitable[Terminal]],
    result_type: type[Terminal],
    on_error: Callable[[], Terminal],
) -> StreamingResponse:
    """在后台执行检查，输出进行中与终态事件。"""

    async def events():
        """读取任务结果，处理断开、异常和清理。"""
        task = asyncio.create_task(run())
        try:
            yield "data: " + CheckRunningEvent().model_dump_json() + "\n\n"
            while not task.done():
                if await request.is_disconnected():
                    return
                await asyncio.wait({task}, timeout=0.2)
            try:
                result = result_type.model_validate(await task)
                # MCP 失败在 SSE 中省略缺失详情，但已保存结果仍保留字段。
                exclude = (
                    {"details"}
                    if isinstance(result, CheckResult) and "details" not in result.model_fields_set
                    else None
                )
                payload = result.model_dump_json(exclude=exclude)
            except Exception as error:
                _log_internal_error(error)
                payload = result_type.model_validate(on_error()).model_dump_json()
            yield "data: " + payload + "\n\n"
        finally:
            with anyio.CancelScope(shield=True):
                if not task.done():
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
                    except Exception as error:
                        _log_internal_error(error)
                elif not task.cancelled():
                    task.exception()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def check_router(checks: CheckService) -> APIRouter:
    """创建 MCP 与模型的检查事件路由。"""
    router = APIRouter(prefix="/api/configurations")

    @router.post(
        "/{kind}/{resource_id}/check",
        response_class=StreamingResponse,
        response_model=CheckRunningEvent | CheckResult,
        responses=event_response(CheckResult),
    )
    async def check(kind: str, resource_id: str, request: Request):
        """校验类型并启动单次检查事件流。"""
        kind = require_kind(kind)
        if kind not in ("mcp", "models"):
            raise HTTPException(422, "该配置类型没有独立检查操作")
        resource = checks.service.repository.get(kind, resource_id)
        return check_stream(
            request,
            lambda: checks.run(resource),
            CheckResult,
            lambda: CheckResult.internal_error(resource.id, resource.revision, str(checks.root)),
        )

    return router
