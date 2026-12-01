# 使用 LangGraph 执行单个 Agent 节点的工具循环和人工暂停。
# @author tianjun
import asyncio
from pathlib import Path

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.prebuilt import create_react_agent
from langgraph.types import Command

from asomforge.configuration.errors import ConfigurationError
from asomforge.execution.contracts import AgentMessage, AgentRunResult, NodeContext
from asomforge.runtimes.agent.ask_user import ask_user
from asomforge.runtimes.agent.context import make_pre_model_hook, message_text
from asomforge.runtimes.agent.mcp import load_mcp_tools
from asomforge.runtimes.agent.models import build_chat_model


class LangGraphAgentRunner:
    """把 LangGraph ReAct Agent 适配为节点运行时。"""

    def __init__(self, checkpoint_path: Path, timeout: float = 600):
        """保存 checkpointer 路径和节点总超时。"""
        self.checkpoint_path = checkpoint_path
        self.timeout = timeout

    async def start(self, context: NodeContext) -> AgentRunResult:
        """启动一次新的 LangGraph thread。"""
        try:
            async with AsyncSqliteSaver.from_conn_string(str(self.checkpoint_path)) as saver:
                await saver.setup()
                graph = await self._graph(context, saver)
                result = await asyncio.wait_for(
                    graph.ainvoke(
                        {"messages": [HumanMessage(content=context.input_text)]},
                        self._config(context),
                    ),
                    timeout=self.timeout,
                )
                return self._result(result)
        except TimeoutError as error:
            raise ConfigurationError("节点执行超时") from error

    async def resume(self, context: NodeContext, answer: str) -> AgentRunResult:
        """从同一个 LangGraph thread 继续执行。"""
        try:
            async with AsyncSqliteSaver.from_conn_string(str(self.checkpoint_path)) as saver:
                await saver.setup()
                graph = await self._graph(context, saver)
                result = await asyncio.wait_for(
                    graph.ainvoke(Command(resume=answer), self._config(context)),
                    timeout=self.timeout,
                )
                return self._result(result)
        except TimeoutError as error:
            raise ConfigurationError("节点执行超时") from error

    async def _graph(self, context: NodeContext, saver: AsyncSqliteSaver):
        """构建带 MCP 工具、提问工具和上下文压缩的 Agent 图。"""
        tools = await load_mcp_tools(context.mcp_configs)
        if context.allow_questions:
            tools.append(ask_user)
        model = build_chat_model(context.model_config, self.timeout)
        model_entry = next(
            (
                item
                for item in context.model_config.get("models", [])
                if item.get("id") == context.model_config.get("default_model_id")
            ),
            {},
        )
        hook = make_pre_model_hook(
            model,
            int(model_entry.get("context_window") or 262144),
            int(model_entry.get("max_output_tokens") or 32768),
        )
        return create_react_agent(
            model,
            tools,
            prompt=context.system_prompt,
            checkpointer=saver,
            pre_model_hook=hook,
        )

    def _config(self, context: NodeContext) -> dict:
        """返回 LangGraph 线程配置与递归上限。"""
        return {
            "configurable": {"thread_id": context.thread_id},
            "recursion_limit": 60,
        }

    def _result(self, result: dict) -> AgentRunResult:
        """把 LangGraph 状态转换为执行结果。"""
        messages = self._messages(result.get("messages", []))
        interrupts = result.get("__interrupt__") or ()
        if interrupts:
            value = getattr(interrupts[0], "value", interrupts[0])
            question = value.get("question") if isinstance(value, dict) else str(value)
            return AgentRunResult(
                status="waiting_input",
                question=str(question or "请补充信息"),
                messages=messages,
            )
        final_text = self._final_text(result.get("messages", []))
        if not final_text.strip():
            return AgentRunResult(
                status="failed",
                error="模型没有返回最终文本",
                messages=messages,
            )
        return AgentRunResult(status="completed", final_text=final_text, messages=messages)

    def _messages(self, messages) -> list[AgentMessage]:
        """过滤系统消息并转换为平台消息。"""
        result = []
        for message in messages:
            role = getattr(message, "type", "")
            if role == "system":
                continue
            if role == "ai":
                result.append(
                    AgentMessage(
                        role="assistant",
                        content=message_text(message),
                        tool_calls=[
                            {
                                "id": call.get("id"),
                                "name": call.get("name"),
                                "args": call.get("args", {}),
                            }
                            for call in (getattr(message, "tool_calls", None) or [])
                        ],
                    )
                )
            elif role == "tool":
                result.append(
                    AgentMessage(
                        role="tool",
                        content=message_text(message),
                        tool_name=getattr(message, "name", None),
                        tool_call_id=getattr(message, "tool_call_id", None),
                    )
                )
            elif role == "human":
                result.append(AgentMessage(role="user", content=message_text(message)))
        return result

    @staticmethod
    def _final_text(messages) -> str:
        """取最后一条有文本的 AI 消息。"""
        for message in reversed(messages):
            if getattr(message, "type", "") == "ai":
                text = message_text(message).strip()
                if text:
                    return text
        return ""
