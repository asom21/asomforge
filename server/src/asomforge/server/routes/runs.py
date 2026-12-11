# 提供 Run 启动、详情、事件、回答、恢复、取消和重试接口。
# @author tianjun
import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse, StreamingResponse

from asomforge.configuration.errors import ConfigurationError
from asomforge.runner.contracts import (
    AnswerRequest,
    Conversation,
    ConversationDetail,
    ReviewRequest,
    Run,
    RunCreate,
    RunDetail,
    RunSummary,
    RuntimeRequest,
)
from asomforge.runner.engine import RunEngine
from asomforge.runner.store import RunStore

TERMINAL = {"succeeded", "failed", "interrupted", "canceled"}


def run_router(engine: RunEngine, store: RunStore) -> APIRouter:
    """创建 Run 路由。"""
    router = APIRouter(prefix="/api", tags=["runs"])

    @router.post("/workflows/{workflow_id}/runs", response_model=Run, status_code=201)
    async def start_run(workflow_id: str, request: RunCreate):
        """启动一次 Workflow 运行。"""
        return await engine.start_run(workflow_id, request)

    @router.get("/runs", response_model=list[RunSummary])
    async def list_runs(workflow_id: str | None = None, workspace_id: str | None = None):
        """按 Workflow 或工作区列出运行摘要。"""
        return await store.list_runs(workflow_id, workspace_id)

    @router.get("/conversations", response_model=list[Conversation])
    async def list_conversations(workspace_id: str | None = None, workflow_id: str | None = None):
        """按工作区或 Workflow 列出节点对话线程。"""
        return await store.list_conversations(workspace_id, workflow_id)

    @router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
    async def conversation_detail(conversation_id: str):
        """读取节点对话线程及其全部消息。"""
        conversation = await store.get_conversation(conversation_id)
        if conversation.kind != "node":
            raise ConfigurationError("对话线程不存在", 404)
        return ConversationDetail(
            conversation=conversation,
            messages=await store.list_conversation_messages(conversation_id),
        )

    @router.get("/runs/{run_id}", response_model=RunDetail)
    async def run_detail(run_id: str):
        """读取运行详情。"""
        return await engine.detail(run_id)

    @router.post("/runs/{run_id}/answer", response_model=RuntimeRequest)
    async def answer(run_id: str, request: AnswerRequest):
        """回答 CLI 会话的提问或权限请求。"""
        return await engine.answer(run_id, request)

    @router.post("/runs/{run_id}/nodes/{node_run_id}/review", status_code=204)
    async def review(run_id: str, node_run_id: str, request: ReviewRequest):
        """通过待确认节点，或带反馈让同一节点继续修改。"""
        await engine.review(run_id, node_run_id, request)

    @router.post("/runs/{run_id}/resume", status_code=204)
    async def resume(run_id: str):
        """用原生会话 ID 恢复已中断的运行。"""
        await engine.resume(run_id)

    @router.post("/runs/{run_id}/cancel", status_code=204)
    async def cancel(run_id: str):
        """取消运行。"""
        await engine.cancel(run_id)

    @router.post("/runs/{run_id}/nodes/{node_run_id}/retry", status_code=204)
    async def retry(run_id: str, node_run_id: str):
        """手动重试失败节点。"""
        await engine.retry(run_id, node_run_id)

    @router.get("/runs/{run_id}/artifacts/{artifact_id}")
    async def artifact_content(run_id: str, artifact_id: str):
        """读取产物正文。"""
        artifact = await store.get_artifact(run_id, artifact_id)
        return PlainTextResponse(
            engine.artifacts.read(artifact.path),
            media_type="application/json" if artifact.format == "json" else "text/markdown",
        )

    @router.get("/runs/{run_id}/events")
    async def run_events(run_id: str, request: Request):
        """以 SSE 推送运行事件，支持 Last-Event-ID。"""
        await store.get_run(run_id)
        header = request.headers.get("last-event-id") or request.query_params.get("after") or "0"
        try:
            initial = int(header)
        except ValueError:
            initial = 0

        async def stream():
            last = initial
            while True:
                if await request.is_disconnected():
                    return
                events = await store.list_events(run_id, last)
                for event in events:
                    last = event.seq
                    yield f"id: {event.seq}\ndata: {event.model_dump_json()}\n\n"
                run = await store.get_run(run_id)
                if run.status in TERMINAL and not events:
                    return
                await asyncio.sleep(0.25)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return router
