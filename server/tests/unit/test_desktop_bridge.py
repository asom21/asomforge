# 验证桌面桥的起始目录解析、目录白名单校验与 js_api 方法委托行为。
# @author tianjun
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from asomforge.desktop.bridge import (
    DesktopBridge,
    is_allowed_directory,
    resolve_initial_directory,
)
from asomforge.desktop.contracts import DesktopState
from asomforge.desktop.state import StateStore


@dataclass(frozen=True)
class Layout:
    """汇总测试所需的数据根、工作区、越界目录、文件与缺失路径。"""

    data_root: Path
    nested: Path
    file: Path
    sibling: Path
    workspace: Path
    outside: Path
    missing: Path


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    """在临时目录下构造数据根、工作区与各类越界路径供测试复用。"""
    data_root = tmp_path / "data"
    nested = data_root / "artifacts" / "nested"
    nested.mkdir(parents=True)
    file_path = data_root / "note.txt"
    file_path.write_text("hello", encoding="utf-8")
    sibling = tmp_path / "data2" / "escape"
    sibling.mkdir(parents=True)
    workspace = tmp_path / "projects" / "alpha"
    workspace.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    return Layout(
        data_root=data_root,
        nested=nested,
        file=file_path,
        sibling=sibling,
        workspace=workspace,
        outside=outside,
        missing=data_root / "missing",
    )


def set_home(monkeypatch, home: Path) -> None:
    """把用户主目录环境变量指向指定目录，供 expanduser 展开波浪号。"""
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))


class RecordingStateStore(StateStore):
    """在真实状态存储上记录已保存的状态快照供断言。"""

    def __init__(self, data_root: Path):
        super().__init__(data_root)
        self.saved: list[DesktopState] = []

    def save(self, state: DesktopState) -> None:
        self.saved.append(state)
        super().save(state)


class FakeDesktopHost:
    """模拟窗口、通知与自启回调，记录调用参数并返回预设结果。"""

    def __init__(self, picked: str | None = None):
        self.picked = picked
        self.pick_starts: list[str] = []
        self.reveal_paths: list[str] = []
        self.reveal_result = True
        self.notifications: list[tuple[str, str]] = []
        self.autostart = False
        self.autostart_sets: list[bool] = []
        self.autostart_set_result: bool | None = None

    def pick_directory(self, start: str) -> str | None:
        self.pick_starts.append(start)
        return self.picked

    def reveal(self, path: str) -> bool:
        self.reveal_paths.append(path)
        return self.reveal_result

    def notify(self, title: str, body: str) -> None:
        self.notifications.append((title, body))

    def autostart_get(self) -> bool:
        return self.autostart

    def autostart_set(self, enabled: bool) -> bool:
        self.autostart_sets.append(enabled)
        result = enabled if self.autostart_set_result is None else self.autostart_set_result
        self.autostart = result
        return result


def build_bridge(
    store: StateStore, host: FakeDesktopHost, roots: list[Path] | None = None
) -> DesktopBridge:
    """用状态存储与模拟宿主回调构造桌面桥，白名单默认只含数据根。"""
    allowed_roots = roots if roots is not None else [store.path.parent]
    return DesktopBridge(
        state_store=store,
        roots=lambda: allowed_roots,
        pick_directory=host.pick_directory,
        reveal=host.reveal,
        notifier=host.notify,
        autostart_get=host.autostart_get,
        autostart_set=host.autostart_set,
    )


def test_resolve_initial_directory_prefers_valid_initial(layout, tmp_path):
    result = resolve_initial_directory(str(layout.nested), str(layout.workspace), tmp_path)
    assert result == layout.nested


def test_resolve_initial_directory_falls_back_to_valid_last_directory(layout, tmp_path):
    workspace = str(layout.workspace)
    assert resolve_initial_directory("", workspace, tmp_path) == layout.workspace
    assert resolve_initial_directory("   ", workspace, tmp_path) == layout.workspace
    assert resolve_initial_directory(str(layout.missing), workspace, tmp_path) == layout.workspace
    assert resolve_initial_directory(str(layout.file), workspace, tmp_path) == layout.workspace


def test_resolve_initial_directory_falls_back_to_home_when_both_invalid(layout, tmp_path):
    assert resolve_initial_directory("", "", tmp_path) == tmp_path
    missing = str(layout.missing)
    assert resolve_initial_directory(missing, missing, tmp_path) == tmp_path


def test_resolve_initial_directory_expands_tilde(layout, tmp_path, monkeypatch):
    set_home(monkeypatch, tmp_path)
    unused_home = tmp_path / "unused"
    assert resolve_initial_directory("~/projects/alpha", "", unused_home) == layout.workspace
    assert resolve_initial_directory("", "~/projects/alpha", unused_home) == layout.workspace


def test_is_allowed_directory_accepts_nested_directory_under_root(layout):
    result = is_allowed_directory(str(layout.nested), [layout.data_root])
    assert result == layout.nested.resolve()


def test_is_allowed_directory_accepts_root_itself_and_workspace_root(layout):
    roots = [layout.data_root, layout.workspace]
    assert is_allowed_directory(str(layout.data_root), roots) == layout.data_root.resolve()
    assert is_allowed_directory(str(layout.workspace), roots) == layout.workspace.resolve()


def test_is_allowed_directory_returns_resolved_path_and_accepts_workspace_subdirectory(layout):
    messy = str(layout.data_root / "artifacts" / ".." / "artifacts" / "nested")
    assert is_allowed_directory(messy, [layout.data_root]) == layout.nested.resolve()
    nested_workspace = layout.workspace / "sub"
    nested_workspace.mkdir()
    result = is_allowed_directory(str(nested_workspace), [layout.workspace])
    assert result == nested_workspace.resolve()


@pytest.mark.skipif(sys.platform != "win32", reason="仅在 Windows 大小写不敏感文件系统上验证")
def test_is_allowed_directory_ignores_case_differences_on_windows(layout):
    result = is_allowed_directory(str(layout.nested).upper(), [layout.data_root])
    assert result == layout.nested.resolve()


def test_is_allowed_directory_rejects_parent_traversal_escape(layout):
    roots = [layout.data_root, layout.workspace]
    escape = str(layout.data_root / ".." / "outside")
    assert is_allowed_directory(escape, roots) is None
    workspace_escape = str(layout.workspace / ".." / ".." / "outside")
    assert is_allowed_directory(workspace_escape, roots) is None


def test_is_allowed_directory_rejects_sibling_with_shared_name_prefix(layout):
    roots = [layout.data_root, layout.workspace]
    assert is_allowed_directory(str(layout.sibling), roots) is None


def test_is_allowed_directory_rejects_missing_path_and_file(layout):
    roots = [layout.data_root]
    assert is_allowed_directory(str(layout.missing), roots) is None
    assert is_allowed_directory(str(layout.file), roots) is None


def test_is_allowed_directory_rejects_empty_path_even_inside_root(layout, monkeypatch):
    monkeypatch.chdir(layout.data_root)
    assert is_allowed_directory("", [layout.data_root]) is None
    assert is_allowed_directory("   ", [layout.data_root]) is None


def test_is_allowed_directory_rejects_none_path(layout):
    assert is_allowed_directory(None, [layout.data_root]) is None


def test_resolve_initial_directory_accepts_none_arguments(layout, tmp_path):
    assert resolve_initial_directory(None, "", tmp_path) == tmp_path
    assert resolve_initial_directory("", None, tmp_path) == tmp_path


def test_bridge_exposes_only_the_five_js_api_methods(layout):
    bridge = build_bridge(StateStore(layout.data_root), FakeDesktopHost())
    public_names = sorted(name for name in dir(bridge) if not name.startswith("_"))
    assert public_names == [
        "get_autostart",
        "notify",
        "open_in_explorer",
        "select_directory",
        "set_autostart",
    ]


def test_select_directory_saves_picked_directory_and_returns_it(layout):
    store = RecordingStateStore(layout.data_root)
    store.save(DesktopState(port=4321, last_directory=str(layout.nested)))
    store.saved.clear()
    host = FakeDesktopHost(picked=str(layout.workspace))
    bridge = build_bridge(store, host)

    assert bridge.select_directory() == str(layout.workspace)

    assert host.pick_starts == [str(layout.nested)]
    assert len(store.saved) == 1
    saved = store.load()
    assert saved.last_directory == str(layout.workspace)
    assert saved.port == 4321


def test_select_directory_returns_none_and_skips_save_on_cancel_or_invalid_pick(layout):
    store = RecordingStateStore(layout.data_root)
    original = DesktopState(port=4321, last_directory=str(layout.nested))
    store.save(original)
    store.saved.clear()
    original_text = store.path.read_text("utf-8")

    for picked in [None, "", str(layout.missing), str(layout.file)]:
        host = FakeDesktopHost(picked=picked)
        bridge = build_bridge(store, host)
        assert bridge.select_directory() is None

    assert store.saved == []
    assert store.path.read_text("utf-8") == original_text
    assert store.load() == original


def test_select_directory_uses_home_then_last_directory_as_start(layout):
    host = FakeDesktopHost(picked=str(layout.workspace))
    bridge = build_bridge(StateStore(layout.data_root), host)

    bridge.select_directory()
    assert host.pick_starts == [str(Path.home())]

    host.picked = str(layout.nested)
    bridge.select_directory(str(layout.missing))
    assert host.pick_starts[-1] == str(layout.workspace)


def test_select_directory_prefers_valid_initial_over_last_directory(layout):
    host = FakeDesktopHost(picked=str(layout.workspace))
    store = StateStore(layout.data_root)
    store.save(DesktopState(last_directory=str(layout.workspace)))
    bridge = build_bridge(store, host)

    bridge.select_directory(str(layout.nested))

    assert host.pick_starts == [str(layout.nested)]


def test_select_directory_stores_and_returns_picked_tilde_text(layout, tmp_path, monkeypatch):
    set_home(monkeypatch, tmp_path)
    host = FakeDesktopHost(picked="~/projects/alpha")
    store = RecordingStateStore(layout.data_root)
    bridge = build_bridge(store, host)

    assert bridge.select_directory() == "~/projects/alpha"
    assert store.load().last_directory == "~/projects/alpha"
    assert host.pick_starts == [str(Path.home())]


def test_select_directory_keeps_state_changes_made_during_dialog(layout):
    store = StateStore(layout.data_root)

    def pick_and_update(start: str) -> str:
        """在模拟目录选择框打开期间写入端口，验证选择结果合并到最新状态。"""
        store.save(DesktopState(port=7654))
        return str(layout.workspace)

    bridge = DesktopBridge(
        state_store=store,
        roots=lambda: [layout.data_root],
        pick_directory=pick_and_update,
        reveal=lambda path: True,
        notifier=lambda title, body: None,
        autostart_get=lambda: False,
        autostart_set=lambda enabled: enabled,
    )

    assert bridge.select_directory() == str(layout.workspace)
    loaded = store.load()
    assert loaded.port == 7654
    assert loaded.last_directory == str(layout.workspace)


def test_open_in_explorer_reveals_resolved_allowed_path(layout):
    host = FakeDesktopHost()
    roots = [layout.data_root, layout.workspace]
    bridge = build_bridge(StateStore(layout.data_root), host, roots)

    messy = str(layout.data_root / "artifacts" / ".." / "artifacts" / "nested")
    assert bridge.open_in_explorer(messy) is True
    assert host.reveal_paths == [str(layout.nested.resolve())]

    assert bridge.open_in_explorer(str(layout.workspace)) is True
    assert host.reveal_paths[-1] == str(layout.workspace.resolve())

    host.reveal_result = False
    assert bridge.open_in_explorer(str(layout.workspace)) is False


def test_open_in_explorer_rejects_paths_outside_roots_without_calling_reveal(layout):
    host = FakeDesktopHost()
    bridge = build_bridge(StateStore(layout.data_root), host, [layout.data_root])
    escaping = str(layout.data_root / ".." / "outside")
    rejected = [
        escaping,
        str(layout.sibling),
        str(layout.workspace),
        str(layout.missing),
        str(layout.file),
        "",
    ]
    for path in rejected:
        assert bridge.open_in_explorer(path) is False
    assert host.reveal_paths == []


def test_notify_forwards_title_and_body_including_empty_text(layout):
    host = FakeDesktopHost()
    bridge = build_bridge(StateStore(layout.data_root), host)

    assert bridge.notify("任务完成", "正文") is None
    assert bridge.notify("", "") is None

    assert host.notifications == [("任务完成", "正文"), ("", "")]


def test_get_autostart_returns_injected_state(layout):
    host = FakeDesktopHost()
    bridge = build_bridge(StateStore(layout.data_root), host)

    assert bridge.get_autostart() is False
    host.autostart = True
    assert bridge.get_autostart() is True


def test_set_autostart_forwards_flag_and_returns_injected_result(layout):
    host = FakeDesktopHost()
    bridge = build_bridge(StateStore(layout.data_root), host)

    assert bridge.set_autostart(True) is True
    assert bridge.set_autostart(False) is False
    host.autostart_set_result = False
    assert bridge.set_autostart(True) is False

    assert host.autostart_sets == [True, False, True]
