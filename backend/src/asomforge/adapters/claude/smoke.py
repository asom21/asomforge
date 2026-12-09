# 通过 Claude Agent SDK 在临时目录执行只读试运行。
# @author tianjun
import asyncio
import tempfile

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

from asomforge.adapters.claude.detect import detect_claude, locate_claude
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
    try:
        with tempfile.TemporaryDirectory(prefix="asomforge-claude-test-") as cwd:
            options = ClaudeAgentOptions(
                cwd=cwd,
                model=settings.default_model or None,
                skills=[],
                setting_sources=[],
                max_turns=1,
                permission_mode="bypassPermissions",
                cli_path=executable,
            )
            async with asyncio.timeout(timeout):
                result = ""
                async for message in query(prompt=SMOKE_PROMPT, options=options):
                    if isinstance(message, ResultMessage):
                        if message.is_error:
                            raise RuntimeError(message.result or "Claude Code 试运行失败")
                        result = message.result or ""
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
