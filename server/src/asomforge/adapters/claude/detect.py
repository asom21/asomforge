# 发现 Claude Code 安装位置、版本、认证状态与模型候选。
# @author tianjun
import json
import os
import shutil
from pathlib import Path

import claude_agent_sdk

from asomforge.adapters.processes import run_process
from asomforge.configuration.platforms.contracts import (
    PLATFORM_MODELS,
    PlatformDetection,
    PlatformSettings,
)


def _native(path: str | None) -> str:
    """只接受原生可执行文件，拒绝 Agent SDK 不支持的批处理包装。"""
    if not path:
        return ""
    candidate = Path(path).expanduser()
    if candidate.suffix.lower() in (".cmd", ".bat", ".ps1") or not candidate.is_file():
        return ""
    return str(candidate.resolve())


def locate_claude(executable_path: str = "") -> str:
    """查找可供 Agent SDK 直接启动的 Claude Code 原生程序。"""
    explicit = _native(executable_path)
    if explicit:
        return explicit
    bundled_name = "claude.exe" if os.name == "nt" else "claude"
    bundled = Path(claude_agent_sdk.__file__).parent / "_bundled" / bundled_name
    if bundled.is_file():
        return str(bundled.resolve())
    return _native(shutil.which("claude.exe")) or _native(shutil.which("claude"))


async def detect_claude(settings: PlatformSettings) -> PlatformDetection:
    """探测 Claude Code 版本和认证状态。"""
    executable = locate_claude(settings.executable_path)
    if not executable:
        return PlatformDetection(
            platform="claude_code",
            available=False,
            models=PLATFORM_MODELS["claude_code"],
            message="未找到 Claude Code；可手动填写 claude 可执行文件路径",
        )
    code, output = await run_process([executable, "--version"], str(Path.home()), {})
    if code != 0 or not output.strip():
        return PlatformDetection(
            platform="claude_code",
            available=False,
            executable_path=executable,
            models=PLATFORM_MODELS["claude_code"],
            message="找到 Claude Code 路径，但无法读取版本；请核对手动填写的程序",
        )
    authenticated: bool | None = None
    provider = ""
    auth_code, auth_output = await run_process([executable, "auth", "status"], str(Path.home()), {})
    try:
        auth = json.loads(auth_output)
        authenticated = bool(auth.get("loggedIn"))
        provider = str(auth.get("apiProvider") or auth.get("authMethod") or "")
    except (ValueError, AttributeError):
        authenticated = True if auth_code == 0 else None
    if authenticated:
        message = "已识别 Claude Code、版本和认证状态"
    elif authenticated is False:
        message = "Claude Code 已安装；请在终端完成登录"
    else:
        message = "Claude Code 已安装；当前版本未公开可确认的认证状态"
    return PlatformDetection(
        platform="claude_code",
        available=True,
        executable_path=executable,
        version=output.strip().splitlines()[0][:80],
        authenticated=authenticated,
        provider=provider,
        models=PLATFORM_MODELS["claude_code"],
        message=message,
    )
