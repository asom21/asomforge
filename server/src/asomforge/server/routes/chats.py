# 提供独立对话的创建、查询、发送、回答、取消和删除接口。
# @author tianjun
from fastapi import APIRouter

from asomforge.runner.chat import ChatService
from asomforge.runner.contracts import (
    AnswerRequest,
    ChatCreate,
    ChatDetail,
    ChatRequest,
    ChatSend,
    ChatTurn,
    Conversation,
)


def chat_router(chats: ChatService) -> APIRouter:
    """创建独立对话路由。"""
    router = APIRouter(prefix="/api/chats", tags=["chats"])

    @router.get("", response_model=list[Conversation])
    async def list_chats(workspace_id: str | None = None):
        """按工作区列出独立对话线程。"""
        return await chats.list_chats(workspace_id)

    @router.post("", response_model=Conversation, status_code=201)
    async def create_chat(draft: ChatCreate):
        """在工作区中创建与某个 Agent 配置的对话。"""
        return await chats.create(draft)

    @router.get("/{conversation_id}", response_model=ChatDetail)
    async def chat_detail(conversation_id: str):
        """读取聊天线程、消息、回合和当前请求。"""
        return await chats.detail(conversation_id)

    @router.post("/{conversation_id}/messages", response_model=ChatTurn, status_code=201)
    async def send_message(conversation_id: str, request: ChatSend):
        """发送用户消息并启动一轮聊天执行。"""
        return await chats.send(conversation_id, request.text)

    @router.post("/{conversation_id}/answer", response_model=ChatRequest)
    async def answer_chat(conversation_id: str, request: AnswerRequest):
        """回答聊天回合中的提问或权限请求。"""
        return await chats.answer(conversation_id, request)

    @router.post("/{conversation_id}/cancel", status_code=204)
    async def cancel_chat(conversation_id: str):
        """停止当前聊天回合。"""
        await chats.cancel(conversation_id)

    @router.delete("/{conversation_id}", status_code=204)
    async def delete_chat(conversation_id: str):
        """删除没有执行中回合的聊天线程。"""
        await chats.delete(conversation_id)

    return router
