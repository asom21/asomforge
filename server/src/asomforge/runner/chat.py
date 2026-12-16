# 在工作区中执行独立 Agent 对话并转发原生提问与权限请求。
# @author tianjun
import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from asomforge.agent.contracts import AgentProfile
from asomforge.agent.service import AgentProfileService
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.organization.contracts import AgentNode
from asomforge.runner.contracts import (
    AgentMessage,
    AnswerRequest,
    ChatCreate,
    ChatDetail,
    ChatMessage,
    ChatRequest,
    ChatTurn,
    Conversation,
    NodeContext,
    SessionAnswer,
    SessionRequest,
)
from asomforge.runner.ports import AgentRunner
from asomforge.runner.store import RunStore
from asomforge.workspace.service import WorkspaceService

ACTIVE_CHAT_STATUSES = ("running", "waiting_input")


class ChatService:
    """管理独立对话的创建、回合执行、回答、取消和删除。"""

    def __init__(
        self,
        store: RunStore,
        agents: AgentProfileService,
        configurations: ConfigurationService,
        workspaces: WorkspaceService,
        runner_factory: Callable[[str], AgentRunner],
    ):
        """注入运行仓储、Agent 配置、工作区服务和适配器工厂。"""
        self.store = store
        self.agents = agents
        self.configurations = configurations
        self.workspaces = workspaces
        self.runner_factory = runner_factory
        self.tasks: dict[str, asyncio.Task] = {}
        self.pending: dict[tuple[str, str], asyncio.Future[SessionAnswer]] = {}
        self._state_lock = asyncio.Lock()

    async def list_chats(self, workspace_id: str | None = None) -> list[Conversation]:
        """按工作区列出独立对话线程。"""
        return await self.store.list_chat_conversations(workspace_id)

    async def create(self, draft: ChatCreate) -> Conversation:
        """校验工作区和 Agent 配置后创建独立对话。"""
        self.workspaces.get(draft.workspace_id)
        profile = self.agents.get(draft.agent_profile_id)
        self.agents.validate_resources(profile)
        now = datetime.now(UTC)
        conversation = Conversation(
            id=str(uuid4()),
            kind="chat",
            workspace_id=draft.workspace_id,
            title=draft.title.strip() or profile.name,
            agent_profile_id=profile.id,
            agent_name=profile.name,
            created_at=now,
            updated_at=now,
        )
        await self.store.create_chat_conversation(conversation)
        return conversation

    async def detail(self, conversation_id: str) -> ChatDetail:
        """读取聊天线程、消息、回合历史和待处理请求。"""
        conversation = await self._chat(conversation_id)
        return ChatDetail(
            conversation=conversation,
            messages=await self.store.list_chat_messages(conversation_id),
            turns=await self.store.list_chat_turns(conversation_id),
            pending_request=await self.store.get_pending_chat_request(conversation_id),
        )

    async def send(self, conversation_id: str, text: str) -> ChatTurn:
        """为用户消息启动一轮聊天执行。"""
        conversation = await self._chat(conversation_id)
        content = text.strip()
        if not content:
            raise ConfigurationError("请输入消息内容", 422)
        async with self._state_lock:
            if self._busy(conversation_id) or await self._active_turn(conversation_id):
                raise ConfigurationError("对话正在执行，请等待这一轮结束", 409)
            profile = self.agents.get(conversation.agent_profile_id)
            self.agents.validate_resources(profile)
            workspace = self.workspaces.get(conversation.workspace_id)
            now = datetime.now(UTC)
            turn = ChatTurn(
                id=str(uuid4()),
                conversation_id=conversation_id,
                status="running",
                session_id=await self.store.last_chat_session(conversation_id),
                created_at=now,
            )
            await self.store.add_chat_turn(turn)
            await self._message(
                conversation_id, turn.id, AgentMessage(role="user", content=content)
            )
            self._spawn(
                conversation_id,
                self._run_turn(conversation, profile, turn, content, workspace.root_path),
            )
        return turn

    async def answer(self, conversation_id: str, request: AnswerRequest) -> ChatRequest:
        """把界面回答交给仍在等待的聊天会话。"""
        await self._chat(conversation_id)
        record = await self.store.get_chat_request(conversation_id, request.request_id)
        if record.status != "pending":
            raise ConfigurationError("请求已处理", 409)
        future = self.pending.get((conversation_id, record.request_id))
        if future is None or future.done():
            raise ConfigurationError("会话已结束，无法回答该请求", 409)
        answered = await self.store.answer_chat_request(
            record.id,
            {
                "answers": request.answers,
                "text": request.text,
                "action": request.action,
            },
        )
        await self.store.update_chat_turn(record.turn_id, status="running")
        if not future.done():
            future.set_result(
                SessionAnswer(answers=request.answers, text=request.text, action=request.action)
            )
        return answered

    async def cancel(self, conversation_id: str) -> None:
        """停止当前聊天回合并取消待处理请求。"""
        await self._chat(conversation_id)
        async with self._state_lock:
            task = self.tasks.get(conversation_id)
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            turn = await self._active_turn(conversation_id)
            if turn is None:
                return
            await self.store.cancel_pending_chat_requests(conversation_id)
            await self.store.update_chat_turn(
                turn.id, status="canceled", finished_at=datetime.now(UTC)
            )

    async def delete(self, conversation_id: str) -> None:
        """删除没有执行中回合的聊天线程。"""
        conversation = await self._chat(conversation_id)
        async with self._state_lock:
            if self._busy(conversation.id) or await self._active_turn(conversation.id):
                raise ConfigurationError("对话正在执行，不能删除", 409)
            await self.store.delete_chat_conversation(conversation.id)

    async def references_agent(self, agent_id: str) -> bool:
        """判断是否有聊天线程引用该 Agent 配置。"""
        return await self.store.chat_references_agent(agent_id)

    async def shutdown(self) -> None:
        """停止全部聊天任务并把未完成回合标记为中断。"""
        async with self._state_lock:
            tasks = [task for task in self.tasks.values() if not task.done()]
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            self.tasks.clear()
            self.pending.clear()
            await self.store.interrupt_chat_turns()

    async def _run_turn(
        self,
        conversation: Conversation,
        profile: AgentProfile,
        turn: ChatTurn,
        text: str,
        workspace_path: str,
    ) -> None:
        """执行一轮聊天并保存消息、会话 ID 和最终状态。"""
        emitted_text = False

        async def emit(message: AgentMessage) -> None:
            """保存适配器消息并更新聊天的最近活动时间。"""
            nonlocal emitted_text
            if message.role == "assistant" and message.content.strip():
                emitted_text = True
            await self._message(conversation.id, turn.id, message)

        async def ask(request: SessionRequest) -> SessionAnswer:
            """保存运行时请求并等待界面回答。"""
            return await self._ask(conversation, turn, request)

        try:
            context = self._context(conversation, profile, turn, text, workspace_path)
            runner = self.runner_factory(profile.platform)
            result = await runner.run(context, emit, ask)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self.store.cancel_pending_chat_requests(conversation.id)
            await self.store.update_chat_turn(
                turn.id,
                status="failed",
                finished_at=datetime.now(UTC),
                error=_safe_message(error),
            )
            return

        finished = datetime.now(UTC)
        session_id = result.session_id or turn.session_id
        if result.status == "completed" and result.final_text.strip() and not emitted_text:
            await emit(AgentMessage(role="assistant", content=result.final_text))
        if result.status == "completed":
            status = "succeeded"
            error = None
        elif result.status == "interrupted":
            status = "interrupted"
            error = result.error or "会话已中断"
        else:
            status = "failed"
            error = result.error or "对话执行失败"
        await self.store.update_chat_turn(
            turn.id, status=status, session_id=session_id, finished_at=finished, error=error
        )

    def _context(
        self,
        conversation: Conversation,
        profile: AgentProfile,
        turn: ChatTurn,
        text: str,
        workspace_path: str,
    ) -> NodeContext:
        """把 Agent 配置展开为本次聊天回合的执行上下文。"""
        node = AgentNode(
            id=conversation.id,
            profile_id=profile.id,
            name=profile.name,
            platform=profile.platform,
            prompt=profile.prompt,
            model=profile.model,
            skill_ids=list(profile.skill_ids),
            permission_mode=profile.permission_mode,
            allow_questions=profile.allow_questions,
        )
        skill_files: dict[str, bytes] = {}
        for skill_id in profile.skill_ids:
            resource = self.configurations.repository.get("skills", skill_id)
            package = str(resource.config["skill_name"])
            for relative, content in self.configurations.repository.asset_files(skill_id).items():
                skill_files[f"{package}/{relative}"] = content
        return NodeContext(
            run_id=conversation.id,
            node_run_id=turn.id,
            attempt_id=turn.id,
            node=node,
            platform=profile.platform,
            workspace_path=workspace_path,
            input_text=text,
            system_prompt=profile.prompt,
            model=profile.model,
            permission_mode=profile.permission_mode,
            allow_questions=profile.allow_questions,
            skill_files=skill_files,
            session_id=turn.session_id,
        )

    async def _ask(
        self, conversation: Conversation, turn: ChatTurn, request: SessionRequest
    ) -> SessionAnswer:
        """持久化聊天请求、切换等待状态并挂起直到收到回答。"""
        record = ChatRequest(
            id=str(uuid4()),
            conversation_id=conversation.id,
            turn_id=turn.id,
            request_id=request.request_id,
            kind=request.kind,
            prompt=request.prompt,
            options=request.options,
            multiple=request.multiple,
            allow_custom=request.allow_custom,
            status="pending",
        )
        await self.store.add_chat_request(record)
        await self.store.update_chat_turn(turn.id, status="waiting_input")
        future: asyncio.Future[SessionAnswer] = asyncio.get_running_loop().create_future()
        key = (conversation.id, record.request_id)
        self.pending[key] = future
        try:
            return await future
        finally:
            self.pending.pop(key, None)

    async def _message(self, conversation_id: str, turn_id: str, item: AgentMessage) -> ChatMessage:
        """保存一条聊天消息并刷新线程时间。"""
        message = ChatMessage(
            id=str(uuid4()),
            conversation_id=conversation_id,
            turn_id=turn_id,
            seq=0,
            role=item.role,
            content=item.content,
            tool_name=item.tool_name,
            tool_call_id=item.tool_call_id,
            tool_calls=item.tool_calls or None,
        )
        stored = await self.store.add_chat_message(message)
        await self.store.touch_chat_conversation(conversation_id)
        return stored

    async def _chat(self, conversation_id: str) -> Conversation:
        """读取独立对话并拒绝节点线程。"""
        conversation = await self.store.get_conversation(conversation_id)
        if conversation.kind != "chat":
            raise ConfigurationError("对话不存在", 404)
        return conversation

    def _busy(self, conversation_id: str) -> bool:
        """判断内存中是否仍有该对话的后台任务。"""
        task = self.tasks.get(conversation_id)
        return task is not None and not task.done()

    async def _active_turn(self, conversation_id: str) -> ChatTurn | None:
        """返回仍在执行的聊天回合。"""
        turn = await self.store.latest_chat_turn(conversation_id)
        if turn is not None and turn.status in ACTIVE_CHAT_STATUSES:
            return turn
        return None

    def _spawn(self, conversation_id: str, coroutine) -> None:
        """启动后台聊天任务，结束时只清理自身记录。"""
        task = asyncio.create_task(coroutine)
        self.tasks[conversation_id] = task

        def cleanup(done: asyncio.Task) -> None:
            """任务结束时移除自身，避免覆盖后启动的新任务。"""
            if self.tasks.get(conversation_id) is done:
                self.tasks.pop(conversation_id, None)

        task.add_done_callback(cleanup)


def _safe_message(error: Exception) -> str:
    """返回不包含凭据的失败说明，业务错误保留原始消息。"""
    if isinstance(error, ConfigurationError) and error.message:
        return error.message
    return f"对话执行失败：{type(error).__name__}"
