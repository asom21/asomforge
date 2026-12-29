# 用自研客户端在临时目录执行只读试运行。
# @author tianjun
import asyncio
import tempfile

from asomforge.adapters.claude.client import ClaudeCliSession
from asomforge.adapters.claude.detect import detect_claude, locate_claude
from asomforge.adapters.claude.protocol import CliOptions, result_outcome
from asomforge.adapters.prompts import SMOKE_PROMPT
from asomforge.configuration.platforms.contracts import (
    PlatformSettings,
    PlatformTestResult,
)


async def test_claude(settings: PlatformSettings, timeout: float) -> PlatformTestResult:
    """校验认证并在隔离目录执行一次最小会话。"""
    detection = await detect_claude(settings)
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
            message="Claude Code 尚未登录，请在终端执行 claude 登录后重试",
            revision=settings.revision,
            version=detection.version,
        )
    executable = locate_claude(settings.executable_path)
    options = CliOptions(
        model=settings.default_model or "",
        blank_system_prompt=True,
        permission_mode="bypassPermissions",
        setting_sources=(),
        skills=(),
        max_turns=1,
    )
    try:
        with tempfile.TemporaryDirectory(prefix="asomforge-claude-test-") as cwd:
            async with asyncio.timeout(timeout):
                result = await _run_smoke(executable, cwd, options)
    except TimeoutError:
        status = "timeout"
    except Exception:
        status = "failed"
    else:
        status = "passed" if "ASOMFORGE_RUNTIME_OK" in result else "generation"
    messages = {
        "passed": "Claude Code 已完成隔离试运行",
        "timeout": "Claude Code 试运行超时，请检查认证和本机版本",
        "generation": "Claude Code 未返回预期标记，请检查认证和本机版本",
        "failed": "Claude Code 试运行失败，请检查认证和本机版本",
    }
    return PlatformTestResult(
        status="passed" if status == "passed" else "failed",
        code=status,
        message=messages[status],
        revision=settings.revision,
        cwd="隔离临时目录",
        version=detection.version,
        provider=detection.provider,
        model=settings.default_model,
    )


async def _run_smoke(cli_path: str, cwd: str, options: CliOptions) -> str:
    """启动 CLI 会话发送试运行提示并返回 result 文本。"""
    session = ClaudeCliSession(cli_path, cwd, options)
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message(SMOKE_PROMPT)
        async for frame in session.read():
            if frame.get("type") != "result":
                continue
            outcome = result_outcome(frame)
            if outcome.is_error:
                raise RuntimeError(outcome.result or "Claude Code 试运行失败")
            return outcome.result
        raise RuntimeError("Claude Code 试运行未返回结果")
    finally:
        await session.close()
