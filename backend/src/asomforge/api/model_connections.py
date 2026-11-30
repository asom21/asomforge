# 暴露模型目录发现、草稿测试和指定保存版本测试的 HTTP 接口。
# @author tianjun
import asyncio
from contextlib import suppress

import anyio
from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse

from asomforge.api.checks import check_stream, event_response
from asomforge.configuration.checks.contracts import CheckResult, CheckRunningEvent
from asomforge.configuration.models.contracts import (
    ModelDiscoverRequest,
    ModelDiscovery,
    ModelProbeRequest,
    SavedModelProbeRequest,
)
from asomforge.configuration.models.service import ModelConnectionService


def model_connection_router(models: ModelConnectionService) -> APIRouter:
    """创建模型发现、草稿测试和保存版本测试路由。"""
    router = APIRouter(tags=["model-connections"])

    @router.post("/api/model-connections/discover", response_model=ModelDiscovery)
    async def discover(body: ModelDiscoverRequest, request: Request):
        """发现端点模型；客户端断开时取消请求。"""

        async def disconnected():
            """等待客户端断开事件。"""
            while True:
                if (await request.receive())["type"] == "http.disconnect":
                    return

        task = asyncio.create_task(models.discover(body))
        monitor = asyncio.create_task(disconnected())
        try:
            completed, _ = await asyncio.wait({task, monitor}, return_when=asyncio.FIRST_COMPLETED)
            if task not in completed:
                return Response(status_code=499)
            return ModelDiscovery(models=await task)
        finally:
            with anyio.CancelScope(shield=True):
                for pending in (task, monitor):
                    if not pending.done():
                        pending.cancel()
                for pending in (task, monitor):
                    with suppress(asyncio.CancelledError):
                        await pending

    @router.post(
        "/api/model-connections/test",
        response_class=StreamingResponse,
        response_model=CheckRunningEvent | CheckResult,
        responses=event_response(CheckResult),
    )
    async def draft_test(body: ModelProbeRequest, request: Request):
        """对未保存的模型连接草稿执行文本测试。"""
        prepared = models.draft(body)
        return check_stream(
            request,
            lambda: models.run(*prepared),
            CheckResult,
            lambda: CheckResult.internal_error(cwd=str(models.root)),
        )

    @router.post(
        "/api/configurations/models/{resource_id}/test",
        response_class=StreamingResponse,
        response_model=CheckRunningEvent | CheckResult,
        responses=event_response(CheckResult),
    )
    async def saved_test(resource_id: str, body: SavedModelProbeRequest, request: Request):
        """对指定保存版本的模型执行文本测试。"""
        prepared = models.saved(resource_id, body)
        return check_stream(
            request,
            lambda: models.run(*prepared),
            CheckResult,
            lambda: CheckResult.internal_error(resource_id, body.revision, str(models.root)),
        )

    return router
