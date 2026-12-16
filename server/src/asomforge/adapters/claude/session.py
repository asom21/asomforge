# 通过 Claude Agent SDK 执行节点与对话，提供 handoff 工具并转发原生请求。
# @author tianjun
import asyncio
import json
from uuid import uuid4

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    create_sdk_mcp_server,
    tool,
)

from asomforge.adapters.skills import stage_skills
from asomforge.runner.contracts import (
    AgentMessage,
    AgentRunResult,
    NodeContext,
    RuntimeOption,
    SessionRequest,
)
from asomforge.runner.ports import AskUser, EmitMessage

HANDOFF_TOOL = "mcp__asomforge__handoff"
HANDOFF_SCHEMA = {
    "type": "object",
    "properties": {
        "target": {"type": "string", "description": "要交接的下游节点 ID"},
        "summary": {"type": "string", "description": "给下游的交接摘要"},
        "inputs": {
            "type": "array",
            "items": {"type": "string"},
            "description": "需要随交接传给下游的补充信息，可选",
        },
    },
    "required": ["target", "summary"],
}
RESUME_NOTICE = "原会话无法恢复，已自动开启新的会话继续执行。"


class ClaudeSessionRunner:
    """把节点上下文交给 Claude Code 原生会话执行。"""

    def __init__(self, executable_path: str = "", default_model: str = ""):
        """保存 CLI 路径和默认模型；空模型交给 CLI 决定。"""
        self.executable_path = executable_path
        self.default_model = default_model

    async def run(self, context: NodeContext, emit: EmitMessage, ask: AskUser) -> AgentRunResult:
        """连接 Claude Code 会话并流式转发消息，恢复失败时自动新开会话。"""
        skill_names = stage_skills(context.platform, context.workspace_path, context.skill_files)
        approval = context.permission_mode == "approval"
        can_use_tool = None
        if approval:
            can_use_tool = (
                self._permission_handler(ask)
                if context.allow_questions
                else self._approval_only(ask)
            )
        elif context.allow_questions:
            can_use_tool = self._question_only(ask)
        permission_mode = "default" if approval or context.allow_questions else "bypassPermissions"
        extra: dict = {}
        if context.propose_handoff is not None:
            extra["mcp_servers"] = {
                "asomforge": create_sdk_mcp_server(
                    name="asomforge",
                    version="1.0.0",
                    tools=[self._handoff_tool(context)],
                )
            }
            extra["allowed_tools"] = [HANDOFF_TOOL]

        def options_for(resume: str) -> ClaudeAgentOptions:
            """构造指定恢复会话的 SDK 选项。"""
            return ClaudeAgentOptions(
                cwd=context.workspace_path,
                model=context.model or self.default_model or None,
                system_prompt={
                    "type": "preset",
                    "preset": "claude_code",
                    "append": context.system_prompt,
                },
                permission_mode=permission_mode,
                can_use_tool=can_use_tool,
                resume=resume or None,
                skills=skill_names,
                cli_path=self.executable_path or None,
                **extra,
            )

        result, emitted = await self._run_once(options_for(context.session_id), context, emit, ask)
        if context.session_id and not emitted and _resume_missing(result):
            await emit(AgentMessage(role="system", content=RESUME_NOTICE))
            result, _ = await self._run_once(options_for(""), context, emit, ask)
        return result

    def _handoff_tool(self, context: NodeContext):
        """创建把交接建议写回运行引擎的进程内 MCP 工具。"""

        @tool(
            "handoff",
            "向下游节点提出一次交接；可多次调用，同一目标以最后一次为准。",
            HANDOFF_SCHEMA,
        )
        async def handoff(args: dict):
            target = str(args.get("target", "")).strip()
            summary = str(args.get("summary", "")).strip()
            raw_inputs = args.get("inputs") or []
            if isinstance(raw_inputs, str):
                raw_inputs = [raw_inputs]
            inputs = [str(item).strip() for item in raw_inputs if str(item).strip()]
            if context.propose_handoff is None:
                return {"content": [{"type": "text", "text": "当前节点无需交接"}], "is_error": True}
            try:
                message = await context.propose_handoff(target, summary, inputs)
            except ValueError as error:
                return {"content": [{"type": "text", "text": str(error)}], "is_error": True}
            return {"content": [{"type": "text", "text": message}]}

        return handoff

    async def _run_once(
        self,
        options: ClaudeAgentOptions,
        context: NodeContext,
        emit: EmitMessage,
        ask: AskUser,
    ) -> tuple[AgentRunResult, bool]:
        """执行一次原生会话并返回结论与是否已产生助手消息。"""
        final_text = ""
        session_id = context.session_id
        reported = session_id
        emitted = False

        async def report_session(next_id: str) -> None:
            """在原生会话首次出现时立即回传给平台持久化。"""
            nonlocal reported
            if next_id and next_id != reported and context.session_sink is not None:
                reported = next_id
                await context.session_sink(next_id)

        try:
            async with ClaudeSDKClient(options) as client:
                await client.query(context.input_text)
                async for message in client.receive_response():
                    if isinstance(message, AssistantMessage):
                        session_id = message.session_id or session_id
                        await report_session(message.session_id or "")
                        emitted = True
                        text = await self._emit_blocks(message, emit)
                        if text:
                            final_text = text
                    elif isinstance(message, UserMessage):
                        await self._emit_tool_results(message, emit)
                        emitted = True
                    elif isinstance(message, ResultMessage):
                        session_id = message.session_id or session_id
                        await report_session(message.session_id or "")
                        if message.is_error:
                            return (
                                AgentRunResult(
                                    status="failed",
                                    final_text=final_text,
                                    error=message.result or "Claude Code 执行失败",
                                    session_id=session_id,
                                ),
                                emitted,
                            )
                        if message.result:
                            final_text = message.result
        except asyncio.CancelledError:
            raise
        except Exception as error:
            return (
                AgentRunResult(
                    status="failed",
                    final_text=final_text,
                    error=str(error) or "Claude Code 会话中断",
                    session_id=session_id,
                ),
                emitted,
            )
        return (
            AgentRunResult(status="completed", final_text=final_text, session_id=session_id),
            emitted,
        )

    def _permission_handler(self, ask: AskUser):
        """同时处理 AskUserQuestion 与工具权限。"""

        async def handler(tool_name: str, input_data: dict, permission):
            """把原生请求交给平台界面回答，handoff 工具直接放行。"""
            if tool_name == HANDOFF_TOOL:
                return PermissionResultAllow()
            if tool_name == "AskUserQuestion":
                return await self._ask_questions(ask, input_data)
            return await self._ask_permission(ask, tool_name, input_data, permission)

        return handler

    def _approval_only(self, ask: AskUser):
        """节点禁止提问时只转发工具权限，提问直接拒绝。"""

        async def handler(tool_name: str, input_data: dict, permission):
            """拒绝提问并按权限模式处理其他工具。"""
            if tool_name == HANDOFF_TOOL:
                return PermissionResultAllow()
            if tool_name == "AskUserQuestion":
                return PermissionResultDeny(message="该节点不允许向用户提问")
            return await self._ask_permission(ask, tool_name, input_data, permission)

        return handler

    def _question_only(self, ask: AskUser):
        """全自动模式下保留原生提问，其余工具直接放行。"""

        async def handler(tool_name: str, input_data: dict, permission):
            """只处理提问，工具权限交给 CLI 自动执行。"""
            if tool_name == "AskUserQuestion":
                return await self._ask_questions(ask, input_data)
            return PermissionResultAllow()

        return handler

    async def _ask_questions(self, ask: AskUser, input_data: dict):
        """把 Claude 的一组问题逐个转为运行时请求。"""
        answers: dict[str, str] = {}
        for question in input_data.get("questions", []):
            options = [
                RuntimeOption(
                    id=str(index),
                    label=str(option.get("label", "")),
                    description=str(option.get("description", "")),
                )
                for index, option in enumerate(question.get("options", []))
            ]
            answer = await ask(
                SessionRequest(
                    request_id=f"claude-ask-{uuid4()}",
                    kind="question",
                    prompt=str(question.get("question", "请补充信息")),
                    options=options,
                    multiple=bool(question.get("multiSelect", False)),
                )
            )
            values = [*answer.answers, answer.text] if answer.text else list(answer.answers)
            answers[str(question.get("question", ""))] = ", ".join(values)
        return PermissionResultAllow(updated_input={**input_data, "answers": answers})

    async def _ask_permission(self, ask: AskUser, tool_name: str, input_data: dict, permission):
        """把工具权限请求交给界面选择允许、拒绝或本会话允许。"""
        detail = json.dumps(input_data, ensure_ascii=False)[:500]
        answer = await ask(
            SessionRequest(
                request_id=f"claude-permission-{uuid4()}",
                kind="permission",
                prompt=f"Claude Code 请求使用 {tool_name}：{detail}",
                options=[
                    RuntimeOption(id="allow", label="允许"),
                    RuntimeOption(id="allow_for_session", label="本会话允许"),
                    RuntimeOption(id="deny", label="拒绝"),
                ],
                allow_custom=False,
            )
        )
        action = answer.action or (answer.answers[0] if answer.answers else "deny")
        if action == "allow":
            return PermissionResultAllow()
        if action == "allow_for_session":
            return PermissionResultAllow(updated_permissions=permission.suggestions)
        return PermissionResultDeny(message="用户拒绝了该工具调用")

    async def _emit_blocks(self, message: AssistantMessage, emit: EmitMessage) -> str:
        """把助手文本和工具调用转换为运行消息。"""
        texts: list[str] = []
        for block in message.content:
            if isinstance(block, TextBlock):
                if block.text.strip():
                    texts.append(block.text)
                    await emit(AgentMessage(role="assistant", content=block.text))
            elif isinstance(block, ToolUseBlock):
                await emit(
                    AgentMessage(
                        role="assistant",
                        content="",
                        tool_name=block.name,
                        tool_call_id=block.id,
                        tool_calls=[{"id": block.id, "name": block.name, "input": block.input}],
                    )
                )
        return "\n".join(texts)

    async def _emit_tool_results(self, message: UserMessage, emit: EmitMessage) -> None:
        """把用户消息中的工具结果转发为 tool 消息。"""
        for block in message.content:
            if isinstance(block, ToolResultBlock):
                content = block.content if isinstance(block.content, str) else str(block.content)
                await emit(
                    AgentMessage(
                        role="tool",
                        content=content,
                        tool_call_id=block.tool_use_id,
                    )
                )


def _resume_missing(result: AgentRunResult) -> bool:
    """判断失败是否由原生会话不存在或无法恢复导致。"""
    if result.status != "failed":
        return False
    text = result.error.lower()
    if "no conversation found" in text:
        return True
    return "session" in text and any(
        marker in text for marker in ("not found", "does not exist", "invalid", "could not find")
    )
