# 声明执行引擎依赖的 Agent 会话接口。
# @author tianjun
from collections.abc import Awaitable, Callable
from typing import Protocol

from asomforge.runner.contracts import (
    AgentMessage,
    AgentRunResult,
    NodeContext,
    SessionAnswer,
    SessionRequest,
)

EmitMessage = Callable[[AgentMessage], Awaitable[None]]
AskUser = Callable[[SessionRequest], Awaitable[SessionAnswer]]


class AgentRunner(Protocol):
    """把一个节点上下文交给平台 CLI 会话执行。"""

    async def run(
        self,
        context: NodeContext,
        emit: EmitMessage,
        ask: AskUser,
    ) -> AgentRunResult: ...
