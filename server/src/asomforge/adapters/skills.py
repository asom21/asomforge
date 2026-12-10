# 把节点引用的 Skill 文件写入平台 CLI 会发现的本地目录。
# @author tianjun
import json
import shutil
from pathlib import Path, PurePosixPath

from asomforge.configuration.errors import ConfigurationError

SKILL_DIRS = {
    "claude_code": Path(".claude") / "skills",
    "codex": Path(".agents") / "skills",
}
MANIFEST = ".asomforge-staged.json"


def _staged_names(root: Path) -> list[str]:
    """读取平台上次写入的 Skill 包名。"""
    try:
        names = json.loads((root / MANIFEST).read_text("utf-8"))
    except (OSError, ValueError):
        return []
    return [str(name) for name in names if isinstance(name, str) and name]


def stage_skills(platform: str, workspace_path: str, files: dict[str, bytes]) -> list[str]:
    """替换平台暂存的 Skill 文件并返回本次启用的 Skill 名称。"""
    base = SKILL_DIRS.get(platform)
    if base is None:
        raise ConfigurationError(f"平台不支持 Skill：{platform}")
    workspace = Path(workspace_path).resolve()
    root = (workspace / base).resolve()
    if not root.is_relative_to(workspace):
        raise ConfigurationError("Skill 目录不能指向工作区之外")
    if not files and not root.is_dir():
        return []
    staged: list[tuple[Path, bytes]] = []
    names: list[str] = []
    for key, content in files.items():
        relative = PurePosixPath(key)
        if relative.is_absolute() or ".." in relative.parts:
            raise ConfigurationError("Skill 文件路径不合法")
        target = root / Path(*relative.parts)
        staged.append((target, content))
        if relative.parts:
            names.append(relative.parts[0])
    root.mkdir(parents=True, exist_ok=True)
    for name in _staged_names(root):
        if "/" in name or "\\" in name or name in (".", ".."):
            continue
        previous = root / name
        if previous.is_symlink():
            previous.unlink()
        elif previous.is_dir():
            shutil.rmtree(previous)
        elif previous.is_file():
            previous.unlink()
    for target, content in staged:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.resolve().is_relative_to(root):
            raise ConfigurationError("Skill 文件路径超出工作区")
        target.write_bytes(content)
    enabled = sorted(set(names))
    (root / MANIFEST).write_text(json.dumps(enabled, ensure_ascii=False), encoding="utf-8")
    return enabled
