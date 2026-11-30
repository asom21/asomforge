# 提供两个固定运行平台的读取、探测、保存和试运行接口。
# @author tianjun
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from asomforge.api.checks import check_stream, event_response
from asomforge.configuration.checks.contracts import INTERNAL_ERROR_MESSAGE, CheckRunningEvent
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.platforms.contracts import (
    PLATFORMS,
    PlatformCatalog,
    PlatformDetection,
    PlatformId,
    PlatformSettings,
    PlatformSettingsUpdate,
    PlatformTestResult,
)
from asomforge.configuration.platforms.service import PlatformService


def require_platform(value: str) -> PlatformId:
    """校验固定平台标识，不存在时返回 404。"""
    if value not in PLATFORMS:
        raise HTTPException(404, "运行平台不存在")
    return value


def platform_router(service: PlatformService) -> APIRouter:
    """创建固定平台的读取、探测、保存和试运行路由。"""
    router = APIRouter(prefix="/api/platforms", tags=["platforms"])

    @router.get("")
    def list_platforms() -> PlatformCatalog:
        """返回两个固定平台及其最近试运行结果。"""
        return service.list()

    @router.post("/{platform}/detect")
    async def detect(
        platform: str, draft: PlatformSettingsUpdate | None = None
    ) -> PlatformDetection:
        """使用已保存或手动草稿设置探测平台。"""
        return await service.detect(require_platform(platform), draft)

    @router.put("/{platform}", response_model=PlatformSettings)
    def save_platform(platform: str, draft: PlatformSettingsUpdate):
        """校验 revision 后保存平台设置。"""
        return service.save(require_platform(platform), draft)

    @router.post(
        "/{platform}/test",
        response_class=StreamingResponse,
        response_model=CheckRunningEvent | PlatformTestResult,
        responses=event_response(PlatformTestResult),
    )
    async def test_platform(platform: str, request: Request):
        """启动平台隔离试运行的 SSE 事件流。"""
        platform_id = require_platform(platform)
        settings = service.repository.get(platform_id)
        if settings.revision == 0:
            raise ConfigurationError("请先保存或检测该平台设置")
        return check_stream(
            request,
            lambda: service.test(platform_id),
            PlatformTestResult,
            lambda: PlatformTestResult(
                status="failed",
                code="internal_error",
                message=INTERNAL_ERROR_MESSAGE,
                revision=settings.revision,
                cwd=settings.cwd,
                persisted=False,
            ),
        )

    return router
