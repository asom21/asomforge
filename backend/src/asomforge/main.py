# 组装 FastAPI 应用、配置路由和本地静态页面。
# @author tianjun
import asyncio
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from asomforge.api.checks import check_router
from asomforge.api.configurations import resource_router
from asomforge.api.contracts import Catalog
from asomforge.api.imports import import_router
from asomforge.api.model_connections import model_connection_router
from asomforge.api.platforms import platform_router
from asomforge.api.runs import run_router
from asomforge.api.workflows import workflow_router
from asomforge.configuration.checks.service import CheckService
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.imports.service import ImportService
from asomforge.configuration.models.service import ModelConnectionService
from asomforge.configuration.platforms.contracts import PLATFORMS
from asomforge.configuration.platforms.service import PlatformService
from asomforge.configuration.resources.contracts import KINDS
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.execution.artifacts import ArtifactStore
from asomforge.execution.engine import RunEngine
from asomforge.execution.store import RunStore
from asomforge.infrastructure.files import FileRepository
from asomforge.infrastructure.platform_settings import PlatformFileRepository
from asomforge.runtimes.agent.graph import LangGraphAgentRunner
from asomforge.runtimes.mcp import McpCheckProbe
from asomforge.runtimes.model_http.probe import HttpModelProbe
from asomforge.runtimes.platform_probe import RuntimePlatformProbe
from asomforge.workflow.repository import WorkflowRepository
from asomforge.workflow.service import WorkflowService


def build_services(
    service: ConfigurationService, root: Path, timeout: float, concurrency: int
) -> tuple[CheckService, ModelConnectionService]:
    """创建共享并发槽位，并组装检查与模型服务。"""
    if timeout <= 0 or concurrency <= 0:
        raise ValueError("检查超时和并发上限必须为正数")
    slots = asyncio.Semaphore(concurrency)
    models = ModelConnectionService(service, HttpModelProbe(), root, timeout, slots)
    checks = CheckService(service, models, McpCheckProbe(), root, timeout, slots)
    return checks, models


def create_app(data_dir: Path | None = None) -> FastAPI:
    """创建 FastAPI 应用，装配仓储、适配器、路由与静态页面。"""
    project_root = Path(__file__).resolve().parents[3]
    root = data_dir or Path(os.getenv("ASOMFORGE_DATA_DIR", str(project_root / "doc")))
    repository = FileRepository(root)
    service = ConfigurationService(repository)
    checks, models = build_services(
        service,
        repository.root,
        float(os.getenv("ASOMFORGE_CHECK_TIMEOUT", "20")),
        int(os.getenv("ASOMFORGE_CHECK_CONCURRENCY", "3")),
    )
    imports = ImportService(
        service,
        size_limit=int(os.getenv("ASOMFORGE_IMPORT_LIMIT", str(16 * 1024 * 1024))),
    )
    workflows = WorkflowService(WorkflowRepository(repository.root), service)
    run_store = RunStore(repository.root / "runs" / "runs.sqlite3")
    run_engine = RunEngine(
        run_store,
        workflows,
        service,
        ArtifactStore(repository.root),
        LangGraphAgentRunner(
            repository.root / "runs" / "checkpoints.sqlite3",
            timeout=float(os.getenv("ASOMFORGE_NODE_TIMEOUT", "600")),
        ),
    )
    app = FastAPI(title="AsomForge", version="0.1.0")
    app.state.service = service
    app.state.checks = checks
    app.state.models = models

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
            "platforms": PLATFORMS,
        }

    app.include_router(resource_router(service))
    app.include_router(check_router(checks))
    app.include_router(model_connection_router(models))
    app.include_router(
        platform_router(
            PlatformService(PlatformFileRepository(root), RuntimePlatformProbe(), checks.timeout)
        )
    )
    app.include_router(import_router(imports))
    app.include_router(workflow_router(workflows, run_store))
    app.include_router(run_router(run_engine, run_store))
    frontend = project_root / "frontend" / "dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app
