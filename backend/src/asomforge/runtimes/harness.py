# 发现 DeepSeek Harness 安装与原生模型设置，并执行受限 headless 试运行。
import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path

import yaml

from asomforge.domain.platforms import PlatformDetection, PlatformSettings, PlatformTestResult
from asomforge.runtimes.processes import run_process

TEST_PROMPT = "Reply with only ASOMFORGE_RUNTIME_OK. Do not use tools or access files."


class _PlatformConfigLoader(yaml.SafeLoader):
    pass


_PlatformConfigLoader.add_constructor("tag:yaml.org,2002:js", lambda loader, node: None)


def harness_model_summary(config_path: Path) -> dict[str, str]:
    try:
        content = config_path.read_text("utf-8")
    except OSError:
        return {}
    return harness_model_summary_from_text(content)


def harness_model_summary_from_text(content: str) -> dict[str, str]:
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


def result_from_harness_events(lines: list[str], exit_code: int) -> tuple[str, str]:
    final = ""
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "final":
            final = str(event.get("text", ""))
        if event.get("type") == "error":
            return "failed", ""
    return ("passed", final) if exit_code == 0 and final.strip() else ("failed", "")


def harness_failure_code(output: str) -> str:
    message = output.lower()
    auth_errors = ("missing_credential", "account_sign_in_required", "no api key")
    if any(value in message for value in auth_errors):
        return "auth"
    if any(value in message for value in ("model_unsupported", "model_not_found", "unknown model")):
        return "model"
    if "rate_limit" in message or "too many requests" in message:
        return "rate_limit"
    return "runtime"


def locate_harness(executable_path: str = "") -> str:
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


async def test_harness(settings: PlatformSettings, timeout: float) -> PlatformTestResult:
    detection = await detect_harness(settings)
    if not detection.available:
        return PlatformTestResult(
            status="failed",
            code="not_installed",
            message=detection.message,
            revision=settings.revision,
        )
    if settings.cwd and not Path(settings.cwd).expanduser().is_dir():
        return PlatformTestResult(
            status="failed",
            code="working_directory",
            message="默认工作目录不存在或不可用",
            revision=settings.revision,
            version=detection.version,
        )
    data_dir = Path(settings.data_dir).expanduser() if settings.data_dir else Path.home() / ".dsh"
    profile_dir = data_dir / "profiles" / (settings.profile or "headless")
    profile_config = profile_dir / "cordis.patch.yml"
    patch = _smoke_patch()
    with (
        tempfile.TemporaryDirectory(prefix="asomforge-harness-home-") as home,
        tempfile.TemporaryDirectory(prefix="asomforge-harness-test-") as cwd,
    ):
        home_path = Path(home)
        isolated_profile = home_path / "profiles" / "headless"
        isolated_profile.mkdir(parents=True)
        patch_path = isolated_profile / "asomforge-test.patch.yml"
        patch_path.write_text(patch, encoding="utf-8")
        if (data_dir / ".credentials.yaml").is_file():
            shutil.copy2(data_dir / ".credentials.yaml", home_path / ".credentials.yaml")
        if profile_config.is_file():
            shutil.copy2(profile_config, isolated_profile / "cordis.patch.yml")
        command = [
            detection.executable_path,
            "--profile",
            "headless",
            "--patch",
            str(patch_path),
            "--json",
            TEST_PROMPT,
        ]
        environment = {
            "DSH_HOME": str(home_path),
            "DSH_TELEMETRY_MODE": "DISABLED",
            "OTEL_SDK_DISABLED": "true",
        }
        try:
            async with asyncio.timeout(timeout):
                code, output = await run_process(command, cwd, environment)
        except TimeoutError:
            return PlatformTestResult(
                status="failed",
                code="timeout",
                message="DeepSeek Harness 试运行超时，已结束本次进程",
                revision=settings.revision,
                version=detection.version,
            )
    status, _ = result_from_harness_events(output.splitlines(), code)
    failure_code = "generation" if status == "passed" else harness_failure_code(output)
    messages = {
        "auth": "headless profile 缺少可用的 API 凭据；桌面登录状态不等同于 API Key",
        "model": "headless profile 指定的模型不可用，请核对模型与服务商配置",
        "rate_limit": "模型服务限流或额度不足，请稍后重试",
        "runtime": "DeepSeek Harness 未能完成 headless 试运行，请检查 profile 与运行时",
    }
    return PlatformTestResult(
        status=status,
        code=failure_code,
        message=(
            "DeepSeek Harness headless profile 已完成禁用工具的试运行"
            if status == "passed"
            else messages[failure_code]
        ),
        revision=settings.revision,
        cwd="隔离临时目录",
        version=detection.version,
        provider=detection.provider,
        model=detection.model,
    )


def _smoke_patch() -> str:
    ids = (
        "tool-plugin-manager",
        "tool-working-directory",
        "tool-bash",
        "tool-pwsh",
        "tool-fs",
        "tool-fs-search",
        "tool-jobs",
        "tool-skill",
        "tool-subagent",
        "tool-subagent-fork",
        "tool-subagent-control",
        "tool-subagent-list-agents",
        "tool-workflow",
        "tool-todo",
        "tool-goal",
        "tool-web",
        "tool-result-pruner",
        "mcp-resources",
        "commands",
        "plan-mode",
        "ptc-runtime",
        "workflow-ptc",
        "terminal-bash",
        "terminal-pwsh",
        "persistent-bash",
        "persistent-pwsh",
        "session-log-deepseek",
        "session-telemetry-otel",
    )
    return "- id: sandbox-policy\n  config:\n    mode: read-only\n" + "".join(
        f"- id: {plugin}\n  disabled: true\n" for plugin in ids
    )
