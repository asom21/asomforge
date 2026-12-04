# 使用 Deep Agents 执行单个 Agent 节点，保留提问暂停和运行记录适配。
# @author tianjun
import asyncio
import base64
import json
from functools import lru_cache
from pathlib import Path

from deepagents import HarnessProfile, create_deep_agent, register_harness_profile
from deepagents.middleware.filesystem import FilesystemPermission
from deepagents.profiles.harness.harness_profiles import GeneralPurposeSubagentProfile
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from asomforge.configuration.errors import ConfigurationError
from asomforge.execution.contracts import AgentRunResult, NodeContext
from asomforge.runtimes.agent.ask_user import ask_user
from asomforge.runtimes.agent.mcp import load_mcp_tools
from asomforge.runtimes.agent.messages import agent_messages, final_text
from asomforge.runtimes.agent.models import build_chat_model
from asomforge.runtimes.agent.tracing import trace_config

SKILLS_ROOT = "/skills"
HARNESS_PROVIDERS = ("openai", "anthropic")


@lru_cache(maxsize=1)
def _disable_default_subagent() -> None:
    """关闭 Deep Agents 按模型自动添加的 general-purpose 子 Agent。"""
    profile = HarnessProfile(general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False))
    for provider in HARNESS_PROVIDERS:
        register_harness_profile(provider, profile)


def _skill_state(files: dict[str, bytes]) -> dict[str, dict[str, str]]:
    """把节点绑定的 Skill 包转换为 Deep Agents 状态文件。"""
    state = {}
    for path, content in files.items():
        try:
            state[path] = {"content": content.decode("utf-8"), "encoding": "utf-8"}
        except UnicodeDecodeError:
            state[path] = {
                "content": base64.b64encode(content).decode("ascii"),
                "encoding": "base64",
            }
    return state


class LangGraphAgentRunner:
    """把 Deep Agents 适配为平台节点运行时。"""

    def __init__(self, checkpoint_path: Path, timeout: float = 600):
        """保存 checkpointer 路径和节点总超时。"""
        self.checkpoint_path = checkpoint_path
        self.timeout = timeout
        _disable_default_subagent()

    async def start(self, context: NodeContext) -> AgentRunResult:
        """启动一次新的 Agent 会话。"""
        state = {"messages": [HumanMessage(content=context.input_text)]}
        if context.skill_files:
            state["files"] = _skill_state(context.skill_files)
        return await self._invoke(context, state)

    async def resume(self, context: NodeContext, answer: str) -> AgentRunResult:
        """从同一个会话继续执行。"""
        return await self._invoke(context, Command(resume=answer))

    async def _invoke(self, context: NodeContext, payload: dict | Command) -> AgentRunResult:
        """在 checkpointer 会话中调用 Agent 并处理超时。"""
        try:
            async with AsyncSqliteSaver.from_conn_string(str(self.checkpoint_path)) as saver:
                await saver.setup()
                graph = await self._graph(context, saver)
                config = self._config(context)
                config.update(trace_config(context))
                result = await asyncio.wait_for(
                    graph.ainvoke(payload, config),
                    timeout=self.timeout,
                )
                return self._result(result, context)
        except TimeoutError as error:
            raise ConfigurationError("节点执行超时") from error

    async def _graph(self, context: NodeContext, saver: AsyncSqliteSaver):
        """构建带 MCP 工具、提问工具、Skill 和结构化输出的 Deep Agent。"""
        tools = await load_mcp_tools(context.mcp_configs)
        if context.allow_questions:
            tools.append(ask_user)
        return create_deep_agent(
            model=build_chat_model(context.model_config, self.timeout),
            tools=tools,
            system_prompt=context.system_prompt,
            skills=[SKILLS_ROOT] if context.skill_files else None,
            permissions=[
                FilesystemPermission(operations=["write"], paths=[f"{SKILLS_ROOT}/**"], mode="deny")
            ],
            response_format=context.response_schema,
            checkpointer=saver,
            name="asomforge-node",
        )

    def _config(self, context: NodeContext) -> dict:
        """返回 LangGraph 线程配置与递归上限。"""
        return {
            "configurable": {"thread_id": context.thread_id},
            "recursion_limit": 60,
        }

    def _result(self, result: dict, context: NodeContext) -> AgentRunResult:
        """把 Agent 状态转换为执行结果。"""
        messages = agent_messages(result.get("messages", []))
        interrupts = result.get("__interrupt__") or ()
        if interrupts:
            value = getattr(interrupts[0], "value", interrupts[0])
            question = value.get("question") if isinstance(value, dict) else str(value)
            return AgentRunResult(
                status="waiting_input",
                question=str(question or "请补充信息"),
                messages=messages,
            )
        if context.response_schema is not None:
            structured = result.get("structured_response")
            if structured is None:
                return AgentRunResult(
                    status="failed", error="模型没有返回结构化结果", messages=messages
                )
            if hasattr(structured, "model_dump"):
                structured = structured.model_dump(mode="json")
            return AgentRunResult(
                status="completed",
                final_text=json.dumps(structured, ensure_ascii=False),
                messages=messages,
            )
        text = final_text(result.get("messages", []))
        if not text.strip():
            return AgentRunResult(
                status="failed",
                error="模型没有返回最终文本",
                messages=messages,
            )
        return AgentRunResult(status="completed", final_text=text, messages=messages)
