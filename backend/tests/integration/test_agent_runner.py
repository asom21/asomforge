# 验证 Deep Agents 节点的提问暂停、Skill 渐进加载和结构化结果。
# @author tianjun
import json

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from asomforge.execution.contracts import NodeContext
from asomforge.runtimes.agent.graph import LangGraphAgentRunner
from asomforge.runtimes.agent.messages import message_text
from asomforge.workflow.contracts import AgentNode


class ScriptedModel(BaseChatModel):
    responses: list[AIMessage]
    seen: list = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(list(messages))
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


@pytest.mark.asyncio
async def test_skill_is_loaded_only_when_read(tmp_path, monkeypatch):
    model = ScriptedModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "read_file",
                        "args": {"file_path": "/skills/demo/SKILL.md"},
                        "id": "call-1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="按技能完成"),
        ]
    )
    monkeypatch.setattr(
        "asomforge.runtimes.agent.graph.build_chat_model", lambda config, timeout: model
    )
    node_context = context()
    node_context.skill_files = {
        "/skills/demo/SKILL.md": (
            "---\nname: demo\ndescription: 演示技能\n---\n# 步骤\n秘密步骤".encode()
        )
    }
    runner = LangGraphAgentRunner(tmp_path / "checkpoints.sqlite3", timeout=30)
    result = await runner.start(node_context)
    assert result.status == "completed"
    system_prompt = message_text(model.seen[0][0])
    assert "演示技能" in system_prompt
    assert "秘密步骤" not in system_prompt
    assert any("秘密步骤" in str(getattr(item, "content", "")) for item in model.seen[1])


def test_structured_response_becomes_artifact_text(tmp_path):
    runner = LangGraphAgentRunner(tmp_path / "checkpoints.sqlite3")
    node_context = context()
    node_context.response_schema = {"type": "object"}
    result = runner._result(
        {"messages": [], "structured_response": {"summary": "完成"}},
        node_context,
    )
    assert result.status == "completed"
    assert json.loads(result.final_text) == {"summary": "完成"}
