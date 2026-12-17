# 验证独立对话的回合执行、会话延续、提问回答、取消和引用保护。
# @author tianjun
import asyncio

import pytest

from asomforge.agent.contracts import AgentProfileDraft
from asomforge.agent.repository import AgentRepository
from asomforge.agent.service import AgentProfileService
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.infrastructure.files import FileRepository
from asomforge.runner.chat import ChatService
from asomforge.runner.contracts import (
    AgentMessage,
    AgentRunResult,
    AnswerRequest,
    ChatCreate,
    SessionRequest,
)
from asomforge.runner.store import RunStore
from asomforge.workspace.repository import WorkspaceRepository
from asomforge.workspace.service import WorkspaceService


class FakeChatRunner:
    def __init__(self, ask: bool = False, block: bool = False, fail: bool = False):
        self.ask = ask
        self.block = block
        self.fail = fail
        self.asked = False
        self.inputs: list[str] = []
        self.sessions: list[str] = []
        self.contexts: list = []

    async def run(self, context, emit, ask):
        self.inputs.append(context.input_text)
        self.sessions.append(context.session_id)
        self.contexts.append(context)
        if self.fail:
            return AgentRunResult(status="failed", error="模拟失败", session_id="chat-native-fail")
        if self.block:
            await emit(AgentMessage(role="assistant", content="处理中"))
            await asyncio.sleep(60)
        if self.ask and not self.asked:
            self.asked = True
            answer = await ask(
                SessionRequest(
                    request_id="chat-question",
                    kind="question",
                    prompt="请补充目标",
                    options=[],
                )
            )
            text = answer.text or ", ".join(answer.answers)
            return AgentRunResult(
                status="completed",
                final_text=f"聊天结果：{text}",
                session_id="chat-native-1",
            )
        text = f"收到：{context.input_text}"
        return AgentRunResult(
            status="completed",
            final_text=text,
            messages=[AgentMessage(role="assistant", content=text)],
            session_id="chat-native-1",
        )


def setup_chat(tmp_path, ask: bool = False, block: bool = False, fail: bool = False):
    configurations = ConfigurationService(FileRepository(tmp_path))
    agents = AgentProfileService(AgentRepository(tmp_path), configurations)
    profile = agents.create(
        AgentProfileDraft(
            name="聊天 Agent",
            platform="claude_code",
            prompt="你是项目中的聊天助手。",
        )
    )
    workspaces = WorkspaceService(WorkspaceRepository(tmp_path), tmp_path, tmp_path / "workspace")
    store = RunStore(tmp_path / "runs" / "runs.sqlite3")
    runner = FakeChatRunner(ask=ask, block=block, fail=fail)
    chats = ChatService(store, agents, configurations, workspaces, lambda platform: runner)
    agents.bind_references(chats.references_agent)
    return chats, store, agents, profile, runner


async def wait_turn(chats, conversation_id: str, statuses: set[str], timeout: float = 5):
    async with asyncio.timeout(timeout):
        while True:
            turn = await chats.store.latest_chat_turn(conversation_id)
            if turn is not None and turn.status in statuses:
                return turn
            await asyncio.sleep(0.02)


@pytest.mark.asyncio
async def test_chat_turn_persists_messages_and_session(tmp_path):
    chats, store, agents, profile, runner = setup_chat(tmp_path)
    conversation = await chats.create(
        ChatCreate(workspace_id="default", agent_profile_id=profile.id)
    )
    assert conversation.kind == "chat"
    assert conversation.title == "聊天 Agent"

    await chats.send(conversation.id, "你好")
    await wait_turn(chats, conversation.id, {"succeeded"})
    detail = await chats.detail(conversation.id)
    assert [message.role for message in detail.messages] == ["user", "assistant"]
    assert detail.messages[1].content == "收到：你好"
    assert detail.turns[-1].session_id == "chat-native-1"

    await chats.send(conversation.id, "继续")
    await wait_turn(chats, conversation.id, {"succeeded"})
    assert runner.sessions == ["", "chat-native-1"]
    detail = await chats.detail(conversation.id)
    assert len(detail.messages) == 4
    summary = (await chats.list_chats("default"))[0]
    assert summary.message_count == 4
    assert summary.status == "succeeded"
    await chats.shutdown()


@pytest.mark.asyncio
async def test_chat_question_waits_for_answer(tmp_path):
    chats, store, agents, profile, runner = setup_chat(tmp_path, ask=True)
    conversation = await chats.create(
        ChatCreate(workspace_id="default", agent_profile_id=profile.id)
    )
    await chats.send(conversation.id, "做一个功能")
    await wait_turn(chats, conversation.id, {"waiting_input"})
    detail = await chats.detail(conversation.id)
    assert detail.pending_request is not None
    assert detail.pending_request.prompt == "请补充目标"

    answered = await chats.answer(
        conversation.id,
        AnswerRequest(request_id="chat-question", answers=[], text="自动完成"),
    )
    assert answered.status == "answered"
    await wait_turn(chats, conversation.id, {"succeeded"})
    detail = await chats.detail(conversation.id)
    assert detail.pending_request is None
    assert detail.messages[-1].content == "聊天结果：自动完成"
    await chats.shutdown()


@pytest.mark.asyncio
async def test_chat_cancel_and_shutdown_mark_turns(tmp_path):
    chats, store, agents, profile, runner = setup_chat(tmp_path, block=True)
    conversation = await chats.create(
        ChatCreate(workspace_id="default", agent_profile_id=profile.id)
    )
    await chats.send(conversation.id, "先做一半")
    await wait_turn(chats, conversation.id, {"running"})
    await chats.cancel(conversation.id)
    canceled = await store.latest_chat_turn(conversation.id)
    assert canceled.status == "canceled"

    runner.block = False
    await chats.send(conversation.id, "重新开始")
    await wait_turn(chats, conversation.id, {"succeeded"})

    runner.block = True
    await chats.send(conversation.id, "再停一次")
    await wait_turn(chats, conversation.id, {"running"})
    await chats.shutdown()
    interrupted = await store.latest_chat_turn(conversation.id)
    assert interrupted.status == "interrupted"


@pytest.mark.asyncio
async def test_chat_failure_and_agent_reference_guard(tmp_path):
    chats, store, agents, profile, runner = setup_chat(tmp_path, fail=True)
    conversation = await chats.create(
        ChatCreate(workspace_id="default", agent_profile_id=profile.id)
    )
    await chats.send(conversation.id, "会失败")
    failed = await wait_turn(chats, conversation.id, {"failed"})
    assert failed.error == "模拟失败"

    with pytest.raises(ConfigurationError) as blocked:
        await agents.delete(profile.id)
    assert blocked.value.status == 409

    await chats.delete(conversation.id)
    await agents.delete(profile.id)
    assert agents.list() == []


@pytest.mark.asyncio
async def test_chat_rejects_unknown_agent_and_empty_message(tmp_path):
    chats, store, agents, profile, runner = setup_chat(tmp_path)
    with pytest.raises(ConfigurationError):
        await chats.create(ChatCreate(workspace_id="default", agent_profile_id="missing"))
    conversation = await chats.create(
        ChatCreate(workspace_id="default", agent_profile_id=profile.id)
    )
    with pytest.raises(ConfigurationError):
        await chats.send(conversation.id, "   ")
    await chats.shutdown()
