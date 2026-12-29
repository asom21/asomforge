# 发现 Codex 安装位置、版本、认证状态与原生模型设置。
# @author tianjun
import os
import re
import shutil
import tomllib
from pathlib import Path

from asomforge.adapters.processes import run_process
from asomforge.configuration.platforms.contracts import PlatformDetection, PlatformSettings

BASE_MODELS = ("gpt-6.1-sol", "gpt-5.3-codex")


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
    try:
        config = tomllib.loads(path.read_text("utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    provider_id = config.get("model_provider", "openai")
    provider = config.get("model_providers", {}).get(provider_id, {})
    return {
        "provider": str(provider.get("name") or provider_id),
        "model": str(config.get("model") or provider.get("model") or ""),
    }


def codex_models(configured: str) -> list[str]:
    """合并适配器模型候选与用户当前配置的模型。"""
    models = list(BASE_MODELS)
    if configured and configured not in models:
        models.insert(0, configured)
    return models


async def detect_codex(settings: PlatformSettings) -> PlatformDetection:
    """探测 Codex 版本、认证状态和模型设置。"""
    executable = locate_codex(settings.executable_path)
    config_dir = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
    if not executable:
        return PlatformDetection(
            platform="codex",
            available=False,
            models=codex_models(""),
            message="未找到 Codex；可手动填写 codex 可执行文件路径",
        )
    code, output = await run_process([executable, "--version"], str(Path.home()), {})
    version = re.search(r"\b\d+\.\d+(?:\.\d+)?(?:-[\w.]+)?\b", output)
    if code != 0 or not version:
        return PlatformDetection(
            platform="codex",
            available=False,
            executable_path=executable,
            models=codex_models(""),
            message="找到 Codex 路径，但无法读取版本；请核对手动填写的程序",
        )
    auth_code, auth_output = await run_process(
        [executable, "login", "status"], str(Path.home()), {}
    )
    if "not logged in" in auth_output.lower():
        authenticated: bool | None = False
    elif auth_code == 0:
        authenticated = True
    else:
        authenticated = None
    model = codex_model_summary(config_dir)
    if authenticated:
        message = "已识别程序、版本和认证状态"
    elif authenticated is False:
        message = "程序已安装；请在 Codex 桌面端完成登录"
    else:
        message = "程序已安装；当前版本未公开可确认的认证状态"
    return PlatformDetection(
        platform="codex",
        available=True,
        executable_path=executable,
        version=version.group(),
        authenticated=authenticated,
        provider=model.get("provider", ""),
        model=model.get("model", ""),
        models=codex_models(model.get("model", "")),
        message=message,
    )
