# 发现 Codex 安装与原生模型设置，并通过 App Server 执行隔离试运行。
import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import tomllib
from pathlib import Path

from asomforge.domain.platforms import PlatformDetection, PlatformSettings, PlatformTestResult
from asomforge.runtimes.processes import run_process

TEST_PROMPT = "Reply with only ASOMFORGE_RUNTIME_OK. Do not use tools or access files."


def locate_codex(executable_path: str = "") -> str:
    if executable_path:
        path = Path(executable_path).expanduser()
        return str(path.resolve()) if path.is_file() else ""
    found = shutil.which("codex")
    if found:
        return found
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    candidates = sorted(
        (local / "OpenAI" / "Codex" / "bin").glob("*/*codex.exe"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    return str(candidates[0]) if candidates else ""


def codex_model_summary(config_dir: Path) -> dict[str, str]:
    path = config_dir.expanduser() / "config.toml"
    if not path.is_file():
        return {}
    config = tomllib.loads(path.read_text("utf-8"))
    provider_id = config.get("model_provider", "openai")
    provider = config.get("model_providers", {}).get(provider_id, {})
    return {
        "provider": str(provider.get("name") or provider_id),
        "model": str(config.get("model") or provider.get("model") or ""),
        "protocol": str(provider.get("wire_api") or "responses"),
    }


def result_from_codex_events(events: list[dict]) -> tuple[str, str]:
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


async def _terminate(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    if os.name == "nt":
        await asyncio.to_thread(
            subprocess.run,
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    await process.wait()


async def _read_response(
    process: asyncio.subprocess.Process, request_id: int, events: list[dict], timeout: float
) -> dict:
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
                        "input": [{"type": "text", "text": TEST_PROMPT}],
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
            await _terminate(process)


async def detect_codex(settings: PlatformSettings) -> PlatformDetection:
    executable = locate_codex(settings.executable_path)
    config_dir = str(
        Path(settings.config_dir).expanduser()
        if settings.config_dir
        else Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
    )
    if not executable:
        return PlatformDetection(
            platform="codex",
            available=False,
            config_dir=config_dir,
            message="未找到 Codex；可手动填写 codex 可执行文件路径",
        )
    code, output = await run_process([executable, "--version"], os.getcwd(), {})
    version = re.search(r"\b\d+\.\d+(?:\.\d+)?(?:-[\w.]+)?\b", output)
    if code != 0 or not version:
        return PlatformDetection(
            platform="codex",
            available=False,
            executable_path=executable,
            config_dir=config_dir,
            message="找到 Codex 路径，但无法读取版本；请核对手动填写的程序",
        )
    auth_code, auth_output = await run_process([executable, "login", "status"], os.getcwd(), {})
    authenticated = (
        True if auth_code == 0 else False if "not logged in" in auth_output.lower() else None
    )
    model = codex_model_summary(Path(config_dir))
    return PlatformDetection(
        platform="codex",
        available=True,
        executable_path=executable,
        config_dir=config_dir,
        version=version.group(),
        authenticated=authenticated,
        provider=model.get("provider", ""),
        model=model.get("model", ""),
        protocol=model.get("protocol", ""),
        message=(
            "已识别程序、版本和认证状态"
            if authenticated
            else "程序已安装；请在 Codex 桌面端完成登录"
            if authenticated is False
            else "程序已安装；当前版本未公开可确认的认证状态"
        ),
    )


async def test_codex(settings: PlatformSettings, timeout: float) -> PlatformTestResult:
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
