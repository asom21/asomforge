# 声明执行引擎依赖的 Agent 运行时接口。
# @author tianjun
from typing import Protocol

from asomforge.execution.contracts import AgentRunResult, NodeContext


class AgentRunner(Protocol):
    """节点内 Agent 运行时的统一接口。"""

    async def start(self, context: NodeContext) -> AgentRunResult: ...

    async def resume(self, context: NodeContext, answer: str) -> AgentRunResult: ...
