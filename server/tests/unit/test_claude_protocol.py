# 验证 Claude CLI 命令构建、流消息解析、控制消息与 MCP 应答。
# @author tianjun
import json

import pytest

from asomforge.adapters.claude.protocol import (
    HANDOFF_SCHEMA,
    HANDOFF_TOOL_DESCRIPTION,
    HANDOFF_TOOL_NAME,
    MCP_SERVER_NAME,
    CliOptions,
    ResultOutcome,
    ToolCall,
    ToolResult,
    assistant_content,
    build_command,
    control_error,
    control_success,
    frame_session_id,
    handle_mcp_message,
    initialize_request,
    permission_allow,
    permission_deny,
    result_outcome,
    tool_results,
    user_message,
)


def test_build_command_session_options():
    options = CliOptions(
        model="opus",
        append_system_prompt="-你是节点提示",
        permission_mode="default",
        permission_callback=True,
        resume="sid-1",
        skills=("alpha", "beta"),
        allowed_tools=("mcp__asomforge__handoff",),
        mcp_handoff=True,
    )
    command = build_command("claude.exe", options)
    assert command[:7] == [
        "claude.exe",
        "--output-format",
        "stream-json",
        "--verbose",
        "--input-format",
        "stream-json",
        "--append-system-prompt=-你是节点提示",
    ]
    assert "--model=opus" in command
    assert "--permission-prompt-tool=stdio" in command
    assert "--permission-mode=default" in command
    assert "--resume=sid-1" in command
    assert "--allowedTools=mcp__asomforge__handoff,Skill(alpha),Skill(beta)" in command
    assert "--setting-sources=user,project" in command
    assert "--session-id" not in " ".join(command)
    index = command.index("--mcp-config")
    assert json.loads(command[index + 1]) == {
        "mcpServers": {"asomforge": {"type": "sdk", "name": "asomforge", "version": "1.0.0"}}
    }


def test_build_command_smoke_options():
    options = CliOptions(
        blank_system_prompt=True,
        permission_mode="bypassPermissions",
        setting_sources=(),
        skills=(),
        max_turns=1,
    )
    command = build_command("claude.exe", options)
    assert "--system-prompt=" in command
    assert "--max-turns=1" in command
    assert "--permission-mode=bypassPermissions" in command
    assert "--setting-sources=" in command
    assert not any(item.startswith("--append-system-prompt") for item in command)
    assert not any(item.startswith("--allowedTools") for item in command)
    assert "--mcp-config" not in command
    assert "--permission-prompt-tool=stdio" not in command


def test_build_command_without_skills_has_no_skill_rules_or_setting_sources():
    command = build_command("claude.exe", CliOptions(model="", permission_mode="default"))
    assert not any(item.startswith("--allowedTools") for item in command)
    assert not any(item.startswith("--setting-sources") for item in command)
    assert not any(item.startswith("--model") for item in command)
    assert not any(item.startswith("--resume") for item in command)


def test_mcp_constants():
    assert MCP_SERVER_NAME == "asomforge"
    assert HANDOFF_TOOL_NAME == "handoff"
    assert HANDOFF_TOOL_DESCRIPTION
    assert HANDOFF_SCHEMA["required"] == ["target", "summary"]


def test_user_message_shape():
    assert user_message("你好") == {
        "type": "user",
        "session_id": "",
        "message": {"role": "user", "content": "你好"},
        "parent_tool_use_id": None,
    }


def test_assistant_content_extracts_text_and_tool_use():
    frame = {
        "type": "assistant",
        "session_id": "s1",
        "message": {
            "content": [
                {"type": "text", "text": "先看看"},
                {"type": "thinking", "thinking": "内部"},
                {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}},
                {"type": "text", "text": "再继续"},
            ]
        },
    }
    texts, tools = assistant_content(frame)
    assert texts == ["先看看", "再继续"]
    assert tools == [ToolCall(id="t1", name="Bash", input={"command": "ls"})]
    assert frame_session_id(frame) == "s1"


def test_assistant_content_rejects_malformed():
    with pytest.raises(ValueError):
        assistant_content({"type": "assistant", "message": {"content": "不是列表"}})


def test_assistant_content_rejects_null_message():
    with pytest.raises(ValueError):
        assistant_content({"type": "assistant", "message": None})


def test_tool_results_parse_content_variants():
    frame = {
        "type": "user",
        "message": {
            "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "ok"},
                {
                    "type": "tool_result",
                    "tool_use_id": "t2",
                    "content": [{"type": "text", "text": "块"}],
                },
                {"type": "text", "text": "旁注"},
            ]
        },
    }
    assert tool_results(frame) == [
        ToolResult(tool_use_id="t1", content="ok"),
        ToolResult(tool_use_id="t2", content="[{'type': 'text', 'text': '块'}]"),
    ]
    assert tool_results({"type": "user", "message": None}) == []


def test_result_outcome_success_and_error():
    ok = result_outcome({"type": "result", "is_error": False, "result": "完成", "session_id": "s2"})
    assert ok == ResultOutcome(is_error=False, result="完成", session_id="s2")
    bad = result_outcome(
        {"type": "result", "is_error": True, "result": "No conversation found", "session_id": ""}
    )
    assert bad.is_error and bad.result == "No conversation found" and bad.session_id == ""


def test_result_outcome_tolerates_missing_fields():
    outcome = result_outcome({"type": "result"})
    assert outcome == ResultOutcome(is_error=False, result="", session_id="")


async def test_initialize_request_includes_skills_only_when_list():
    with_skills = initialize_request("req-1", ("alpha",))
    assert with_skills == {
        "type": "control_request",
        "request_id": "req-1",
        "request": {"subtype": "initialize", "hooks": None, "skills": ["alpha"]},
    }
    without = initialize_request("req-2", None)
    assert without["request"] == {"subtype": "initialize", "hooks": None}


def test_control_and_permission_payloads():
    assert control_success("r1", {"behavior": "allow"}) == {
        "type": "control_response",
        "response": {"subtype": "success", "request_id": "r1", "response": {"behavior": "allow"}},
    }
    assert control_error("r1", "坏了") == {
        "type": "control_response",
        "response": {"subtype": "error", "request_id": "r1", "error": "坏了"},
    }
    assert permission_allow({"command": "ls"}) == {
        "behavior": "allow",
        "updatedInput": {"command": "ls"},
    }
    suggestions = [{"type": "addRules", "rules": [], "behavior": "allow", "destination": "session"}]
    assert permission_allow({"command": "ls"}, suggestions) == {
        "behavior": "allow",
        "updatedInput": {"command": "ls"},
        "updatedPermissions": suggestions,
    }
    assert permission_deny("拒绝") == {"behavior": "deny", "message": "拒绝"}


async def test_mcp_message_initialize_list_and_call():
    async def handoff(args: dict):
        return f"已交接给 {args.get('target')}", False

    init = await handle_mcp_message(
        "asomforge",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {}},
        },
        handoff,
    )
    assert init == {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "asomforge", "version": "1.0.0"},
        },
    }
    assert (
        await handle_mcp_message(
            "asomforge", {"jsonrpc": "2.0", "method": "notifications/initialized"}, handoff
        )
        is None
    )
    listed = await handle_mcp_message(
        "asomforge", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, handoff
    )
    assert listed["result"]["tools"] == [
        {
            "name": "handoff",
            "description": HANDOFF_TOOL_DESCRIPTION,
            "inputSchema": HANDOFF_SCHEMA,
        }
    ]
    called = await handle_mcp_message(
        "asomforge",
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "handoff", "arguments": {"target": "b"}},
        },
        handoff,
    )
    assert called == {
        "jsonrpc": "2.0",
        "id": 3,
        "result": {"content": [{"type": "text", "text": "已交接给 b"}], "isError": False},
    }


async def test_mcp_message_errors():
    async def failing(args: dict):
        return "目标不存在", True

    failed = await handle_mcp_message(
        "asomforge",
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "handoff", "arguments": {}},
        },
        failing,
    )
    assert failed["result"]["isError"] is True
    unknown_tool = await handle_mcp_message(
        "asomforge",
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "other", "arguments": {}},
        },
        failing,
    )
    assert unknown_tool["error"]["code"] == -32602
    unknown_method = await handle_mcp_message(
        "asomforge", {"jsonrpc": "2.0", "id": 6, "method": "prompts/list"}, failing
    )
    assert unknown_method["error"]["code"] == -32601
    unknown_server = await handle_mcp_message(
        "nope", {"jsonrpc": "2.0", "id": 7, "method": "tools/list"}, failing
    )
    assert unknown_server["error"]["code"] == -32601
    no_handoff = await handle_mcp_message(
        "asomforge",
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {"name": "handoff", "arguments": {}},
        },
        None,
    )
    assert no_handoff["result"]["isError"] is True
    assert no_handoff["result"]["content"][0]["text"] == "当前节点无需交接"


async def test_mcp_message_ping_and_defaults():
    ping = await handle_mcp_message(
        "asomforge", {"jsonrpc": "2.0", "id": 9, "method": "ping"}, None
    )
    assert ping == {"jsonrpc": "2.0", "id": 9, "result": {}}
    init = await handle_mcp_message(
        "asomforge", {"jsonrpc": "2.0", "id": 10, "method": "initialize"}, None
    )
    assert init["result"]["protocolVersion"] == "2025-06-18"
    unknown_notification = await handle_mcp_message(
        "asomforge", {"jsonrpc": "2.0", "method": "prompts/list"}, None
    )
    assert unknown_notification is None
