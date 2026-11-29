# 提供两个固定运行平台的读取、探测、保存和试运行接口。
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from asomforge.api.checks import check_stream
from asomforge.application.platforms import PlatformService
from asomforge.domain.configurations import ConfigurationError
from asomforge.domain.platforms import (
    PLATFORMS,
    PlatformCatalog,
    PlatformDetection,
    PlatformId,
    PlatformSettings,
    PlatformSettingsUpdate,
)


def require_platform(value: str) -> PlatformId:
    if value not in PLATFORMS:
        raise HTTPException(404, "运行平台不存在")
    return value


def platform_router(service: PlatformService) -> APIRouter:
    router = APIRouter(prefix="/api/platforms", tags=["platforms"])

    @router.get("")
    def list_platforms() -> PlatformCatalog:
        return service.list()

    @router.post("/{platform}/detect")
    async def detect(
        platform: str, draft: PlatformSettingsUpdate | None = None
    ) -> PlatformDetection:
        return await service.detect(require_platform(platform), draft)

    @router.put("/{platform}", response_model=PlatformSettings)
    def save_platform(platform: str, draft: PlatformSettingsUpdate):
        return service.save(require_platform(platform), draft)

    @router.post(
        "/{platform}/test",
        response_class=StreamingResponse,
        responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
    )
    async def test_platform(platform: str, request: Request):
        platform_id = require_platform(platform)
        if service.repository.get(platform_id).revision == 0:
            raise ConfigurationError("请先保存或检测该平台设置")
        return check_stream(request, lambda: service.test(platform_id))

    return router
