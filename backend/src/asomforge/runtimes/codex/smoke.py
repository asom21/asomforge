# 通过 Codex App Server 执行只读隔离试运行。
# @author tianjun
import asyncio
import json
import os
import tempfile
from pathlib import Path

from asomforge.configuration.platforms.contracts import (
    PlatformSettings,
    PlatformTestResult,
)
from asomforge.runtimes.codex.detect import detect_codex, locate_codex
from asomforge.runtimes.processes import terminate
from asomforge.runtimes.prompts import SMOKE_PROMPT


def result_from_codex_events(events: list[dict]) -> tuple[str, str]:
    """从 App Server 事件中提取最终文本与终态。"""
    text = ""
    terminal = ""
    for event in events:
        method = event.get("method")
        params = event.get("params", {})
        if method == "item/completed":
            item = params.get("item", {})
            if item.get("type") == "agentMessage":
                text = str(item.get("text", ""))
        elif method == "turn/completed":
            terminal = str(params.get("turn", {}).get("status", ""))
    return ("passed", text) if terminal == "completed" and text.strip() else ("failed", "")


async def _read_response(
    process: asyncio.subprocess.Process, request_id: int, events: list[dict], timeout: float
) -> dict:
    """等待指定 JSON-RPC 响应并收集事件。"""
    while True:
        line = await asyncio.wait_for(process.stdout.readline(), timeout)
        if not line:
            raise RuntimeError("Codex App Server closed the protocol stream")
        message = json.loads(line)
        if message.get("id") == request_id:
            if "error" in message:
                raise RuntimeError("Codex App Server rejected the request")
            return message.get("result", {})
        if "method" in message:
            if "id" in message:
                raise RuntimeError("Codex App Server requested an interactive action")
            events.append(message)


async def _app_server_smoke(settings: PlatformSettings, timeout: float) -> tuple[str, str]:
    """在临时目录启动只读 App Server 试运行。"""
    executable = locate_codex(settings.executable_path)
    if not executable:
        return "not_installed", ""
    environment = dict(os.environ)
    environment["CODEX_HOME"] = settings.config_dir or environment.get(
        "CODEX_HOME", str(Path.home() / ".codex")
    )
    with tempfile.TemporaryDirectory(prefix="asomforge-codex-test-") as cwd:
        process = await asyncio.create_subprocess_exec(
            executable,
            "app-server",
            cwd=cwd,
            env=environment,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=os.name != "nt",
            limit=1024 * 1024,
        )
        events: list[dict] = []
        request_id = 0

        async def send(method: str, params: dict) -> dict:
            """发送 JSON-RPC 请求并等待对应响应。"""
            nonlocal request_id
            request_id += 1
            process.stdin.write(
                json.dumps(
                    {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
                ).encode()
                + b"\n"
            )
            await process.stdin.drain()
            return await _read_response(process, request_id, events, timeout)

        try:
            async with asyncio.timeout(timeout):
                await send(
                    "initialize",
                    {"clientInfo": {"name": "AsomForge", "version": "0.1.0"}},
                )
                process.stdin.write(b'{"jsonrpc":"2.0","method":"initialized","params":{}}\n')
                await process.stdin.drain()
                thread = await send(
                    "thread/start",
                    {
                        "cwd": cwd,
                        "ephemeral": True,
                        "sandbox": "read-only",
                        "approvalPolicy": "never",
                        "config": {"mcp_servers": {}},
                    },
                )
                await send(
                    "turn/start",
                    {
                        "threadId": thread["thread"]["id"],
                        "input": [{"type": "text", "text": SMOKE_PROMPT}],
                        "approvalPolicy": "never",
                        "sandboxPolicy": {"type": "readOnly"},
                    },
                )
                while not any(event.get("method") == "turn/completed" for event in events):
                    line = await asyncio.wait_for(process.stdout.readline(), timeout)
                    if not line:
                        break
                    message = json.loads(line)
                    if "method" in message:
                        if "id" in message:
                            raise RuntimeError("Codex App Server requested an interactive action")
                        events.append(message)
            return result_from_codex_events(events)
        finally:
            await terminate(process)


async def test_codex(settings: PlatformSettings, timeout: float) -> PlatformTestResult:
    """校验工作目录、认证和隔离试运行并返回结果。"""
    if settings.cwd and not Path(settings.cwd).expanduser().is_dir():
        return PlatformTestResult(
            status="failed",
            code="working_directory",
            message="默认工作目录不存在或不可用",
            revision=settings.revision,
        )
    detection = await detect_codex(settings)
    if not detection.available:
        return PlatformTestResult(
            status="failed",
            code="not_installed",
            message=detection.message,
            revision=settings.revision,
            version=detection.version,
        )
    if detection.authenticated is False:
        return PlatformTestResult(
            status="failed",
            code="auth",
            message="Codex 尚未登录，请在 Codex 桌面端完成登录后重试",
            revision=settings.revision,
            version=detection.version,
        )
    try:
        async with asyncio.timeout(timeout):
            status, _ = await _app_server_smoke(settings, timeout)
    except TimeoutError:
        status = "timeout"
    except (OSError, ValueError, RuntimeError, KeyError):
        status = "failed"
    passed = status == "passed"
    return PlatformTestResult(
        status="passed" if passed else "failed",
        code="generation" if passed else status,
        message=(
            "Codex App Server 已完成只读试运行"
            if passed
            else "Codex 试运行失败，请检查认证和本机版本"
        ),
        revision=settings.revision,
        cwd="隔离临时目录",
        version=detection.version,
        provider=detection.provider,
        model=detection.model,
    )
