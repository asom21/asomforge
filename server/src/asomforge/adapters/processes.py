# 解析跨平台启动命令，管理检查子进程的输出与清理。
# @author tianjun
import asyncio
import os
import shutil
import signal
import subprocess
from pathlib import Path

from asomforge.configuration.errors import ConfigurationError


def executable(command: str, cwd: str, env: dict) -> str:
    """解析命令路径并拒绝不存在的程序。"""
    path = Path(command).expanduser()
    if path.is_absolute() or "/" in command or "\\" in command:
        resolved = path if path.is_absolute() else Path(cwd) / path
        if resolved.is_file():
            return str(resolved.resolve())
    found = shutil.which(command, path=env.get("PATH", os.environ.get("PATH")))
    if not found:
        raise FileNotFoundError(command)
    return found


def launch_arguments(arguments: list[str], cwd: str, env: dict) -> list[str]:
    """构造跨平台启动参数并拦截危险批处理字符。"""
    command, *args = arguments
    program = executable(command, cwd, env)
    suffix = Path(program).suffix.lower()
    if os.name == "nt" and suffix == ".ps1":
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", program, *args]
    if os.name == "nt" and suffix in (".cmd", ".bat"):
        # 批处理包装由系统 shell 启动，拒绝会被再次解释的字符。
        if any(any(char in arg for char in "&|<>^%!\r\n") for arg in [program, *args]):
            raise ConfigurationError(
                "Windows 批处理命令参数含 shell 特殊字符，请改用可执行程序路径"
            )
    return [program, *args]


async def terminate(process: asyncio.subprocess.Process) -> None:
    """终止子进程及其进程组。"""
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


async def run_process(arguments: list[str], cwd: str, env: dict) -> tuple[int, str]:
    """运行子进程并返回退出码与截断输出。"""
    process = await asyncio.create_subprocess_exec(
        *launch_arguments(arguments, cwd, env),
        cwd=cwd,
        env={**os.environ, **env},
        stdin=subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        start_new_session=os.name != "nt",
    )
    try:
        output, _ = await process.communicate()
        return process.returncode, output[:16384].decode("utf-8", errors="replace")
    finally:
        await terminate(process)
