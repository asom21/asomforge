# 发现 Claude Code 安装位置、版本、认证状态与模型候选。
# @author tianjun
import asyncio
import json
import os
import shutil
from pathlib import Path

from asomforge.adapters.processes import run_process
from asomforge.configuration.platforms.contracts import PlatformDetection, PlatformSettings

# 未找到 Claude Code 可执行文件时向用户展示的提示文本。
NOT_FOUND_MESSAGE = "未找到 Claude Code；请安装 Claude Code 或手动填写 claude 可执行文件路径"
CLAUDE_MODELS = (
    "fable",
    "opus",
    "sonnet",
    "haiku",
    "claude-fable-5-2",
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-haiku-5-5",
)


def claude_models() -> list[str]:
    """返回 Claude Code 适配器声明的模型候选。"""
    return list(CLAUDE_MODELS)


def _native(path: str | None, windows: bool) -> str:
    """过滤空值与 Windows 批处理垫片，返回解析后的原生可执行文件路径。"""
    if not path:
        return ""
    candidate = Path(path).expanduser()
    if windows and candidate.suffix.lower() in (".cmd", ".bat", ".ps1"):
        return ""
    if not candidate.is_file():
        return ""
    return str(candidate.resolve())


def _absolute_path_dirs(path_env: str) -> list[Path]:
    """拆分 PATH 环境变量并去掉条目引号，只保留绝对路径目录以避免搜索当前目录。"""
    directories: list[Path] = []
    for raw in path_env.split(os.pathsep):
        directory = Path(raw.strip().strip('"'))
        if directory.is_absolute():
            directories.append(directory)
    return directories


def _locate_windows(explicit: str, path_env: str, home: Path) -> str:
    """在 Windows 上按手填、PATH、npm 垫片与官方安装位置顺序定位 claude.exe。"""
    found = _native(explicit, windows=True)
    if found:
        return found
    path_dirs = _absolute_path_dirs(path_env)
    for directory in path_dirs:
        found = _native(str(directory / "claude.exe"), windows=True)
        if found:
            return found
    for directory in path_dirs:
        if not (directory / "claude.cmd").is_file():
            continue
        npm_exe = (
            directory / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        )
        found = _native(str(npm_exe), windows=True)
        if found:
            return found
    return _native(str(home / ".local" / "bin" / "claude.exe"), windows=True)


def _locate_posix(explicit: str, path_env: str, home: Path) -> str:
    """在 POSIX 上按手填、PATH 与常见安装目录顺序定位 claude 脚本。"""
    found = _native(explicit, windows=False)
    if found:
        return found
    if path_env:
        found = _native(shutil.which("claude", path=path_env), windows=False)
        if found:
            return found
        # which 要求执行位且 Windows 按其 PATHEXT 匹配，补查 PATH 目录中的无扩展名脚本。
        for directory in _absolute_path_dirs(path_env):
            found = _native(str(directory / "claude"), windows=False)
            if found:
                return found
    for relative in (
        ".local/bin/claude",
        ".npm-global/bin/claude",
        "node_modules/.bin/claude",
        ".yarn/bin/claude",
    ):
        found = _native(str(home / relative), windows=False)
        if found:
            return found
    return ""


def locate_claude(executable_path: str = "") -> str:
    """按当前平台的规则定位本机安装的 Claude Code 可执行文件。"""
    path_env = os.environ.get("PATH", "")
    home = Path.home()
    if os.name == "nt":
        return _locate_windows(executable_path, path_env, home)
    return _locate_posix(executable_path, path_env, home)


async def detect_claude(settings: PlatformSettings) -> PlatformDetection:
    """探测 Claude Code 版本和认证状态。"""
    executable = locate_claude(settings.executable_path)
    if not executable:
        return PlatformDetection(
            platform="claude_code",
            available=False,
            models=claude_models(),
            message=NOT_FOUND_MESSAGE,
        )
    home = str(Path.home())
    (code, output), (auth_code, auth_output) = await asyncio.gather(
        run_process([executable, "--version"], home, {}),
        run_process([executable, "auth", "status"], home, {}),
    )
    if code != 0 or not output.strip():
        return PlatformDetection(
            platform="claude_code",
            available=False,
            executable_path=executable,
            models=claude_models(),
            message="找到 Claude Code 路径，但无法读取版本；请核对手动填写的程序",
        )
    authenticated: bool | None = None
    provider = ""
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
        models=claude_models(),
        message=message,
    )
