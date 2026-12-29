# 构建 Claude Code CLI 命令、解析流消息并应答控制消息与 MCP 请求。
# @author tianjun
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

MCP_SERVER_NAME = "asomforge"
HANDOFF_TOOL_NAME = "handoff"
HANDOFF_TOOL_DESCRIPTION = "向下游节点提出一次交接；可多次调用，同一目标以最后一次为准。"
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

HandoffCall = Callable[[dict], Awaitable[tuple[str, bool]]]


@dataclass(frozen=True)
class CliOptions:
    """描述一次 Claude CLI 调用的模型、提示、权限与工具选项。"""

    model: str = ""
    append_system_prompt: str = ""
    blank_system_prompt: bool = False
    permission_mode: str = "default"
    permission_callback: bool = False
    resume: str = ""
    skills: tuple[str, ...] | None = None
    setting_sources: tuple[str, ...] | None = None
    allowed_tools: tuple[str, ...] = ()
    mcp_handoff: bool = False
    max_turns: int | None = None


def build_command(cli_path: str, options: CliOptions) -> list[str]:
    """把调用选项转换为 Claude CLI 命令行参数列表。"""
    command = [
        cli_path,
        "--output-format",
        "stream-json",
        "--verbose",
        "--input-format",
        "stream-json",
    ]
    if options.blank_system_prompt:
        command.append("--system-prompt=")
    elif options.append_system_prompt:
        command.append(f"--append-system-prompt={options.append_system_prompt}")
    if options.model:
        command.append(f"--model={options.model}")
    if options.permission_callback:
        command.append("--permission-prompt-tool=stdio")
    command.append(f"--permission-mode={options.permission_mode}")
    if options.resume:
        command.append(f"--resume={options.resume}")
    allowed = list(options.allowed_tools)
    if options.skills is not None:
        for name in options.skills:
            rule = f"Skill({name})"
            if rule not in allowed:
                allowed.append(rule)
    if allowed:
        command.append(f"--allowedTools={','.join(allowed)}")
    if options.max_turns is not None:
        command.append(f"--max-turns={options.max_turns}")
    if options.mcp_handoff:
        mcp_config = {
            "mcpServers": {
                MCP_SERVER_NAME: {"type": "sdk", "name": MCP_SERVER_NAME, "version": "1.0.0"}
            }
        }
        command.extend(["--mcp-config", json.dumps(mcp_config, ensure_ascii=False)])
    setting_sources = options.setting_sources
    if setting_sources is None and options.skills is not None:
        setting_sources = ("user", "project")
    if setting_sources is not None:
        command.append(f"--setting-sources={','.join(setting_sources)}")
    return command


@dataclass(frozen=True)
class ToolCall:
    """描述助手消息中的一次工具调用。"""

    id: str
    name: str
    input: dict


@dataclass(frozen=True)
class ToolResult:
    """描述用户消息中返回的一次工具结果。"""

    tool_use_id: str
    content: str


@dataclass(frozen=True)
class ResultOutcome:
    """描述 result 帧的成败、结果文本与会话标识。"""

    is_error: bool
    result: str
    session_id: str


def user_message(text: str) -> dict:
    """构造写入 CLI 标准输入的一帧用户消息。"""
    return {
        "type": "user",
        "session_id": "",
        "message": {"role": "user", "content": text},
        "parent_tool_use_id": None,
    }


def frame_session_id(frame: dict) -> str:
    """从流消息帧提取顶层会话 ID，缺失时返回空串。"""
    return str(frame.get("session_id") or "")


def _message_content(frame: dict) -> object:
    """安全读取消息帧中的 message.content，缺失或结构异常时返回 None。"""
    message = frame.get("message")
    return message.get("content") if isinstance(message, dict) else None


def assistant_content(frame: dict) -> tuple[list[str], list[ToolCall]]:
    """从 assistant 帧提取文本片段与工具调用，消息结构不合法时抛错。"""
    content = _message_content(frame)
    if not isinstance(content, list):
        raise ValueError("assistant 消息格式不合法")
    texts: list[str] = []
    tools: list[ToolCall] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "text":
            texts.append(str(block.get("text", "")))
        elif block_type == "tool_use":
            tool_input = block.get("input")
            tools.append(
                ToolCall(
                    id=str(block.get("id", "")),
                    name=str(block.get("name", "")),
                    input=tool_input if isinstance(tool_input, dict) else {},
                )
            )
    return texts, tools


def tool_results(frame: dict) -> list[ToolResult]:
    """从 user 帧提取工具结果块，内容不是列表时返回空列表。"""
    content = _message_content(frame)
    if not isinstance(content, list):
        return []
    results: list[ToolResult] = []
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_result":
            continue
        block_content = block.get("content")
        results.append(
            ToolResult(
                tool_use_id=str(block.get("tool_use_id", "")),
                content=block_content if isinstance(block_content, str) else str(block_content),
            )
        )
    return results


def result_outcome(frame: dict) -> ResultOutcome:
    """从 result 帧读取成败、结果文本与会话 ID，缺失字段给默认值。"""
    return ResultOutcome(
        is_error=bool(frame.get("is_error")),
        result=str(frame.get("result") or ""),
        session_id=frame_session_id(frame),
    )


def initialize_request(request_id: str, skills: tuple[str, ...] | None) -> dict:
    """构造 initialize 控制请求，仅在显式给出 Skill 列表时携带 skills 字段。"""
    request: dict = {"subtype": "initialize", "hooks": None}
    if skills is not None:
        request["skills"] = list(skills)
    return {"type": "control_request", "request_id": request_id, "request": request}


def control_success(request_id: str, response: dict) -> dict:
    """构造成功控制应答，携带请求 ID 与响应负载。"""
    return {
        "type": "control_response",
        "response": {"subtype": "success", "request_id": request_id, "response": response},
    }


def control_error(request_id: str, error: str) -> dict:
    """构造失败控制应答，携带请求 ID 与错误文本。"""
    return {
        "type": "control_response",
        "response": {"subtype": "error", "request_id": request_id, "error": error},
    }


def permission_allow(updated_input: dict, updated_permissions: list[dict] | None = None) -> dict:
    """构造允许权限的回执，可选附带更新后的权限规则。"""
    payload: dict = {"behavior": "allow", "updatedInput": updated_input}
    if updated_permissions is not None:
        payload["updatedPermissions"] = updated_permissions
    return payload


def permission_deny(message: str) -> dict:
    """构造拒绝权限的回执，附带拒绝原因。"""
    return {"behavior": "deny", "message": message}


def _jsonrpc_result(msg_id: object, result: dict) -> dict:
    """用给定标识与结果组装 JSON-RPC 成功响应。"""
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _jsonrpc_error(msg_id: object, code: int, message: str) -> dict:
    """用给定标识、错误码与文本组装 JSON-RPC 错误响应。"""
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


async def handle_mcp_message(
    server_name: str, message: dict, handoff: HandoffCall | None
) -> dict | None:
    """应答 MCP 服务器的 JSON-RPC 请求，工具调用交给 handoff 回调处理。"""
    msg_id = message.get("id")
    if server_name != MCP_SERVER_NAME:
        return _jsonrpc_error(msg_id, -32601, f"Server '{server_name}' not found")
    method = message.get("method")
    if not method:
        return None
    if method == "initialize":
        params = message.get("params") or {}
        protocol_version = params.get("protocolVersion") or "2025-06-18"
        return _jsonrpc_result(
            msg_id,
            {
                "protocolVersion": protocol_version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": MCP_SERVER_NAME, "version": "1.0.0"},
            },
        )
    if method == "ping":
        return _jsonrpc_result(msg_id, {})
    if method == "tools/list":
        tools = [
            {
                "name": HANDOFF_TOOL_NAME,
                "description": HANDOFF_TOOL_DESCRIPTION,
                "inputSchema": HANDOFF_SCHEMA,
            }
        ]
        return _jsonrpc_result(msg_id, {"tools": tools})
    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        if name != HANDOFF_TOOL_NAME:
            return _jsonrpc_error(msg_id, -32602, f"Unknown tool: {name}")
        if handoff is None:
            return _jsonrpc_result(
                msg_id,
                {"content": [{"type": "text", "text": "当前节点无需交接"}], "isError": True},
            )
        text, is_error = await handoff(params.get("arguments") or {})
        return _jsonrpc_result(
            msg_id, {"content": [{"type": "text", "text": text}], "isError": is_error}
        )
    if method.startswith("notifications/") and msg_id is None:
        return None
    if msg_id is not None:
        return _jsonrpc_error(msg_id, -32601, f"Method not found: {method}")
    return None
