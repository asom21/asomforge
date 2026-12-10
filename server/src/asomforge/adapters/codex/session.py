# 通过 codex app-server 执行节点，并转发原生提问与权限审批。
# @author tianjun
import asyncio
import json
from dataclasses import dataclass, field
from uuid import uuid4

from asomforge.adapters.codex.detect import locate_codex
from asomforge.adapters.codex.transport import CodexRpc
from asomforge.adapters.skills import stage_skills
from asomforge.runner.contracts import (
    AgentMessage,
    AgentRunResult,
    NodeContext,
    RuntimeOption,
    SessionRequest,
)
from asomforge.runner.ports import AskUser, EmitMessage


@dataclass
class TurnState:
    """保存一次 Codex 回合的事件结果。"""

    emit: EmitMessage
    last_text: str = ""
    turn_id: str = ""
    status: str = "inProgress"
    error: str = ""
    done: asyncio.Future = field(default_factory=lambda: asyncio.get_running_loop().create_future())


class CodexSessionRunner:
    """把节点上下文交给 Codex 原生线程执行。"""

    def __init__(self, executable_path: str = "", default_model: str = ""):
        """保存 CLI 路径和默认模型。"""
        self.executable_path = executable_path
        self.default_model = default_model

    async def run(self, context: NodeContext, emit: EmitMessage, ask: AskUser) -> AgentRunResult:
        """启动 App Server、执行回合并返回最终文本。"""
        executable = locate_codex(self.executable_path)
        if not executable:
            return AgentRunResult(status="failed", error="未找到 Codex 可执行文件")
        stage_skills(context.platform, context.workspace_path, context.skill_files)
        state = TurnState(emit=emit)
        approval = context.permission_mode == "approval"

        async def notification(method: str, params: dict) -> None:
            """处理 Codex 通知并写入运行消息。"""
            await self._handle_notification(state, method, params)

        async def server_request(method: str, params: dict) -> dict:
            """处理 Codex 发起的提问与审批。"""
            return await self._handle_server_request(context, ask, method, params)

        rpc = CodexRpc(executable, context.workspace_path, notification, server_request)
        session_id = context.session_id
        try:
            await rpc.start()
            await rpc.request(
                "initialize",
                {
                    "clientInfo": {"name": "asomforge", "version": "0.1.0"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            await rpc.notify("initialized", {})
            thread = await self._open_thread(rpc, context, approval)
            session_id = str(thread.get("thread", {}).get("id", session_id))
            await rpc.request(
                "turn/start",
                self._turn_params(context, session_id, approval),
            )
            await self._wait_turn(rpc, state)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            return AgentRunResult(
                status="failed",
                final_text=state.last_text,
                error=str(error) or "Codex 会话中断",
                session_id=session_id,
            )
        finally:
            await rpc.close()
        if state.status == "interrupted":
            return AgentRunResult(
                status="interrupted",
                final_text=state.last_text,
                error=state.error or "Codex 回合被中断",
                session_id=session_id,
            )
        if state.status != "completed":
            return AgentRunResult(
                status="failed",
                final_text=state.last_text,
                error=state.error or "Codex 回合失败",
                session_id=session_id,
            )
        return AgentRunResult(status="completed", final_text=state.last_text, session_id=session_id)

    @staticmethod
    async def _wait_turn(rpc: CodexRpc, state: TurnState) -> None:
        """等待回合完成；协议流先关闭时按失败处理。"""
        done, _ = await asyncio.wait({state.done, rpc.closed}, return_when=asyncio.FIRST_COMPLETED)
        if state.done in done:
            return
        raise RuntimeError("Codex App Server 在回合完成前关闭")

    async def _open_thread(self, rpc: CodexRpc, context: NodeContext, approval: bool) -> dict:
        """新建或恢复 Codex 线程。"""
        model = context.model or self.default_model or None
        sandbox = "workspace-write" if approval else "danger-full-access"
        params = {
            "cwd": context.workspace_path,
            "model": model,
            "approvalPolicy": "on-request" if approval else "never",
            "sandbox": sandbox,
            "developerInstructions": context.system_prompt,
            "config": {"mcp_servers": {}},
        }
        if context.session_id:
            return await rpc.request("thread/resume", {"threadId": context.session_id, **params})
        return await rpc.request("thread/start", params)

    @staticmethod
    def _turn_params(context: NodeContext, session_id: str, approval: bool) -> dict:
        """构造回合参数，工作区写入权限与节点模式一致。"""
        policy = (
            {"type": "workspaceWrite", "writableRoots": [context.workspace_path]}
            if approval
            else {"type": "dangerFullAccess"}
        )
        return {
            "threadId": session_id,
            "input": [{"type": "text", "text": context.input_text}],
            "approvalPolicy": "on-request" if approval else "never",
            "sandboxPolicy": policy,
        }

    async def _handle_notification(self, state: TurnState, method: str, params: dict) -> None:
        """把 Codex 的条目生命周期事件映射为运行消息。"""
        if method == "turn/completed":
            turn = params.get("turn", {})
            state.status = str(turn.get("status", "failed"))
            state.error = str((turn.get("error") or {}).get("message", ""))
            if not state.done.done():
                state.done.set_result(turn)
            return
        if method not in ("item/started", "item/completed"):
            return
        item = params.get("item", {})
        kind = item.get("type")
        if method == "item/completed" and kind == "agentMessage":
            text = str(item.get("text", ""))
            if text.strip():
                state.last_text = text
                await state.emit(AgentMessage(role="assistant", content=text))
        elif method == "item/started":
            await self._emit_tool_start(state, kind, item)
        elif method == "item/completed":
            await self._emit_tool_result(state, kind, item)

    async def _emit_tool_start(self, state: TurnState, kind: str, item: dict) -> None:
        """在工具开始时记录一条调用消息。"""
        item_id = str(item.get("id", ""))
        if kind == "commandExecution":
            name, payload = "shell", {"command": item.get("command", "")}
        elif kind == "fileChange":
            name, payload = "apply_patch", {"changes": item.get("changes", [])}
        elif kind == "mcpToolCall":
            name = f"{item.get('server', 'mcp')}.{item.get('tool', '')}"
            payload = item.get("arguments", {})
        else:
            return
        await state.emit(
            AgentMessage(
                role="assistant",
                content="",
                tool_name=name,
                tool_call_id=item_id,
                tool_calls=[{"id": item_id, "name": name, "input": payload}],
            )
        )

    async def _emit_tool_result(self, state: TurnState, kind: str, item: dict) -> None:
        """在工具结束时记录一条结果消息。"""
        item_id = str(item.get("id", ""))
        content = ""
        if kind == "commandExecution":
            content = str(item.get("aggregatedOutput", ""))[:8000]
        elif kind == "fileChange":
            content = json.dumps(item.get("changes", []), ensure_ascii=False)[:4000]
        elif kind == "mcpToolCall":
            content = json.dumps(item.get("result") or item.get("error") or {}, ensure_ascii=False)[
                :4000
            ]
        else:
            return
        await state.emit(AgentMessage(role="tool", content=content, tool_call_id=item_id))

    async def _handle_server_request(
        self, context: NodeContext, ask: AskUser, method: str, params: dict
    ) -> dict:
        """回答 Codex 的提问与审批请求。"""
        if method == "item/tool/requestUserInput":
            return await self._answer_questions(context, ask, params)
        if method in (
            "item/commandExecution/requestApproval",
            "item/fileChange/requestApproval",
        ):
            return await self._answer_approval(ask, method, params)
        if method == "mcpServer/elicitation/request":
            return {"action": "decline"}
        raise RuntimeError(f"不支持的 Codex 交互请求：{method}")

    async def _answer_questions(self, context: NodeContext, ask: AskUser, params: dict) -> dict:
        """把 requestUserInput 的每个问题交给界面。"""
        answers: dict[str, dict] = {}
        for question in params.get("questions", []):
            if not context.allow_questions:
                answers[str(question.get("id"))] = {"answers": []}
                continue
            options = [
                RuntimeOption(id=str(index), label=str(option.get("label", "")))
                for index, option in enumerate(question.get("options") or [])
            ]
            answer = await ask(
                SessionRequest(
                    request_id=(
                        f"codex-question-{params.get('itemId', '')}-{question.get('id', '')}"
                    ),
                    kind="question",
                    prompt=str(question.get("question", "请补充信息")),
                    options=options,
                    allow_custom=bool(question.get("isOther", True)),
                )
            )
            values = [*answer.answers, answer.text] if answer.text else list(answer.answers)
            answers[str(question.get("id"))] = {"answers": values}
        return {"answers": answers}

    async def _answer_approval(self, ask: AskUser, method: str, params: dict) -> dict:
        """把命令或文件变更审批交给界面。"""
        if method.endswith("commandExecution/requestApproval"):
            detail = str(params.get("command", ""))
        else:
            detail = str(params.get("reason") or "Codex 请求修改工作区文件")
        answer = await ask(
            SessionRequest(
                request_id=f"codex-approval-{uuid4()}",
                kind="permission",
                prompt=f"Codex 请求执行操作：{detail}"[:800],
                options=[
                    RuntimeOption(id="allow", label="允许"),
                    RuntimeOption(id="allow_for_session", label="本会话允许"),
                    RuntimeOption(id="deny", label="拒绝"),
                ],
                allow_custom=False,
            )
        )
        action = answer.action or (answer.answers[0] if answer.answers else "deny")
        decision = {
            "allow": "accept",
            "allow_for_session": "acceptForSession",
        }.get(action, "decline")
        return {"decision": decision}
