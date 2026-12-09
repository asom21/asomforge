# 为每次 Run 准备共享目录或 git worktree 工作区。
# @author tianjun
import asyncio
import shutil
from dataclasses import dataclass
from pathlib import Path

from asomforge.configuration.errors import ConfigurationError


@dataclass
class Workspace:
    """一次 Run 使用的目录、分支和模式。"""

    path: Path
    mode: str
    branch: str = ""
    is_git: bool = False


def _git() -> str:
    """查找 git 可执行文件，缺失时返回明确错误。"""
    executable = shutil.which("git")
    if not executable:
        raise ConfigurationError("未找到 git，无法创建隔离工作区；请安装 git 或改用共享目录")
    return executable


async def _git_output(cwd: Path, *args: str) -> str:
    """执行 git 命令并返回标准输出。"""
    process = await asyncio.create_subprocess_exec(
        _git(),
        *args,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        message = stderr.decode("utf-8", "replace").strip() or "git 命令失败"
        raise ConfigurationError(message)
    return stdout.decode("utf-8", "replace").strip()


async def is_git_repository(path: Path) -> bool:
    """判断目录是否位于 git 仓库中。"""
    try:
        await _git_output(path, "rev-parse", "--show-toplevel")
        return True
    except ConfigurationError:
        return False


async def prepare_workspace(
    root: Path,
    run_id: str,
    project_path: str,
    mode: str,
) -> Workspace:
    """按共享或 worktree 模式准备 Run 工作区。"""
    project = Path(project_path).expanduser()
    if not project.is_absolute():
        project = root / project
    project = project.resolve()
    if not project.is_dir():
        raise ConfigurationError(f"工作区目录不存在：{project}")
    is_git = await is_git_repository(project)
    if mode != "worktree" or not is_git:
        return Workspace(path=project, mode="shared", is_git=is_git)
    target = (root / "workspaces" / run_id).resolve()
    if target.is_dir():
        branch = await _git_output(target, "rev-parse", "--abbrev-ref", "HEAD")
        return Workspace(path=target, mode="worktree", branch=branch, is_git=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    branch = f"asomforge/run-{run_id[:8]}"
    await _git_output(project, "worktree", "add", "-b", branch, str(target), "HEAD")
    return Workspace(path=target, mode="worktree", branch=branch, is_git=True)
