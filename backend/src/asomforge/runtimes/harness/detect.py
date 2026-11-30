# 发现 DeepSeek Harness 安装、版本与 profile 模型摘要。
# @author tianjun
import os
import shutil
from pathlib import Path

import yaml

from asomforge.configuration.platforms.contracts import PlatformDetection, PlatformSettings
from asomforge.runtimes.processes import run_process


class _PlatformConfigLoader(yaml.SafeLoader):
    """允许 Harness 配置中的 JS 标签并忽略其值。"""

    pass


_PlatformConfigLoader.add_constructor("tag:yaml.org,2002:js", lambda loader, node: None)


def harness_model_summary(config_path: Path) -> dict[str, str]:
    """读取 Harness 配置文件的模型摘要。"""
    try:
        content = config_path.read_text("utf-8")
    except OSError:
        return {}
    return harness_model_summary_from_text(content)


def harness_model_summary_from_text(content: str) -> dict[str, str]:
    """从 YAML 文本提取默认模型与提供商。"""
    try:
        data = yaml.load(content, Loader=_PlatformConfigLoader) or []
    except yaml.YAMLError:
        return {}
    rows = {row.get("id"): row.get("config", {}) for row in data if isinstance(row, dict)}
    selected = rows.get("agent-default-model", {})
    provider_id = selected.get("provider", "")
    provider = rows.get("llm-pi-ai", {}).get("providers", {}).get(provider_id, {})
    return {
        "provider": str(provider.get("name") or provider_id),
        "model": str(selected.get("model") or ""),
        "protocol": str(provider.get("api") or ""),
    }


def locate_harness(executable_path: str = "") -> str:
    """查找 Harness 启动程序或 CLI。"""
    if executable_path:
        path = Path(executable_path).expanduser()
        if not path.is_file():
            return ""
        if path.name.lower() == "deepseek harness.exe":
            cli = path.parent / "resources" / "runtime" / "cli" / "bin" / "dsh.cmd"
            if cli.is_file():
                return str(cli.resolve())
        return str(path.resolve())
    found = shutil.which("dsh") or shutil.which("dsh.cmd")
    if found:
        return found
    if os.name == "nt":
        import winreg

        uninstall_key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, uninstall_key) as root:
                    for index in range(winreg.QueryInfoKey(root)[0]):
                        try:
                            with winreg.OpenKey(root, winreg.EnumKey(root, index)) as entry:
                                name = winreg.QueryValueEx(entry, "DisplayName")[0]
                                if "deepseek harness" not in name.lower():
                                    continue
                                install = Path(winreg.QueryValueEx(entry, "InstallLocation")[0])
                        except OSError:
                            continue
                        cli = install / "resources" / "runtime" / "cli" / "bin" / "dsh.cmd"
                        if cli.is_file():
                            return str(cli.resolve())
            except OSError:
                continue
    home = Path.home()
    candidates = [
        home / "AppData/Local/Programs/DeepSeek Harness/DeepSeek Harness.exe",
        Path("/Applications/DeepSeek Harness.app/Contents/MacOS/DeepSeek Harness"),
    ]
    return str(next((path for path in candidates if path.is_file()), ""))


async def detect_harness(settings: PlatformSettings) -> PlatformDetection:
    """探测 Harness 版本、profile 与模型摘要。"""
    executable = locate_harness(settings.executable_path)
    data_dir = str(
        Path(settings.data_dir).expanduser()
        if settings.data_dir
        else Path(os.environ.get("DSH_HOME", Path.home() / ".dsh")).expanduser()
    )
    profile = settings.profile or "headless"
    if not executable:
        return PlatformDetection(
            platform="deepseek_harness",
            available=False,
            data_dir=data_dir,
            profile=profile,
            message="未找到 DeepSeek Harness；可手动填写其启动程序路径",
        )
    code, output = await run_process([executable, "--version"], os.getcwd(), {})
    if code != 0:
        return PlatformDetection(
            platform="deepseek_harness",
            available=False,
            executable_path=executable,
            data_dir=data_dir,
            profile=profile,
            message="找到程序路径，但无法读取版本；请核对手动填写的程序",
        )
    version = output.strip()[:80]
    _, output = await run_process(
        [executable, "--profile", profile, "--dump-config"],
        os.getcwd(),
        {"DSH_HOME": data_dir},
    )
    model = harness_model_summary_from_text(output)
    if not model:
        config = Path(data_dir) / "profiles" / profile / "cordis.patch.yml"
        model = harness_model_summary(config)
    return PlatformDetection(
        platform="deepseek_harness",
        available=True,
        executable_path=executable,
        data_dir=data_dir,
        profile=profile,
        version=version,
        provider=model.get("provider", ""),
        model=model.get("model", ""),
        protocol=model.get("protocol", ""),
        message="已识别程序与版本；配置摘要只读取本机 profile",
    )
