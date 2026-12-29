# 直接驱动本机 Claude Code CLI 执行节点与对话，提供 handoff 工具并转发原生请求。
# @author tianjun
import asyncio
import json
from uuid import uuid4

from asomforge.adapters.claude.client import ClaudeCliSession, PermissionHandler
from asomforge.adapters.claude.detect import NOT_FOUND_MESSAGE, locate_claude
from asomforge.adapters.claude.protocol import (
    HANDOFF_TOOL_NAME,
    MCP_SERVER_NAME,
    CliOptions,
    HandoffCall,
    assistant_content,
    frame_session_id,
    permission_allow,
    permission_deny,
    result_outcome,
    tool_results,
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

HANDOFF_TOOL = f"mcp__{MCP_SERVER_NAME}__{HANDOFF_TOOL_NAME}"
RESUME_NOTICE = "原会话无法恢复，已自动开启新的会话继续执行。"


class ClaudeSessionRunner:
    """把节点上下文交给 Claude Code 原生会话执行。"""

    def __init__(self, executable_path: str = "", default_model: str = ""):
        """保存 CLI 路径和默认模型；空模型交给 CLI 决定。"""
        self.executable_path = executable_path
        self.default_model = default_model

    async def run(self, context: NodeContext, emit: EmitMessage, ask: AskUser) -> AgentRunResult:
        """启动 Claude Code CLI 会话并流式转发消息，恢复失败时自动新开会话。"""
        cli_path = locate_claude(self.executable_path)
        if not cli_path:
            return AgentRunResult(status="failed", error=NOT_FOUND_MESSAGE)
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
        handoff = self._handoff_handler(context) if context.propose_handoff is not None else None
        allowed = (HANDOFF_TOOL,) if handoff is not None else ()

        def options_for(resume: str) -> CliOptions:
            """构造指定恢复会话的 CLI 调用选项。"""
            return CliOptions(
                model=context.model or self.default_model,
                append_system_prompt=context.system_prompt,
                permission_mode=permission_mode,
                permission_callback=can_use_tool is not None,
                resume=resume or "",
                skills=tuple(skill_names),
                allowed_tools=allowed,
                mcp_handoff=handoff is not None,
            )

        result, emitted = await self._run_once(
            cli_path, options_for(context.session_id), context, emit, can_use_tool, handoff
        )
        if context.session_id and not emitted and _resume_missing(result):
            await emit(AgentMessage(role="system", content=RESUME_NOTICE))
            result, _ = await self._run_once(
                cli_path, options_for(""), context, emit, can_use_tool, handoff
            )
        return result

    def _handoff_handler(self, context: NodeContext) -> HandoffCall:
        """创建把 handoff 工具调用写回运行引擎的回调。"""

        async def handle(args: dict) -> tuple[str, bool]:
            """解析工具参数并向运行引擎提交一次交接建议。"""
            target = str(args.get("target", "")).strip()
            summary = str(args.get("summary", "")).strip()
            raw_inputs = args.get("inputs") or []
            if isinstance(raw_inputs, str):
                raw_inputs = [raw_inputs]
            inputs = [str(item).strip() for item in raw_inputs if str(item).strip()]
            try:
                message = await context.propose_handoff(target, summary, inputs)
            except ValueError as error:
                return str(error), True
            return message, False

        return handle

    async def _run_once(
        self,
        cli_path: str,
        options: CliOptions,
        context: NodeContext,
        emit: EmitMessage,
        permission_handler: PermissionHandler | None,
        handoff: HandoffCall | None,
    ) -> tuple[AgentRunResult, bool]:
        """执行一次 CLI 会话并返回结论与是否已产生原生消息。"""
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

        session = ClaudeCliSession(
            cli_path,
            context.workspace_path,
            options,
            permission_handler=permission_handler,
            handoff=handoff,
        )
        try:
            await session.start()
            await session.initialize()
            await session.send_user_message(context.input_text)
            async for frame in session.read():
                frame_type = frame.get("type")
                if frame_type == "assistant":
                    sid = frame_session_id(frame)
                    if sid:
                        session_id = sid
                        await report_session(sid)
                    texts, tools = assistant_content(frame)
                    emitted = True
                    parts: list[str] = []
                    for text in texts:
                        if text.strip():
                            parts.append(text)
                            await emit(AgentMessage(role="assistant", content=text))
                    joined = "\n".join(parts)
                    if joined:
                        final_text = joined
                    for tool in tools:
                        tool_calls = [{"id": tool.id, "name": tool.name, "input": tool.input}]
                        await emit(
                            AgentMessage(
                                role="assistant",
                                content="",
                                tool_name=tool.name,
                                tool_call_id=tool.id,
                                tool_calls=tool_calls,
                            )
                        )
                elif frame_type == "user":
                    for item in tool_results(frame):
                        await emit(
                            AgentMessage(
                                role="tool",
                                content=item.content,
                                tool_call_id=item.tool_use_id,
                            )
                        )
                    emitted = True
                elif frame_type == "result":
                    outcome = result_outcome(frame)
                    if outcome.session_id:
                        session_id = outcome.session_id
                        await report_session(outcome.session_id)
                    if outcome.is_error:
                        return (
                            AgentRunResult(
                                status="failed",
                                final_text=final_text,
                                error=outcome.result or "Claude Code 执行失败",
                                session_id=session_id,
                            ),
                            emitted,
                        )
                    if outcome.result:
                        final_text = outcome.result
                    return (
                        AgentRunResult(
                            status="completed",
                            final_text=final_text,
                            session_id=session_id,
                        ),
                        emitted,
                    )
            detail = session.stderr_tail().strip()
            error = detail[:1000] if detail else "Claude Code 会话异常退出"
            return (
                AgentRunResult(
                    status="failed",
                    final_text=final_text,
                    error=error,
                    session_id=session_id,
                ),
                emitted,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            detail = str(error) or "Claude Code 会话中断"
            tail = session.stderr_tail().strip()
            error_text = f"{detail}\n{tail[:1000]}" if tail and tail not in detail else detail
            return (
                AgentRunResult(
                    status="failed",
                    final_text=final_text,
                    error=error_text,
                    session_id=session_id,
                ),
                emitted,
            )
        finally:
            await session.close()

    def _permission_handler(self, ask: AskUser) -> PermissionHandler:
        """同时处理 AskUserQuestion 与工具权限。"""

        async def handler(tool_name: str, input_data: dict, suggestions: list[dict]) -> dict:
            """把原生请求交给平台界面回答，handoff 工具直接放行。"""
            if tool_name == HANDOFF_TOOL:
                return permission_allow(input_data)
            if tool_name == "AskUserQuestion":
                return await self._ask_questions(ask, input_data)
            return await self._ask_permission(ask, tool_name, input_data, suggestions)

        return handler

    def _approval_only(self, ask: AskUser) -> PermissionHandler:
        """节点禁止提问时只转发工具权限，提问直接拒绝。"""

        async def handler(tool_name: str, input_data: dict, suggestions: list[dict]) -> dict:
            """拒绝提问并按权限模式处理其他工具。"""
            if tool_name == HANDOFF_TOOL:
                return permission_allow(input_data)
            if tool_name == "AskUserQuestion":
                return permission_deny("该节点不允许向用户提问")
            return await self._ask_permission(ask, tool_name, input_data, suggestions)

        return handler

    def _question_only(self, ask: AskUser) -> PermissionHandler:
        """全自动模式下保留原生提问，其余工具直接放行。"""

        async def handler(tool_name: str, input_data: dict, _suggestions: list[dict]) -> dict:
            """只处理提问，工具权限交给 CLI 自动执行。"""
            if tool_name == "AskUserQuestion":
                return await self._ask_questions(ask, input_data)
            return permission_allow(input_data)

        return handler

    async def _ask_questions(self, ask: AskUser, input_data: dict) -> dict:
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
        return permission_allow({**input_data, "answers": answers})

    async def _ask_permission(
        self, ask: AskUser, tool_name: str, input_data: dict, suggestions: list[dict]
    ) -> dict:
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
            return permission_allow(input_data)
        if action == "allow_for_session":
            return permission_allow(input_data, updated_permissions=list(suggestions))
        return permission_deny("用户拒绝了该工具调用")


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
