# 验证 Claude CLI 客户端与节点执行器的握手、消息、权限应答和错误处理。
# @author tianjun
import asyncio
import json
import sys
from pathlib import Path

import psutil
import pytest

from asomforge.adapters.claude.client import ClaudeCliSession
from asomforge.adapters.claude.protocol import CliOptions, permission_allow
from asomforge.adapters.claude.session import RESUME_NOTICE, ClaudeSessionRunner
from asomforge.organization.contracts import AgentNode
from asomforge.runner.contracts import NodeContext, SessionAnswer

FAKE = Path(__file__).resolve().parents[1] / "fixtures" / "fake_claude.py"


def patch_fake_cli(monkeypatch):
    from asomforge.adapters.claude import client

    real_build = client.build_command

    def fake_build(cli_path, options):
        return [sys.executable, "-u", str(FAKE), *real_build(cli_path, options)[1:]]

    monkeypatch.setattr(client, "build_command", fake_build)


async def collect(session, timeout: float = 15.0):
    async def read_all():
        return [frame async for frame in session.read()]

    return await asyncio.wait_for(read_all(), timeout)


def make_context(tmp_path, **overrides):
    node = AgentNode(id="a", name="节点", prompt="做事")
    values = dict(
        run_id="r",
        node_run_id="v",
        attempt_id="t",
        node=node,
        platform="claude_code",
        workspace_path=str(tmp_path),
        input_text="开始工作",
        system_prompt="系统提示",
        model="",
        permission_mode="full_auto",
        allow_questions=False,
    )
    values.update(overrides)
    return NodeContext(**values)


def patch_runner(monkeypatch):
    from asomforge.adapters.claude import session as session_module

    patch_fake_cli(monkeypatch)
    monkeypatch.setattr(session_module, "locate_claude", lambda path="": str(FAKE))


async def test_session_round_trip(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "normal")
    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions(resume=""))
    await session.start()
    try:
        response = await session.initialize()
        assert response == {"commands": []}
        await session.send_user_message("开始工作")
        frames = await collect(session)
    finally:
        await session.close()
    assert [frame["type"] for frame in frames] == ["assistant", "user", "result"]
    assert frames[2]["result"] == "完成"


async def test_session_reads_large_lines(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "large")
    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    assert len(frames[0]["message"]["content"][0]["text"]) == 200000


async def test_session_eof_without_result_exposes_stderr(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "crash")
    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
        await session.close()
        assert frames == []
        assert "boom: not logged in" in session.stderr_tail()
    finally:
        await session.close()


async def test_session_parse_failure_exposes_raw_line(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "garbage")
    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        with pytest.raises(RuntimeError, match="garbage output") as excinfo:
            await collect(session)
        assert "x" * 201 not in str(excinfo.value)
    finally:
        await session.close()


async def test_cancel_kills_child_process_tree(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "hang")
    pidfile = tmp_path / "pid.txt"
    monkeypatch.setenv("FAKE_CLAUDE_PIDFILE", str(pidfile))

    async def run_session():
        session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
        await session.start()
        try:
            await session.initialize()
            await session.send_user_message("hi")
            async for _ in session.read():
                pass
        finally:
            await session.close()

    task = asyncio.create_task(run_session())
    for _ in range(100):
        if pidfile.exists():
            break
        await asyncio.sleep(0.1)
    pid = int(pidfile.read_text())
    assert psutil.pid_exists(pid)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    for _ in range(100):
        if not psutil.pid_exists(pid):
            break
        await asyncio.sleep(0.1)
    assert not psutil.pid_exists(pid)


async def test_cancel_kills_process_tree_without_graceful_wait(monkeypatch, tmp_path):
    from asomforge.adapters.claude import client

    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "hang")
    pidfile = tmp_path / "pid.txt"
    monkeypatch.setenv("FAKE_CLAUDE_PIDFILE", str(pidfile))
    monkeypatch.setattr(client, "PROCESS_EXIT_TIMEOUT", 60.0)

    async def run_session():
        session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
        await session.start()
        try:
            await session.initialize()
            await session.send_user_message("hi")
            async for _ in session.read():
                pass
        finally:
            await session.close()

    task = asyncio.create_task(run_session())
    for _ in range(100):
        if pidfile.exists():
            break
        await asyncio.sleep(0.1)
    pid = int(pidfile.read_text())
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=15)
    for _ in range(100):
        if not psutil.pid_exists(pid):
            break
        await asyncio.sleep(0.1)
    assert not psutil.pid_exists(pid)


async def test_permission_handler_gets_request_and_answer_is_returned(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "permission")
    seen = []

    async def handler(tool_name, tool_input, suggestions):
        seen.append((tool_name, tool_input, suggestions))
        return permission_allow(tool_input, suggestions)

    session = ClaudeCliSession(
        str(FAKE), str(tmp_path), CliOptions(permission_callback=True), permission_handler=handler
    )
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    assert seen[0][0] == "Bash"
    assert seen[0][1] == {"command": "ls"}
    assert seen[0][2][0]["destination"] == "session"
    payload = json.loads(frames[-1]["result"])
    assert payload == {
        "behavior": "allow",
        "updatedInput": {"command": "ls"},
        "updatedPermissions": seen[0][2],
    }


async def test_permission_handler_exception_returns_error_response(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "permission")

    async def broken(tool_name, tool_input, suggestions):
        raise RuntimeError("内部错误")

    session = ClaudeCliSession(
        str(FAKE), str(tmp_path), CliOptions(permission_callback=True), permission_handler=broken
    )
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    payload = json.loads(frames[-1]["result"])
    assert payload["subtype"] == "error"
    assert "内部错误" in payload["error"]


async def test_mcp_handoff_messages_round_trip(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "handoff")
    calls = []

    async def handoff(args):
        calls.append(args)
        return "已交接", False

    session = ClaudeCliSession(
        str(FAKE), str(tmp_path), CliOptions(mcp_handoff=True), handoff=handoff
    )
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    responses = json.loads(frames[-1]["result"])
    assert responses[0]["result"]["serverInfo"]["name"] == "asomforge"
    assert responses[1]["result"]["tools"][0]["name"] == "handoff"
    assert responses[2]["result"] == {
        "content": [{"type": "text", "text": "已交接"}],
        "isError": False,
    }
    assert calls == [{"target": "b", "summary": "下游接手", "inputs": ["补充"]}]


async def test_unsupported_control_subtype_gets_error_response(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "unsupported")
    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    payload = json.loads(frames[-1]["result"])
    assert payload["subtype"] == "error"
    assert "hook_callback" in payload["error"]


async def test_runner_streams_messages_and_reports_session(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "normal")
    emitted = []
    sinks = []

    async def emit(message):
        emitted.append(message)

    async def sink(session_id):
        sinks.append(session_id)

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path, session_sink=sink), emit, None)
    assert result.status == "completed"
    assert result.final_text == "完成"
    assert result.session_id == "sess-1"
    assert sinks == ["sess-1"]
    assert [(m.role, m.content, m.tool_name) for m in emitted] == [
        ("assistant", "开始", None),
        ("assistant", "", "Bash"),
        ("tool", "工具结果", None),
    ]
    assert emitted[1].tool_calls == [{"id": "tu1", "name": "Bash", "input": {"command": "ls"}}]


async def test_runner_maps_permission_answers(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "permission")
    answers = iter(["allow", "allow_for_session", "deny"])

    async def ask(request):
        assert request.kind == "permission"
        return SessionAnswer(action=next(answers))

    runner = ClaudeSessionRunner()
    received = []
    emitted = []

    async def emit(message):
        emitted.append(message)

    for expected in ("allow", "allow_for_session", "deny"):
        result = await runner.run(make_context(tmp_path, permission_mode="approval"), emit, ask)
        assert result.status == "completed"
        payload = json.loads(result.final_text)
        received.append(payload)
        assert payload["behavior"] == ("deny" if expected == "deny" else "allow")
    assert received[0] == {"behavior": "allow", "updatedInput": {"command": "ls"}}
    assert received[1]["updatedPermissions"][0]["destination"] == "session"
    assert received[2] == {"behavior": "deny", "message": "用户拒绝了该工具调用"}


async def test_runner_answers_ask_user_question(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "ask")
    requests = []

    async def ask(request):
        requests.append(request)
        return SessionAnswer(answers=["B"])

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(
        make_context(tmp_path, permission_mode="full_auto", allow_questions=True), emit, ask
    )
    assert requests[0].kind == "question"
    assert requests[0].prompt == "选哪个？"
    assert json.loads(result.final_text)["answers"] == {"选哪个？": "B"}


async def test_runner_handoff_tool_calls_proposer(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "handoff")
    calls = []

    async def propose(target, summary, inputs):
        calls.append((target, summary, inputs))
        return "交接已记录"

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path, propose_handoff=propose), emit, None)
    assert result.status == "completed"
    assert calls == [("b", "下游接手", ["补充"])]
    responses = json.loads(result.final_text)
    assert responses[2]["result"]["content"][0]["text"] == "交接已记录"


async def test_runner_retries_new_session_when_resume_missing(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "resume_missing")
    emitted = []

    async def emit(message):
        emitted.append(message)

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path, session_id="old"), emit, None)
    assert result.status == "completed"
    assert result.final_text == "恢复后完成"
    assert result.session_id == "sess-new"
    assert any(m.role == "system" and m.content == RESUME_NOTICE for m in emitted)


async def test_runner_reports_missing_cli(monkeypatch, tmp_path):
    from asomforge.adapters.claude import session as session_module

    monkeypatch.setattr(session_module, "locate_claude", lambda path="": "")

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path), emit, None)
    assert result.status == "failed"
    assert "未找到 Claude Code" in result.error


async def test_runner_crash_without_result_fails_with_stderr(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "crash")

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path), emit, None)
    assert result.status == "failed"
    assert "boom: not logged in" in result.error


async def test_runner_parse_failure_exposes_raw_line(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "garbage")

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path), emit, None)
    assert result.status == "failed"
    assert "garbage output" in result.error
    assert "x" * 201 not in result.error


async def test_runner_crash_before_initialize_fails_with_stderr(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "crash_before_init")

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path), emit, None)
    assert result.status == "failed"
    assert "boom before init" in result.error


async def test_smoke_runs_with_expected_options(monkeypatch, tmp_path):
    from asomforge.adapters.claude import client, smoke
    from asomforge.configuration.platforms.contracts import PlatformDetection, PlatformSettings

    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "smoke_ok")
    captured = []
    real_build = client.build_command

    def capture_build(cli_path, options):
        captured.append(options)
        return [sys.executable, "-u", str(FAKE), *real_build(cli_path, options)[1:]]

    async def available(settings):
        return PlatformDetection(
            platform="claude_code", available=True, authenticated=True, version="2.1.332"
        )

    monkeypatch.setattr(client, "build_command", capture_build)
    monkeypatch.setattr(smoke, "detect_claude", available)
    monkeypatch.setattr(smoke, "locate_claude", lambda path="": str(FAKE))
    result = await smoke.test_claude(PlatformSettings(platform="claude_code"), 30)
    assert result.status == "passed"
    options = captured[0]
    assert options.blank_system_prompt is True
    assert options.max_turns == 1
    assert options.permission_mode == "bypassPermissions"
    assert options.setting_sources == ()
    assert options.mcp_handoff is False


async def test_smoke_reports_error_and_timeout(monkeypatch):
    from asomforge.adapters.claude import client, smoke
    from asomforge.configuration.platforms.contracts import PlatformDetection, PlatformSettings

    real_build = client.build_command

    def fake_build(cli_path, options):
        return [sys.executable, "-u", str(FAKE), *real_build(cli_path, options)[1:]]

    async def available(settings):
        return PlatformDetection(
            platform="claude_code", available=True, authenticated=True, version="2.1.332"
        )

    monkeypatch.setattr(client, "build_command", fake_build)
    monkeypatch.setattr(smoke, "detect_claude", available)
    monkeypatch.setattr(smoke, "locate_claude", lambda path="": str(FAKE))

    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "smoke_error")
    failed = await smoke.test_claude(PlatformSettings(platform="claude_code"), 30)
    assert failed.status == "failed"
    assert failed.code == "failed"

    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "hang")
    timed_out = await smoke.test_claude(PlatformSettings(platform="claude_code"), 1)
    assert timed_out.status == "failed"
    assert timed_out.code == "timeout"
