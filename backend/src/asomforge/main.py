# 组装 FastAPI 应用、平台适配器、路由和本地静态页面。
# @author tianjun
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from asomforge.adapters.claude.session import ClaudeSessionRunner
from asomforge.adapters.codex.session import CodexSessionRunner
from asomforge.adapters.platform_probe import RuntimePlatformProbe
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.imports.service import ImportService
from asomforge.configuration.platforms.contracts import PLATFORMS, PlatformSettings
from asomforge.configuration.platforms.service import PlatformService
from asomforge.configuration.resources.contracts import KINDS
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.infrastructure.files import FileRepository
from asomforge.infrastructure.platform_settings import PlatformFileRepository
from asomforge.runner.artifacts import ArtifactStore
from asomforge.runner.engine import RunEngine
from asomforge.runner.ports import AgentRunner
from asomforge.runner.store import RunStore
from asomforge.server.routes.configurations import resource_router
from asomforge.server.routes.contracts import Catalog
from asomforge.server.routes.imports import import_router
from asomforge.server.routes.platforms import platform_router
from asomforge.server.routes.runs import run_router
from asomforge.server.routes.workflows import workflow_router
from asomforge.workflow.repository import WorkflowRepository
from asomforge.workflow.service import WorkflowService

logger = logging.getLogger(__name__)


def build_runner(settings: PlatformSettings) -> AgentRunner:
    """按当前平台设置创建 Claude Code 或 Codex 适配器。"""
    if settings.platform == "claude_code":
        return ClaudeSessionRunner(settings.executable_path, settings.default_model)
    return CodexSessionRunner(settings.executable_path, settings.default_model)


def create_app(data_dir: Path | None = None) -> FastAPI:
    """创建 FastAPI 应用，装配仓储、适配器、路由与静态页面。"""
    project_root = Path(__file__).resolve().parents[3]
    root = data_dir or Path(os.getenv("ASOMFORGE_DATA_DIR", str(project_root / "doc")))
    repository = FileRepository(root)
    service = ConfigurationService(repository)
    platform_repository = PlatformFileRepository(root)
    platforms = PlatformService(
        platform_repository,
        RuntimePlatformProbe(),
        float(os.getenv("ASOMFORGE_CHECK_TIMEOUT", "20")),
    )
    imports = ImportService(
        service,
        size_limit=int(os.getenv("ASOMFORGE_IMPORT_LIMIT", str(16 * 1024 * 1024))),
    )
    workflows = WorkflowService(WorkflowRepository(repository.root), service)
    run_store = RunStore(repository.root / "runs" / "runs.sqlite3")

    def runner_factory(platform: str) -> AgentRunner:
        """按平台 ID 读取最新设置并创建适配器。"""
        if platform not in PLATFORMS:
            raise ConfigurationError(f"不支持的运行平台：{platform}")
        return build_runner(platform_repository.get(platform))

    run_engine = RunEngine(
        run_store,
        workflows,
        service,
        ArtifactStore(repository.root),
        runner_factory,
        repository.root,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """启动时核查未完成运行，退出时停止会话并标记中断。"""
        await run_store.interrupt_unfinished()
        try:
            yield
        finally:
            await run_engine.shutdown()

    app = FastAPI(title="AsomForge", version="0.1.0", lifespan=lifespan)
    app.state.service = service

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        """只允许本机页面访问，拒绝外部来源请求。"""
        allowed = {"127.0.0.1", "localhost", "::1"}
        origin = request.headers.get("origin")
        if request.url.hostname not in allowed or (
            origin and urlsplit(origin).hostname not in allowed
        ):
            return JSONResponse({"detail": "仅接受本机界面请求"}, status_code=403)
        return await call_next(request)

    @app.exception_handler(ConfigurationError)
    async def configuration_error(request: Request, error: ConfigurationError):
        """把业务错误转换为带状态码的 JSON 响应。"""
        return JSONResponse({"detail": error.message}, status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def input_error(request: Request, error: RequestValidationError):
        """把请求校验错误整理为可读的字段消息。"""
        details = [{"loc": item["loc"], "msg": item["msg"]} for item in error.errors()]
        return JSONResponse({"detail": details}, status_code=422)

    @app.exception_handler(OSError)
    async def filesystem_error(request: Request, error: OSError):
        """把文件读写异常转换为通用错误响应。"""
        logger.error("文件读写失败：%s", type(error).__name__)
        return JSONResponse({"detail": "文件读写失败，请检查数据目录的访问权限"}, status_code=500)

    @app.get("/api/health")
    def health():
        """返回服务健康状态与版本。"""
        return {"status": "ok", "version": "0.1.0"}

    @app.get("/api/catalog", response_model=Catalog)
    def catalog():
        """汇总数据目录、资源计数和固定平台列表。"""
        return {
            "data_directory": str(repository.root),
            "counts": {kind: len(repository.list(kind)) for kind in KINDS},
            "platforms": list(PLATFORMS),
        }

    app.include_router(resource_router(service))
    app.include_router(platform_router(platforms))
    app.include_router(import_router(imports))
    app.include_router(workflow_router(workflows, run_store))
    app.include_router(run_router(run_engine, run_store))
    frontend = project_root / "frontend" / "dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app
