# 模拟 Claude Code CLI 的行分隔 JSON 控制协议，供客户端集成测试使用。
# @author tianjun
import json
import os
import sys
import time

SCENARIO = os.environ.get("FAKE_CLAUDE_SCENARIO", "normal")
PIDFILE = os.environ.get("FAKE_CLAUDE_PIDFILE", "")
SUGGESTIONS = [{"type": "addRules", "rules": [], "behavior": "allow", "destination": "session"}]
BASH_INPUT = {"command": "ls"}
ASK_INPUT = {
    "questions": [
        {"question": "选哪个？", "options": [{"label": "A"}, {"label": "B"}], "multiSelect": False}
    ]
}
MCP_MESSAGES = [
    (
        "ctl-m1",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {}},
        },
    ),
    ("ctl-m2", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
    (
        "ctl-m3",
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "handoff",
                "arguments": {"target": "b", "summary": "下游接手", "inputs": ["补充"]},
            },
        },
    ),
]


def emit(obj):
    """以一行 UTF-8 JSON 写出对象并立即刷新标准输出。"""
    data = json.dumps(obj, ensure_ascii=False) + "\n"
    sys.stdout.buffer.write(data.encode("utf-8"))
    sys.stdout.buffer.flush()


def fail(message):
    """向标准错误写出协议错误并以状态码 1 退出。"""
    sys.stderr.buffer.write((message + "\n").encode("utf-8"))
    sys.stderr.buffer.flush()
    sys.exit(1)


def read_line():
    """读取一行标准输入并解析为 JSON，遇到 EOF 时正常退出。"""
    raw = sys.stdin.buffer.readline()
    if not raw:
        sys.exit(0)
    return json.loads(raw.decode("utf-8"))


def wait_response(request_id):
    """跳过其它输入行直到收到指定请求 ID 的控制应答并返回其 response 对象。"""
    while True:
        message = read_line()
        if message.get("type") != "control_response":
            continue
        response = message.get("response") or {}
        if response.get("request_id") == request_id:
            return response


def control_success(request_id, payload):
    """构造 initialize 的成功控制应答。"""
    return {
        "type": "control_response",
        "response": {"subtype": "success", "request_id": request_id, "response": payload},
    }


def control_request(request_id, request):
    """构造一条控制请求帧。"""
    return {"type": "control_request", "request_id": request_id, "request": request}


def can_use_tool_request(request_id, tool_name, tool_input):
    """构造带权限建议的 can_use_tool 控制请求。"""
    return control_request(
        request_id,
        {
            "subtype": "can_use_tool",
            "tool_name": tool_name,
            "input": tool_input,
            "permission_suggestions": SUGGESTIONS,
            "tool_use_id": "tu1",
        },
    )


def assistant_frame(content, session_id):
    """构造携带内容块的 assistant 帧。"""
    return {
        "type": "assistant",
        "message": {"role": "assistant", "content": content},
        "session_id": session_id,
    }


def user_frame(content, session_id):
    """构造携带工具结果的 user 帧。"""
    return {
        "type": "user",
        "message": {"role": "user", "content": content},
        "session_id": session_id,
    }


def result_frame(result, session_id, is_error=False):
    """构造结束本回合的 result 帧。"""
    return {
        "type": "result",
        "subtype": "error_during_execution" if is_error else "success",
        "is_error": is_error,
        "result": result,
        "session_id": session_id,
    }


def response_payload(response):
    """取成功控制应答的负载，失败应答原样返回整个应答对象。"""
    if response.get("subtype") == "error":
        return response
    return response.get("response") or {}


def scenario_normal():
    """输出助手文本、工具结果与成功结果帧。"""
    emit(
        assistant_frame(
            [
                {"type": "text", "text": "开始"},
                {"type": "tool_use", "id": "tu1", "name": "Bash", "input": BASH_INPUT},
            ],
            "sess-1",
        )
    )
    emit(
        user_frame([{"type": "tool_result", "tool_use_id": "tu1", "content": "工具结果"}], "sess-1")
    )
    emit(result_frame("完成", "sess-1"))


def scenario_large():
    """输出超长文本助手帧以验证大行读取。"""
    emit(assistant_frame([{"type": "text", "text": "x" * 200000}], "sess-l"))
    emit(result_frame("大消息完成", "sess-l"))


def scenario_hang():
    """记录子进程 PID 后长时间睡眠，供取消测试使用。"""
    if PIDFILE:
        with open(PIDFILE, "w", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))
    time.sleep(120)


def scenario_crash():
    """向标准错误写出登录失败后以状态码 2 退出。"""
    sys.stderr.buffer.write(b"boom: not logged in\n")
    sys.stderr.buffer.flush()
    sys.exit(2)


def scenario_crash_before_init():
    """不应答 initialize 握手，直接向标准错误写出原因并以状态码 2 退出。"""
    sys.stderr.buffer.write(b"boom before init\n")
    sys.stderr.buffer.flush()
    sys.exit(2)


def scenario_garbage():
    """在握手之后向标准输出写入一行无法解析的超长非 JSON 文本。"""
    sys.stdout.buffer.write(b"garbage output " + b"x" * 500 + b"\n")
    sys.stdout.buffer.flush()


def scenario_permission():
    """发出 Bash 权限询问并把应答负载序列化为结果文本。"""
    emit(
        assistant_frame(
            [{"type": "tool_use", "id": "tu1", "name": "Bash", "input": BASH_INPUT}],
            "sess-1",
        )
    )
    emit(can_use_tool_request("ctl-1", "Bash", BASH_INPUT))
    payload = response_payload(wait_response("ctl-1"))
    emit(result_frame(json.dumps(payload, ensure_ascii=False), "sess-1"))


def scenario_ask():
    """发出提问控制请求并把允许后的 updatedInput 序列化为结果文本。"""
    emit(
        assistant_frame(
            [{"type": "tool_use", "id": "tu1", "name": "AskUserQuestion", "input": ASK_INPUT}],
            "sess-1",
        )
    )
    emit(can_use_tool_request("ctl-1", "AskUserQuestion", ASK_INPUT))
    response = wait_response("ctl-1")
    payload = response_payload(response)
    if response.get("subtype") != "error":
        payload = payload.get("updatedInput", {})
    emit(result_frame(json.dumps(payload, ensure_ascii=False), "sess-1"))


def scenario_unsupported():
    """发出未支持的 hook_callback 请求并把完整应答对象作为结果文本输出。"""
    emit(control_request("ctl-u", {"subtype": "hook_callback"}))
    response = wait_response("ctl-u")
    emit(result_frame(json.dumps(response, ensure_ascii=False), "sess-1"))


def scenario_handoff():
    """依次发出三条 MCP 控制请求并汇总 mcp_response 作为结果文本。"""
    responses = []
    for request_id, message in MCP_MESSAGES:
        emit(
            control_request(
                request_id,
                {"subtype": "mcp_message", "server_name": "asomforge", "message": message},
            )
        )
        response = wait_response(request_id)
        responses.append((response.get("response") or {}).get("mcp_response"))
    emit(result_frame(json.dumps(responses, ensure_ascii=False), "sess-1"))


def scenario_resume_missing():
    """带 --resume 参数时报会话不存在，否则输出新会话消息与结果。"""
    if any(arg.startswith("--resume=") for arg in sys.argv):
        emit(result_frame("No conversation found with session ID: old", "old", is_error=True))
        return
    emit(assistant_frame([{"type": "text", "text": "新会话"}], "sess-new"))
    emit(result_frame("恢复后完成", "sess-new"))


def scenario_smoke_ok():
    """输出试运行成功的固定结果文本。"""
    emit(result_frame("ASOMFORGE_RUNTIME_OK", "s1"))


def scenario_smoke_error():
    """输出试运行认证失败的错误结果。"""
    emit(result_frame("认证失败", "s1", is_error=True))


SCENARIOS = {
    "normal": scenario_normal,
    "large": scenario_large,
    "hang": scenario_hang,
    "crash": scenario_crash,
    "garbage": scenario_garbage,
    "permission": scenario_permission,
    "ask": scenario_ask,
    "unsupported": scenario_unsupported,
    "handoff": scenario_handoff,
    "resume_missing": scenario_resume_missing,
    "smoke_ok": scenario_smoke_ok,
    "smoke_error": scenario_smoke_error,
}


def main():
    """完成 initialize 握手并读取用户消息后执行指定场景。"""
    if SCENARIO == "crash_before_init":
        scenario_crash_before_init()
        return
    first = read_line()
    request = first.get("request") or {}
    if first.get("type") != "control_request" or request.get("subtype") != "initialize":
        fail("expected initialize control_request")
    emit(control_success(first.get("request_id"), {"commands": []}))
    message = read_line()
    if message.get("type") != "user":
        fail("expected user message")
    scenario = SCENARIOS.get(SCENARIO)
    if scenario is None:
        fail(f"unknown scenario: {SCENARIO}")
    scenario()


if __name__ == "__main__":
    main()
