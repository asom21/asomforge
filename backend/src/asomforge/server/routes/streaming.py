# 把平台试运行包装为可断开的 SSE 事件流。
# @author tianjun
import asyncio
import logging
import traceback
from collections.abc import Awaitable, Callable
from typing import Literal

import anyio
from fastapi import Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from asomforge.configuration.platforms.contracts import PlatformTestResult

logger = logging.getLogger(__name__)
INTERNAL_ERROR_MESSAGE = "试运行未完成，服务内部发生错误，请重试或查看本地诊断日志"


class RunningEvent(BaseModel):
    """试运行进行中的 SSE 事件。"""

    status: Literal["running"] = "running"
    message: str = "正在启动隔离试运行…"


def _log_internal_error(error: Exception) -> None:
    """记录内部异常类型与代码位置，不输出敏感内容。"""
    locations = " > ".join(
        f"{frame.name}:{frame.lineno}" for frame in traceback.extract_tb(error.__traceback__)
    )
    logger.error("试运行内部错误 %s，位置 %s", type(error).__name__, locations)


def event_response() -> dict:
    """声明 SSE 终态结果的 OpenAPI 响应结构。"""
    return {
        200: {
            "description": "SSE data 帧中的 JSON 为进行中事件或最终结果。",
            "content": {
                "text/event-stream": {
                    "schema": {
                        "anyOf": [
                            {"$ref": "#/components/schemas/RunningEvent"},
                            {"$ref": "#/components/schemas/PlatformTestResult"},
                        ]
                    }
                }
            },
        }
    }


def check_stream(
    request: Request,
    run: Callable[[], Awaitable[PlatformTestResult]],
    on_error: Callable[[], PlatformTestResult],
) -> StreamingResponse:
    """在后台执行试运行，输出进行中与终态事件。"""

    async def events():
        """读取任务结果，处理断开、异常和清理。"""
        task = asyncio.create_task(run())
        try:
            yield "data: " + RunningEvent().model_dump_json() + "\n\n"
            while not task.done():
                if await request.is_disconnected():
                    return
                await asyncio.wait({task}, timeout=0.2)
            try:
                payload = PlatformTestResult.model_validate(await task).model_dump_json()
            except Exception as error:
                _log_internal_error(error)
                payload = on_error().model_dump_json()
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
