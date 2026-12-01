# 验证 LangGraph 节点的工具调用、ask_user 暂停和同一线程继续。
# @author tianjun
import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from asomforge.execution.contracts import NodeContext
from asomforge.runtimes.agent.graph import LangGraphAgentRunner
from asomforge.workflow.contracts import AgentNode


class ScriptedModel(BaseChatModel):
    responses: list[AIMessage]

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=self.responses.pop(0))])


def context() -> NodeContext:
    return NodeContext(
        run_id="run",
        node_run_id="node-run",
        attempt_id="attempt",
        node=AgentNode(
            id="n1",
            name="需求分析",
            prompt="分析需求",
            model_id="model",
            allow_questions=True,
        ),
        model_config={
            "protocol": "openai-chat-completions",
            "base_url": "https://example.com/v1",
            "api_key": "",
            "models": [{"id": "test-model", "context_window": 128000}],
            "default_model_id": "test-model",
        },
        mcp_configs=[],
        input_text="做一个功能",
        system_prompt="分析需求",
        allow_questions=True,
        thread_id="thread-1",
    )


@pytest.mark.asyncio
async def test_ask_user_interrupt_and_resume(tmp_path, monkeypatch):
    model = ScriptedModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "ask_user",
                        "args": {"question": "目标是什么？"},
                        "id": "call-1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="需求分析结果"),
        ]
    )
    monkeypatch.setattr(
        "asomforge.runtimes.agent.graph.build_chat_model", lambda config, timeout: model
    )
    runner = LangGraphAgentRunner(tmp_path / "checkpoints.sqlite3", timeout=30)
    started = await runner.start(context())
    assert started.status == "waiting_input"
    assert started.question == "目标是什么？"
    resumed = await runner.resume(context(), "目标A")
    assert resumed.status == "completed"
    assert resumed.final_text == "需求分析结果"
    assert any(message.role == "tool" for message in resumed.messages)
