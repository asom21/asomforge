# 发现 Codex 安装位置、版本与原生模型设置。
# @author tianjun
import os
import re
import shutil
import tomllib
from pathlib import Path

from asomforge.configuration.platforms.contracts import PlatformDetection, PlatformSettings
from asomforge.runtimes.processes import run_process


def locate_codex(executable_path: str = "") -> str:
    """查找 Codex 可执行文件。"""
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
    """读取 Codex 原生配置中的提供商与模型摘要。"""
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


async def detect_codex(settings: PlatformSettings) -> PlatformDetection:
    """探测 Codex 版本、认证状态和模型设置。"""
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
