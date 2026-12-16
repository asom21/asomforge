# 为组织实例创建、检查和移除稳定的 git worktree 工作目录。
# @author tianjun
import asyncio
import shutil
from dataclasses import dataclass
from pathlib import Path

from asomforge.configuration.errors import ConfigurationError


@dataclass
class InstanceWorkspace:
    """组织实例长期使用的目录、分支和隔离方式。"""

    path: Path
    branch: str
    kind: str
    is_git: bool = False


def _git() -> str:
    """查找 git 可执行文件，缺失时返回明确错误。"""
    executable = shutil.which("git")
    if not executable:
        raise ConfigurationError("未找到 git，无法创建组织工作树")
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


async def prepare_instance_workspace(
    root: Path, instance_id: str, project_path: str
) -> InstanceWorkspace:
    """为组织实例创建一次稳定的 worktree，非 git 目录退回共享目录。"""
    project = Path(project_path).expanduser().resolve()
    if not project.is_dir():
        raise ConfigurationError(f"工作区目录不存在：{project}")
    if not await is_git_repository(project):
        return InstanceWorkspace(path=project, branch="", kind="shared", is_git=False)
    target = (root / "workspaces" / "instances" / instance_id).resolve()
    if target.is_dir():
        branch = await _git_output(target, "rev-parse", "--abbrev-ref", "HEAD")
        return InstanceWorkspace(path=target, branch=branch, kind="worktree", is_git=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    branch = f"asomforge/org-{instance_id[:8]}"
    await _git_output(project, "worktree", "add", "-b", branch, str(target), "HEAD")
    return InstanceWorkspace(path=target, branch=branch, kind="worktree", is_git=True)


async def worktree_is_dirty(path: Path) -> bool:
    """判断 git 工作树是否存在未提交修改。"""
    if not path.is_dir():
        return False
    try:
        output = await _git_output(path, "status", "--porcelain")
    except ConfigurationError:
        return False
    return bool(output.strip())


async def remove_instance_workspace(project_path: str, path: Path) -> None:
    """移除组织实例的 worktree，保留其分支。"""
    project = Path(project_path).expanduser().resolve()
    if not path.is_dir() or path.resolve() == project.resolve():
        return
    if not await is_git_repository(project):
        return
    await _git_output(project, "worktree", "remove", "--force", str(path))
