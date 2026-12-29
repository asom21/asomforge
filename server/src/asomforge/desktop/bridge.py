# 暴露给桌面前端窗口的桥接接口：目录选择、白名单内打开目录、通知与开机自启。
# @author tianjun
import os
from collections.abc import Callable, Sequence
from pathlib import Path

from asomforge.desktop.state import StateStore


def resolve_initial_directory(initial: str | None, last_directory: str | None, home: Path) -> Path:
    """按有效初值、有效上次目录、用户主目录的顺序选出目录选择框的起始目录。"""
    initial = initial or ""
    last_directory = last_directory or ""
    if initial.strip():
        initial_path = Path(initial).expanduser()
        if initial_path.is_dir():
            return initial_path
    if last_directory.strip():
        last_path = Path(last_directory).expanduser()
        if last_path.is_dir():
            return last_path
    return home


def is_allowed_directory(path: str | None, roots: Sequence[Path]) -> Path | None:
    """判断路径是否为白名单根目录内的现有目录，命中时返回解析后的路径。"""
    if not isinstance(path, str) or not path.strip():
        return None
    candidate = Path(path).expanduser()
    if not candidate.is_dir():
        return None
    resolved = candidate.resolve()
    for root in roots:
        if _is_within(resolved, root.expanduser().resolve()):
            return resolved
    return None


def _is_within(resolved: Path, root: Path) -> bool:
    """按平台大小写规则比较路径字符串，判断已解析路径是否位于根目录内。"""
    resolved_key = os.path.normcase(str(resolved))
    root_key = os.path.normcase(str(root))
    if resolved_key == root_key:
        return True
    prefix = root_key if root_key.endswith(os.sep) else root_key + os.sep
    return resolved_key.startswith(prefix)


class DesktopBridge:
    """实现 pywebview js_api 的桌面桥，校验访问边界并委托注入的系统能力。"""

    def __init__(
        self,
        *,
        state_store: StateStore,
        roots: Callable[[], list[Path]],
        pick_directory: Callable[[str], str | None],
        reveal: Callable[[str], bool],
        notifier: Callable[[str, str], None],
        autostart_get: Callable[[], bool],
        autostart_set: Callable[[bool], bool],
    ):
        """保存状态存储与目录选择、打开目录、通知、自启等注入回调。"""
        self._state_store = state_store
        self._roots = roots
        self._pick_directory = pick_directory
        self._reveal = reveal
        self._notifier = notifier
        self._autostart_get = autostart_get
        self._autostart_set = autostart_set

    def select_directory(self, initial: str = "") -> str | None:
        """弹出目录选择框，选定有效目录后记为上次目录并返回，取消或无效时返回 None。"""
        state = self._state_store.load()
        start = resolve_initial_directory(initial, state.last_directory, Path.home())
        picked = self._pick_directory(str(start))
        if not picked or not Path(picked).expanduser().is_dir():
            return None
        # 选择框打开期间窗口状态可能已被写回，重新读取后只更新上次目录。
        latest = self._state_store.load()
        latest.last_directory = picked
        self._state_store.save(latest)
        return picked

    def open_in_explorer(self, path: str) -> bool:
        """在白名单根目录内打开资源管理器，越界或路径无效时不调用并返回 False。"""
        allowed = is_allowed_directory(path, self._roots())
        if allowed is None:
            return False
        return bool(self._reveal(str(allowed)))

    def notify(self, title: str, body: str) -> None:
        """把标题与正文原样交给注入的通知函数。"""
        self._notifier(title, body)

    def get_autostart(self) -> bool:
        """委托注入函数查询开机自启是否启用。"""
        return self._autostart_get()

    def set_autostart(self, enabled: bool) -> bool:
        """委托注入函数开关开机自启并返回其操作结果。"""
        return self._autostart_set(enabled)
