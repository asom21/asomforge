# 执行 DeepSeek Harness 的受限 headless 试运行。
# @author tianjun
import asyncio
import json
import shutil
import tempfile
from pathlib import Path

from asomforge.configuration.platforms.contracts import (
    PlatformSettings,
    PlatformTestResult,
)
from asomforge.runtimes.harness.detect import detect_harness
from asomforge.runtimes.harness.patch import SMOKE_PATCH
from asomforge.runtimes.processes import run_process
from asomforge.runtimes.prompts import SMOKE_PROMPT


def result_from_harness_events(lines: list[str], exit_code: int) -> tuple[str, str]:
    """从 headless 输出中提取最终文本与终态。"""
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
    """把 Harness 失败输出归类为认证、模型、限流或运行时。"""
    message = output.lower()
    auth_errors = ("missing_credential", "account_sign_in_required", "no api key")
    if any(value in message for value in auth_errors):
        return "auth"
    if any(value in message for value in ("model_unsupported", "model_not_found", "unknown model")):
        return "model"
    if "rate_limit" in message or "too many requests" in message:
        return "rate_limit"
    return "runtime"


async def test_harness(settings: PlatformSettings, timeout: float) -> PlatformTestResult:
    """在隔离数据目录执行禁用工具的 headless 试运行。"""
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
    with (
        tempfile.TemporaryDirectory(prefix="asomforge-harness-home-") as home,
        tempfile.TemporaryDirectory(prefix="asomforge-harness-test-") as cwd,
    ):
        home_path = Path(home)
        isolated_profile = home_path / "profiles" / "headless"
        isolated_profile.mkdir(parents=True)
        patch_path = isolated_profile / "asomforge-test.patch.yml"
        patch_path.write_text(SMOKE_PATCH, encoding="utf-8")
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
            SMOKE_PROMPT,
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
