# 验证桌面应用参数解析、图标定位、托盘菜单与防抖，以及窗口、托盘、后端与单实例锁的编排。
# @author tianjun
import inspect
import logging
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from asomforge.desktop import diagnostics, runtime, tray
from asomforge.desktop import window as window_module
from asomforge.desktop.bridge import DesktopBridge
from asomforge.desktop.contracts import DesktopState, WindowBounds
from asomforge.desktop.paths import DEFAULT_PORT
from asomforge.desktop.runtime import DesktopOptions, parse_args
from asomforge.desktop.state import StateStore
from asomforge.desktop.tray import ToggleGate, Tray
from asomforge.desktop.window import (
    DesktopWindow,
    clamp_bounds,
    invoke_on_ui_thread,
    native_visible,
)


def test_parse_args_defaults_to_current_directory_and_port():
    options = parse_args([])
    assert options == DesktopOptions()
    assert options.data_dir is None
    assert options.workspace_dir is None
    assert options.ui_dir is None
    assert options.autostart is False
    assert options.preferred_port == DEFAULT_PORT


def test_parse_args_reads_all_flags(tmp_path):
    data_dir = tmp_path / "data"
    workspace_dir = tmp_path / "workspace"
    ui_dir = tmp_path / "ui"
    options = parse_args(
        [
            "--data-dir",
            str(data_dir),
            "--workspace-dir",
            str(workspace_dir),
            "--ui-dir",
            str(ui_dir),
            "--autostart",
        ]
    )
    assert options == DesktopOptions(
        data_dir=data_dir,
        workspace_dir=workspace_dir,
        ui_dir=ui_dir,
        autostart=True,
    )


def test_parse_args_rejects_unknown_argument():
    with pytest.raises(SystemExit) as excinfo:
        parse_args(["--unknown"])
    assert excinfo.value.code == 2


def test_toggle_gate_allows_first_toggle_and_blocks_within_interval():
    gate = ToggleGate()
    assert gate.should_toggle(now=100.0) is True
    assert gate.should_toggle(now=100.1) is False
    assert gate.should_toggle(now=100.3) is False
    assert gate.should_toggle(now=100.4) is True


def test_toggle_gate_blocked_calls_do_not_extend_interval():
    gate = ToggleGate()
    assert gate.should_toggle(now=10.0) is True
    assert gate.should_toggle(now=10.2) is False
    assert gate.should_toggle(now=10.3) is False
    assert gate.should_toggle(now=10.4) is True


def test_toggle_gate_supports_custom_interval():
    gate = ToggleGate()
    assert gate.should_toggle(now=0.0, interval=1.5) is True
    assert gate.should_toggle(now=1.0, interval=1.5) is False
    assert gate.should_toggle(now=1.6, interval=1.5) is True


def test_toggle_gate_uses_monotonic_clock_when_now_omitted(monkeypatch):
    ticks = iter([50.0, 50.1, 51.0])
    monkeypatch.setattr(tray.time, "monotonic", lambda: next(ticks))
    gate = ToggleGate()
    assert gate.should_toggle() is True
    assert gate.should_toggle() is False
    assert gate.should_toggle() is True


def test_icon_path_dev_layout_returns_existing_file(monkeypatch, tmp_path):
    fake_file = tmp_path / "server" / "src" / "asomforge" / "desktop" / "runtime.py"
    expected = tmp_path / "desktop" / "asomforge.ico"
    expected.parent.mkdir()
    expected.write_bytes(b"ico")
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    monkeypatch.setattr(runtime, "__file__", str(fake_file))
    assert runtime.icon_path() == expected


def test_icon_path_dev_layout_returns_none_when_file_missing(monkeypatch, tmp_path):
    fake_file = tmp_path / "server" / "src" / "asomforge" / "desktop" / "runtime.py"
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    monkeypatch.setattr(runtime, "__file__", str(fake_file))
    assert runtime.icon_path() is None


def test_icon_path_frozen_bundle(monkeypatch, tmp_path):
    bundle = tmp_path / "bundle"
    expected = bundle / "desktop" / "asomforge.ico"
    expected.parent.mkdir(parents=True)
    expected.write_bytes(b"ico")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    assert runtime.icon_path() == expected
    expected.unlink()
    assert runtime.icon_path() is None


class FakeMenuItem:
    """模拟 pystray 菜单项，解析动态文案与勾选回调并按签名触发动作。"""

    def __init__(self, text, action=None, checked=None, default=False):
        self.text_source = text
        self.action = action
        self.checked_source = checked
        self.default = default

    @property
    def text(self) -> str:
        return self.text_source(self) if callable(self.text_source) else self.text_source

    @property
    def checked(self) -> bool | None:
        if self.checked_source is None:
            return None
        return self.checked_source(self)

    def invoke(self, icon: Any) -> Any:
        if len(inspect.signature(self.action).parameters) == 0:
            return self.action()
        return self.action(icon, self)


class FakeMenu:
    """模拟 pystray 菜单，保存菜单项序列并暴露分隔符哨兵。"""

    SEPARATOR = object()

    def __init__(self, *items):
        self.items = tuple(items)


class FakeIcon:
    """模拟 pystray 图标，记录构造参数与运行、通知、停止调用并支持注入故障。"""

    created: list["FakeIcon"] = []
    run_error: Exception | None = None
    ready_after_start: bool = True

    def __init__(self, name, image, title, menu=None):
        self.name = name
        self.image = image
        self.title = title
        self.menu = menu
        self.runs = 0
        self.stops = 0
        self.notifications: list[tuple[str, str | None]] = []
        self.notify_error: Exception | None = None
        self.stop_error: Exception | None = None
        self._running = False
        FakeIcon.created.append(self)

    def run_detached(self):
        self.runs += 1
        if FakeIcon.run_error is not None:
            raise FakeIcon.run_error
        if FakeIcon.ready_after_start:
            self._running = True

    def notify(self, message, title=None):
        if self.notify_error is not None:
            raise self.notify_error
        self.notifications.append((message, title))

    def stop(self):
        self.stops += 1
        if self.stop_error is not None:
            raise self.stop_error
        self._running = False


class FakePilImage:
    """模拟 PIL 图像对象，支持上下文管理、RGBA 转换与来源记录。"""

    def __init__(self, path: Path | None = None, mode: str | None = None):
        self.path = path
        self.mode = mode
        self.closed = False

    def convert(self, mode: str) -> "FakePilImage":
        return FakePilImage(path=self.path, mode=mode)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.closed = True
        return False


def install_fake_tray_modules(monkeypatch, *, open_error: Exception | None = None):
    """把模拟的 pystray 与 PIL.Image 模块注入 sys.modules 并重置图标记录。"""
    fake_image = types.ModuleType("PIL.Image")
    fake_image.opened = []

    def open_image(path):
        fake_image.opened.append(Path(path))
        if open_error is not None:
            raise open_error
        return FakePilImage(path=Path(path))

    fake_image.open = open_image
    fake_pil = types.ModuleType("PIL")
    fake_pil.Image = fake_image
    fake_pystray = types.ModuleType("pystray")
    fake_pystray.Menu = FakeMenu
    fake_pystray.MenuItem = FakeMenuItem
    fake_pystray.Icon = FakeIcon
    monkeypatch.setitem(sys.modules, "pystray", fake_pystray)
    monkeypatch.setitem(sys.modules, "PIL", fake_pil)
    monkeypatch.setitem(sys.modules, "PIL.Image", fake_image)
    FakeIcon.created.clear()
    FakeIcon.run_error = None
    FakeIcon.ready_after_start = True
    return fake_image


@dataclass
class TrayHost:
    """保存托盘测试的回调记录与可切换的窗口可见、开机自启状态。"""

    visible: bool = True
    autostart: bool = False
    error: Exception | None = None
    toggles: list[str] = field(default_factory=list)
    opens: list[str] = field(default_factory=list)
    quits: list[str] = field(default_factory=list)
    autostart_sets: list[bool] = field(default_factory=list)

    def on_toggle(self) -> None:
        if self.error is not None:
            raise self.error
        self.toggles.append("toggle")

    def on_open_data(self) -> None:
        if self.error is not None:
            raise self.error
        self.opens.append("open")

    def on_quit(self) -> None:
        if self.error is not None:
            raise self.error
        self.quits.append("quit")

    def autostart_get(self) -> bool:
        if self.error is not None:
            raise self.error
        return self.autostart

    def autostart_set(self, enabled: bool) -> bool:
        if self.error is not None:
            raise self.error
        self.autostart_sets.append(enabled)
        self.autostart = enabled
        return enabled

    def visible_get(self) -> bool:
        return self.visible


def build_tray(host: TrayHost, icon_file: Path | None) -> Tray:
    """用测试宿主回调与图标文件路径构造托盘封装。"""
    return Tray(
        icon_path=icon_file,
        on_toggle=host.on_toggle,
        on_open_data=host.on_open_data,
        on_quit=host.on_quit,
        autostart_get=host.autostart_get,
        autostart_set=host.autostart_set,
        visible_get=host.visible_get,
    )


def make_icon_file(tmp_path: Path) -> Path:
    """在临时目录创建占位图标文件并返回路径。"""
    icon_file = tmp_path / "asomforge.ico"
    icon_file.write_bytes(b"ico")
    return icon_file


def test_tray_start_creates_icon_with_ordered_dynamic_menu(monkeypatch, tmp_path):
    fake_image = install_fake_tray_modules(monkeypatch)
    icon_file = make_icon_file(tmp_path)
    host = TrayHost(visible=True)
    tray_instance = build_tray(host, icon_file)

    tray_instance.start()

    assert len(FakeIcon.created) == 1
    icon = FakeIcon.created[0]
    assert icon.name == "asomforge"
    assert icon.title == "AsomForge"
    assert icon.image.mode == "RGBA"
    assert icon.image.path == icon_file
    assert fake_image.opened == [icon_file]
    assert icon.runs == 1
    items = icon.menu.items
    assert len(items) == 5
    toggle_item, autostart_item, open_item, separator, quit_item = items
    assert separator is FakeMenu.SEPARATOR
    assert toggle_item.default is True
    assert toggle_item.text == "隐藏主窗口"
    host.visible = False
    assert toggle_item.text == "显示主窗口"
    assert autostart_item.text == "开机自启"
    assert autostart_item.checked is False
    host.autostart = True
    assert autostart_item.checked is True
    assert open_item.text == "打开数据目录"
    assert quit_item.text == "退出"


def test_tray_menu_actions_dispatch_to_host_callbacks(monkeypatch, tmp_path):
    install_fake_tray_modules(monkeypatch)
    icon_file = make_icon_file(tmp_path)
    host = TrayHost()
    tray_instance = build_tray(host, icon_file)
    tray_instance.start()
    icon = FakeIcon.created[0]
    toggle_item, autostart_item, open_item, _separator, quit_item = icon.menu.items

    toggle_item.invoke(icon)
    assert host.toggles == ["toggle"]

    autostart_item.invoke(icon)
    assert host.autostart_sets == [True]
    assert host.autostart is True
    assert autostart_item.checked is True
    autostart_item.invoke(icon)
    assert host.autostart_sets == [True, False]
    assert host.autostart is False
    assert autostart_item.checked is False

    open_item.invoke(icon)
    assert host.opens == ["open"]

    quit_item.invoke(icon)
    assert host.quits == ["quit"]


def test_tray_menu_action_errors_are_logged_not_raised(monkeypatch, tmp_path, caplog):
    install_fake_tray_modules(monkeypatch)
    icon_file = make_icon_file(tmp_path)
    host = TrayHost(error=RuntimeError("boom"))
    tray_instance = build_tray(host, icon_file)
    tray_instance.start()
    icon = FakeIcon.created[0]
    toggle_item, autostart_item, open_item, _separator, quit_item = icon.menu.items

    with caplog.at_level(logging.ERROR, logger="asomforge.desktop.tray"):
        toggle_item.invoke(icon)
        autostart_item.invoke(icon)
        open_item.invoke(icon)
        quit_item.invoke(icon)

    assert caplog.text.count("boom") >= 4


def test_tray_autostart_checked_falls_back_to_false_when_getter_fails(
    monkeypatch, tmp_path, caplog
):
    install_fake_tray_modules(monkeypatch)
    host = TrayHost(error=RuntimeError("registry broken"))
    tray_instance = build_tray(host, make_icon_file(tmp_path))
    tray_instance.start()
    autostart_item = FakeIcon.created[0].menu.items[1]

    with caplog.at_level(logging.ERROR, logger="asomforge.desktop.tray"):
        assert autostart_item.checked is False

    assert "registry broken" in caplog.text


def test_tray_notify_and_stop_delegate_to_icon(monkeypatch, tmp_path):
    install_fake_tray_modules(monkeypatch)
    icon_file = make_icon_file(tmp_path)
    tray_instance = build_tray(TrayHost(), icon_file)

    tray_instance.notify("早", "未启动")
    tray_instance.stop()
    assert FakeIcon.created == []

    tray_instance.start()
    icon = FakeIcon.created[0]
    tray_instance.notify("标题", "正文")
    assert icon.notifications == [("正文", "标题")]
    tray_instance.stop()
    tray_instance.stop()
    assert icon.stops == 1
    tray_instance.notify("迟到", "忽略")
    assert icon.notifications == [("正文", "标题")]


def test_tray_notify_and_stop_swallow_icon_errors(monkeypatch, tmp_path, caplog):
    install_fake_tray_modules(monkeypatch)
    icon_file = make_icon_file(tmp_path)
    tray_instance = build_tray(TrayHost(), icon_file)
    tray_instance.start()
    icon = FakeIcon.created[0]
    icon.notify_error = RuntimeError("notify failed")
    icon.stop_error = RuntimeError("stop failed")

    with caplog.at_level(logging.ERROR, logger="asomforge.desktop.tray"):
        tray_instance.notify("t", "b")
        tray_instance.stop()
        tray_instance.stop()

    assert icon.stops == 1
    assert "notify failed" in caplog.text
    assert "stop failed" in caplog.text


def test_tray_start_is_noop_without_icon_file(monkeypatch, tmp_path, caplog):
    install_fake_tray_modules(monkeypatch)
    with caplog.at_level(logging.WARNING, logger="asomforge.desktop.tray"):
        build_tray(TrayHost(), None).start()
        build_tray(TrayHost(), tmp_path / "missing.ico").start()
    assert FakeIcon.created == []
    assert "图标" in caplog.text


def test_tray_start_is_noop_when_pystray_missing(monkeypatch, tmp_path, caplog):
    monkeypatch.setitem(sys.modules, "pystray", None)
    monkeypatch.setitem(sys.modules, "PIL", None)
    tray_instance = build_tray(TrayHost(), make_icon_file(tmp_path))
    with caplog.at_level(logging.WARNING, logger="asomforge.desktop.tray"):
        tray_instance.start()
    assert "托盘" in caplog.text
    tray_instance.notify("t", "b")
    tray_instance.stop()


def test_tray_start_is_noop_when_icon_load_fails(monkeypatch, tmp_path, caplog):
    install_fake_tray_modules(monkeypatch, open_error=OSError("bad ico"))
    tray_instance = build_tray(TrayHost(), make_icon_file(tmp_path))
    with caplog.at_level(logging.WARNING, logger="asomforge.desktop.tray"):
        tray_instance.start()
    assert FakeIcon.created == []
    assert "图标" in caplog.text


def test_tray_start_logs_and_stays_stopped_when_run_detached_fails(monkeypatch, tmp_path, caplog):
    install_fake_tray_modules(monkeypatch)
    FakeIcon.run_error = RuntimeError("run failed")
    tray_instance = build_tray(TrayHost(), make_icon_file(tmp_path))
    with caplog.at_level(logging.WARNING, logger="asomforge.desktop.tray"):
        tray_instance.start()
    assert "run failed" in caplog.text
    assert tray_instance.running is False
    tray_instance.notify("t", "b")
    tray_instance.stop()
    assert FakeIcon.created[0].stops == 0


def test_tray_running_follows_icon_lifecycle(monkeypatch, tmp_path):
    install_fake_tray_modules(monkeypatch)
    tray_instance = build_tray(TrayHost(), make_icon_file(tmp_path))
    assert tray_instance.running is False
    tray_instance.start()
    assert tray_instance.running is True
    tray_instance.stop()
    assert tray_instance.running is False


def test_wait_until_running_waits_for_running_flag(monkeypatch):
    class DelayedIcon:
        """在前两次读取运行标志后进入运行状态的模拟图标。"""

        def __init__(self):
            self.reads = 0

        @property
        def _running(self) -> bool:
            self.reads += 1
            return self.reads > 2

    monkeypatch.setattr(tray, "READY_POLL_INTERVAL", 0.001)
    icon = DelayedIcon()
    assert tray._wait_until_running(icon, timeout=1.0) is True
    assert icon.reads == 3


def test_wait_until_running_returns_false_after_timeout(monkeypatch):
    class NeverReadyIcon:
        """始终报告未进入运行状态的模拟图标。"""

        _running = False

    monkeypatch.setattr(tray, "READY_POLL_INTERVAL", 0.001)
    assert tray._wait_until_running(NeverReadyIcon(), timeout=0.02) is False


def test_tray_start_waits_until_icon_running(monkeypatch, tmp_path):
    install_fake_tray_modules(monkeypatch)
    tray_instance = build_tray(TrayHost(), make_icon_file(tmp_path))
    tray_instance.start()
    assert FakeIcon.created[0]._running is True
    assert tray_instance.running is True


def test_tray_start_warns_when_icon_not_running_in_time(monkeypatch, tmp_path, caplog):
    install_fake_tray_modules(monkeypatch)
    FakeIcon.ready_after_start = False
    monkeypatch.setattr(tray, "READY_TIMEOUT", 0.02)
    monkeypatch.setattr(tray, "READY_POLL_INTERVAL", 0.001)
    tray_instance = build_tray(TrayHost(), make_icon_file(tmp_path))
    with caplog.at_level(logging.WARNING, logger="asomforge.desktop.tray"):
        tray_instance.start()
    assert "就绪" in caplog.text
    assert tray_instance.running is True


class FakeNative:
    """模拟 WinForms 窗体，经 Invoke 同步执行传入委托并记录调用次数。"""

    def __init__(self):
        self.invoked = 0

    def Invoke(self, delegate):
        self.invoked += 1
        return delegate()


def test_invoke_on_ui_thread_uses_native_invoke_when_system_available(monkeypatch):
    monkeypatch.setitem(sys.modules, "System", types.SimpleNamespace(Action=lambda fn: fn))
    native = FakeNative()
    window = types.SimpleNamespace(native=native)
    calls: list[str] = []

    assert invoke_on_ui_thread(window, lambda: calls.append("run")) is True
    assert native.invoked == 1
    assert calls == ["run"]


def test_invoke_on_ui_thread_returns_false_when_unavailable_or_failing(monkeypatch):
    monkeypatch.delitem(sys.modules, "System", raising=False)
    calls: list[str] = []

    assert invoke_on_ui_thread(types.SimpleNamespace(native=None), lambda: None) is False
    assert invoke_on_ui_thread(types.SimpleNamespace(), lambda: None) is False
    assert invoke_on_ui_thread(types.SimpleNamespace(native=FakeNative()), lambda: None) is False

    def failing_invoke(_delegate):
        raise RuntimeError("marshal failed")

    window = types.SimpleNamespace(native=types.SimpleNamespace(Invoke=failing_invoke))
    assert invoke_on_ui_thread(window, lambda: calls.append("run")) is False
    assert calls == []


class FakeEvent:
    """模拟 pywebview 命名事件，保存处理器并按返回 False 的语义报告取消。"""

    def __init__(self):
        self.handlers: list[Any] = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def fire(self) -> bool:
        """同步调用全部处理器，任一返回 False 时返回 True 表示事件被取消。"""
        results = [handler() for handler in self.handlers]
        return any(result is False for result in results)


class FakeShown:
    """模拟 pywebview 窗口的 shown 事件，仅支持查询是否已触发。"""

    def __init__(self, shown: bool = True):
        self.shown = shown

    def is_set(self) -> bool:
        return self.shown


class FakeEvents:
    """模拟 pywebview 窗口事件集合，提供 closing 累加事件与 shown 查询。"""

    def __init__(self):
        self.closing = FakeEvent()
        self.shown = FakeShown()


class FakeWindow:
    """模拟 pywebview 窗口，记录显隐销毁与对话框调用并支持触发 closing 事件。"""

    def __init__(self, title: str, url: str, kwargs: dict[str, Any]):
        self.title = title
        self.url = url
        self.kwargs = kwargs
        self.events = FakeEvents()
        self.calls: list[str] = []
        self.dialog_calls: list[tuple[Any, str]] = []
        self.dialog_result: tuple[str, ...] | None = None
        self.native: Any = None
        self.x = 140
        self.y = 90
        self.width = 1300
        self.height = 800

    def show(self) -> None:
        self.calls.append("show")

    def restore(self) -> None:
        self.calls.append("restore")

    def hide(self) -> None:
        self.calls.append("hide")

    def destroy(self) -> None:
        """模拟销毁窗口：先触发 closing 事件，未被取消时才记录销毁调用。"""
        if not self.events.closing.fire():
            self.calls.append("destroy")

    def create_file_dialog(self, dialog_type: Any, directory: str = "") -> Any:
        self.dialog_calls.append((dialog_type, directory))
        return self.dialog_result


class FakeWebview:
    """模拟 pywebview 模块，记录窗口创建与启动参数并在 start 时执行驱动回调。"""

    class FileDialog:
        FOLDER = 20

    def __init__(self):
        self.windows: list[FakeWindow] = []
        self.start_kwargs: list[dict[str, Any]] = []
        self.driver: Any = None

    def create_window(self, title: str, url: str, **kwargs: Any) -> FakeWindow:
        window = FakeWindow(title, url, kwargs)
        self.windows.append(window)
        return window

    def start(self, func=None, **kwargs: Any) -> None:
        self.start_kwargs.append(kwargs)
        if self.driver is not None:
            self.driver(self.windows[0], self)


class FakeLock:
    """模拟单实例锁，返回预设获取结果并记录获取与释放调用。"""

    def __init__(self, acquire_result: bool = True):
        self.acquire_result = acquire_result
        self.acquired = 0
        self.released = False

    def acquire(self) -> bool:
        self.acquired += 1
        return self.acquire_result

    def release(self) -> None:
        self.released = True


class FakeBackend:
    """模拟同进程后端，记录启动停止调用并按预设返回就绪结果。"""

    def __init__(self, app: Any, sock: Any, port: int, ready: bool = True):
        self.app = app
        self.sock = sock
        self.port = port
        self.ready = ready
        self.started = 0
        self.ready_checks = 0
        self.stopped = 0

    def start(self) -> None:
        self.started += 1

    def wait_ready(self, timeout: float = 30.0) -> bool:
        self.ready_checks += 1
        return self.ready

    def stop(self, timeout: float = 10.0) -> None:
        self.stopped += 1


class FakeTray:
    """记录托盘构造参数以及启动、通知与停止调用。"""

    def __init__(self, options: dict[str, Any]):
        self.options = options
        self.started = 0
        self.stopped = 0
        self.running = True
        self.notifications: list[tuple[str, str]] = []

    def start(self) -> None:
        self.started += 1

    def stop(self) -> None:
        self.stopped += 1

    def notify(self, title: str, body: str) -> None:
        self.notifications.append((title, body))


@dataclass
class Harness:
    """汇总一次编排测试的临时目录、替身实例与调用记录。"""

    data_dir: Path
    ui_dir: Path
    icon: Path | None = None
    acquire_result: bool = True
    ready_result: bool = True
    tray_running: bool = True
    webview: FakeWebview = field(default_factory=FakeWebview)
    locks: list[FakeLock] = field(default_factory=list)
    backends: list[FakeBackend] = field(default_factory=list)
    trays: list[FakeTray] = field(default_factory=list)
    apps: list[object] = field(default_factory=list)
    app_calls: list[dict[str, Any]] = field(default_factory=list)
    focus_calls: list[str] = field(default_factory=list)
    port_calls: list[int] = field(default_factory=list)
    autostart_writes: list[bool] = field(default_factory=list)
    fatal: list[str] = field(default_factory=list)

    @property
    def resolved_data_dir(self) -> Path:
        return self.data_dir.expanduser().absolute()

    def options(self, **overrides: Any) -> DesktopOptions:
        """返回指向临时数据与前端目录并允许覆盖字段的桌面启动参数。"""
        values: dict[str, Any] = {"data_dir": self.data_dir, "ui_dir": self.ui_dir}
        values.update(overrides)
        return DesktopOptions(**values)


def remove_desktop_log_handlers() -> None:
    """从根日志器移除并关闭桌面日志文件处理器，避免测试之间串写或占用文件。"""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, diagnostics.HANDLER_MARKER, False):
            root.removeHandler(handler)
            handler.close()


@pytest.fixture
def harness(monkeypatch, tmp_path: Path):
    """在临时目录下创建数据与前端目录，注入桌面运行时替身并在用例结束后清理日志处理器。"""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    ui_dir = tmp_path / "ui"
    ui_dir.mkdir()
    (ui_dir / "index.html").write_text("<!doctype html>", encoding="utf-8")
    state = Harness(data_dir=data_dir, ui_dir=ui_dir)
    monkeypatch.setattr(window_module, "_virtual_screen", lambda: (0, 0, 1920, 1080))

    def make_lock():
        lock = FakeLock(state.acquire_result)
        state.locks.append(lock)
        return lock

    def make_backend(app, sock, port):
        backend = FakeBackend(app, sock, port, ready=state.ready_result)
        state.backends.append(backend)
        return backend

    def make_tray(**kwargs):
        fake_tray = FakeTray(kwargs)
        fake_tray.running = state.tray_running
        state.trays.append(fake_tray)
        return fake_tray

    def make_app(*args, **kwargs):
        app = object()
        state.apps.append(app)
        state.app_calls.append({"args": args, "kwargs": kwargs})
        return app

    def load_port(state_store, preferred=DEFAULT_PORT):
        state.port_calls.append(preferred)
        loaded = state_store.load()
        loaded.port = 18765
        return object(), 18765, loaded

    def get_autostart():
        return False

    def set_autostart(enabled):
        state.autostart_writes.append(enabled)
        return enabled

    monkeypatch.setattr(runtime, "InstanceLock", make_lock)
    monkeypatch.setattr(
        runtime, "focus_existing_window", lambda: state.focus_calls.append("focus") or True
    )
    monkeypatch.setattr(runtime, "BackendServer", make_backend)
    monkeypatch.setattr(runtime, "Tray", make_tray)
    monkeypatch.setattr(runtime, "create_app", make_app)
    monkeypatch.setattr(runtime, "load_or_save_port", load_port)
    monkeypatch.setattr(runtime, "get_autostart", get_autostart)
    monkeypatch.setattr(runtime, "set_autostart", set_autostart)
    monkeypatch.setattr(runtime, "icon_path", lambda: state.icon)
    monkeypatch.setattr(runtime, "_load_webview", lambda: state.webview)
    monkeypatch.setattr(runtime, "report_fatal", state.fatal.append)
    try:
        yield state
    finally:
        remove_desktop_log_handlers()


def record_window_flow(harness: Harness, autostart: bool) -> list[str]:
    """构造 webview 驱动回调，依次验证可见性、关闭隐藏、托盘切换、通知与退出销毁。"""
    checks: list[str] = []

    def driver(window: FakeWindow, _webview: FakeWebview) -> None:
        bridge = window.kwargs["js_api"]
        tray_options = harness.trays[0].options
        visible_get = tray_options["visible_get"]
        assert visible_get() is (not autostart)
        checks.append("initial")

        cancelled = window.events.closing.fire()
        assert cancelled is True
        assert window.calls.count("hide") == 1
        assert visible_get() is False
        checks.append("closing")

        tray_options["on_toggle"]()
        assert window.calls[-2:] == ["show", "restore"]
        assert visible_get() is True
        calls_after_show = len(window.calls)
        tray_options["on_toggle"]()
        assert len(window.calls) == calls_after_show
        checks.append("toggle")

        bridge.notify("构建完成", "任务已就绪")
        assert harness.trays[0].notifications == [("构建完成", "任务已就绪")]
        checks.append("notify")

        tray_options["on_quit"]()
        assert harness.trays[0].stopped == 1
        assert "destroy" in window.calls
        assert visible_get() is True
        checks.append("quit")

    harness.webview.driver = driver
    return checks


def test_run_desktop_focuses_existing_window_when_instance_lock_unavailable(harness):
    harness.acquire_result = False

    code = runtime.run_desktop(harness.options())

    assert code == 0
    assert harness.focus_calls == ["focus"]
    assert len(harness.locks) == 1
    assert harness.locks[0].acquired == 1
    assert harness.backends == []
    assert harness.app_calls == []
    assert harness.port_calls == []
    assert harness.trays == []
    assert harness.webview.windows == []
    assert harness.webview.start_kwargs == []


def test_run_desktop_reports_error_when_ui_bundle_missing(harness, capsys):
    (harness.ui_dir / "index.html").unlink()

    code = runtime.run_desktop(harness.options())

    assert code == 1
    assert harness.locks == []
    captured = capsys.readouterr()
    assert "index.html" in captured.err
    assert len(harness.fatal) == 1
    assert "index.html" in harness.fatal[0]
    expected_log = harness.resolved_data_dir / "logs" / "desktop.log"
    assert str(expected_log) in harness.fatal[0]


def test_run_desktop_cleans_up_when_backend_never_ready(harness):
    harness.ready_result = False

    code = runtime.run_desktop(harness.options())

    assert code == 1
    assert len(harness.backends) == 1
    assert harness.backends[0].started == 1
    assert harness.backends[0].ready_checks == 1
    assert harness.backends[0].stopped == 1
    assert harness.locks[0].released is True
    assert harness.trays == []
    assert harness.webview.windows == []
    log_file = harness.data_dir / "logs" / "desktop.log"
    assert log_file.is_file()
    log_text = log_file.read_text("utf-8")
    assert "后端服务未能按时就绪" in log_text
    assert len(harness.fatal) == 1
    assert "后端服务未能按时就绪" in harness.fatal[0]
    assert str(log_file) in harness.fatal[0]


@pytest.mark.parametrize("autostart", [False, True])
def test_run_desktop_orchestrates_window_tray_and_cleanup(harness, autostart):
    store = StateStore(harness.data_dir)
    store.save(DesktopState(port=18765))
    checks = record_window_flow(harness, autostart)

    code = runtime.run_desktop(harness.options(autostart=autostart))

    assert code == 0
    assert checks == ["initial", "closing", "toggle", "notify", "quit"]
    assert harness.port_calls == [DEFAULT_PORT]
    assert harness.app_calls == [
        {
            "args": (harness.resolved_data_dir, None),
            "kwargs": {"ui_dir": harness.ui_dir},
        }
    ]
    backend = harness.backends[0]
    assert backend.app is harness.apps[0]
    assert backend.port == 18765
    assert backend.started == 1
    assert backend.ready_checks == 1
    assert backend.stopped == 1

    window = harness.webview.windows[0]
    assert window.title == "AsomForge"
    assert window.url == "http://127.0.0.1:18765/"
    assert isinstance(window.kwargs["js_api"], DesktopBridge)
    assert window.kwargs["hidden"] is autostart
    assert window.kwargs["min_size"] == (1024, 680)
    assert window.kwargs["width"] == 1280
    assert window.kwargs["height"] == 820
    assert window.kwargs["x"] is None
    assert window.kwargs["y"] is None
    assert harness.webview.start_kwargs == [
        {
            "gui": "edgechromium",
            "icon": None,
            "private_mode": False,
            "storage_path": str(harness.resolved_data_dir / "webview"),
        }
    ]

    fake_tray = harness.trays[0]
    assert fake_tray.started == 1
    assert fake_tray.stopped == 2
    assert set(fake_tray.options) == {
        "icon_path",
        "on_toggle",
        "on_open_data",
        "on_quit",
        "autostart_get",
        "autostart_set",
        "visible_get",
    }
    assert fake_tray.options["icon_path"] is None
    assert fake_tray.options["autostart_get"]() is False
    assert fake_tray.options["autostart_set"](True) is True
    assert harness.autostart_writes == [True]

    assert harness.locks[0].released is True
    saved = store.load()
    assert saved.port == 18765
    assert saved.window == WindowBounds(x=140, y=90, width=1300, height=800)


def test_run_desktop_wires_bridge_callbacks_to_window_tray_and_os(harness, monkeypatch, tmp_path):
    started: list[str] = []

    def fake_startfile(path: str) -> None:
        started.append(path)

    monkeypatch.setattr(runtime.os, "startfile", fake_startfile, raising=False)
    results: dict[str, Any] = {}

    def driver(window: FakeWindow, _webview: FakeWebview) -> None:
        bridge = window.kwargs["js_api"]
        tray_options = harness.trays[0].options
        tray_options["on_open_data"]()
        results["revealed"] = bridge.open_in_explorer(str(harness.data_dir))
        outside = tmp_path / "outside"
        outside.mkdir()
        results["outside"] = bridge.open_in_explorer(str(outside))
        window.dialog_result = (str(harness.data_dir),)
        results["selected"] = bridge.select_directory()
        results["dialog_calls"] = list(window.dialog_calls)
        results["autostart"] = (bridge.get_autostart(), bridge.set_autostart(True))
        tray_options["on_quit"]()

    harness.webview.driver = driver
    code = runtime.run_desktop(harness.options())

    assert code == 0
    assert results["revealed"] is True
    assert results["outside"] is False
    assert results["selected"] is None
    assert results["dialog_calls"] == []
    assert results["autostart"] == (False, True)
    assert started == [str(harness.data_dir), str(harness.resolved_data_dir)]
    assert harness.autostart_writes == [True]
    saved = StateStore(harness.data_dir).load()
    assert saved.last_directory == ""


def test_run_desktop_pick_directory_marshals_onto_window_ui_thread(harness, monkeypatch):
    monkeypatch.setitem(sys.modules, "System", types.SimpleNamespace(Action=lambda fn: fn))
    results: dict[str, Any] = {}

    def driver(window: FakeWindow, _webview: FakeWebview) -> None:
        window.native = FakeNative()
        window.dialog_result = (str(harness.data_dir),)
        bridge = window.kwargs["js_api"]
        results["selected"] = bridge.select_directory()
        results["invoked"] = window.native.invoked
        harness.trays[0].options["on_quit"]()

    harness.webview.driver = driver
    code = runtime.run_desktop(harness.options())
    window = harness.webview.windows[0]

    assert code == 0
    assert results == {"selected": str(harness.data_dir), "invoked": 1}
    assert len(window.dialog_calls) == 1
    assert window.dialog_calls[0][0] == FakeWebview.FileDialog.FOLDER
    assert window.dialog_calls[0][1] != ""


def test_run_desktop_reveal_returns_false_when_startfile_fails(harness, monkeypatch):
    def failing_startfile(_path: str) -> None:
        raise OSError("no shell")

    monkeypatch.setattr(runtime.os, "startfile", failing_startfile, raising=False)
    results: dict[str, Any] = {}

    def driver(window: FakeWindow, _webview: FakeWebview) -> None:
        bridge = window.kwargs["js_api"]
        results["revealed"] = bridge.open_in_explorer(str(harness.data_dir))
        harness.trays[0].options["on_quit"]()

    harness.webview.driver = driver
    assert runtime.run_desktop(harness.options()) == 0
    assert results["revealed"] is False


def test_run_desktop_restores_saved_window_bounds_and_uses_icon(harness):
    bounds = WindowBounds(x=300, y=200, width=1100, height=720)
    StateStore(harness.data_dir).save(DesktopState(port=18765, window=bounds))
    icon_file = harness.data_dir / "icon.ico"
    icon_file.write_bytes(b"ico")
    harness.icon = icon_file

    def driver(window: FakeWindow, _webview: FakeWebview) -> None:
        harness.trays[0].options["on_quit"]()

    harness.webview.driver = driver
    code = runtime.run_desktop(
        harness.options(workspace_dir=harness.data_dir, preferred_port=18888)
    )

    assert code == 0
    window = harness.webview.windows[0]
    assert (window.kwargs["x"], window.kwargs["y"]) == (300, 200)
    assert (window.kwargs["width"], window.kwargs["height"]) == (1100, 720)
    assert harness.webview.start_kwargs[0]["icon"] == str(icon_file)
    assert harness.trays[0].options["icon_path"] == icon_file
    assert harness.port_calls == [18888]
    assert harness.app_calls[0]["args"] == (harness.resolved_data_dir, harness.data_dir)


def test_run_desktop_returns_error_and_cleans_up_when_window_start_fails(harness):
    def failing_driver(_window: FakeWindow, _webview: FakeWebview) -> None:
        raise RuntimeError("start failed")

    harness.webview.driver = failing_driver
    code = runtime.run_desktop(harness.options())

    assert code == 1
    assert harness.backends[0].stopped == 1
    assert harness.trays[0].stopped == 1
    assert harness.locks[0].released is True
    assert harness.webview.windows[0].calls == []
    saved = StateStore(harness.data_dir).load()
    assert saved.window == WindowBounds(x=140, y=90, width=1300, height=800)
    log_file = harness.data_dir / "logs" / "desktop.log"
    assert "start failed" in log_file.read_text("utf-8")
    assert len(harness.fatal) == 1
    assert "桌面应用启动失败" in harness.fatal[0]
    assert str(log_file) in harness.fatal[0]


@pytest.mark.parametrize(
    ("attribute", "value"),
    [("width", 0), ("height", -1), ("x", None), ("shown", False)],
)
def test_run_desktop_skips_bounds_save_when_geometry_invalid(harness, attribute, value):
    store = StateStore(harness.data_dir)
    store.save(DesktopState(port=18765))

    def driver(window: FakeWindow, _webview: FakeWebview) -> None:
        if attribute == "shown":
            window.events.shown.shown = value
        else:
            setattr(window, attribute, value)
        harness.trays[0].options["on_quit"]()

    harness.webview.driver = driver
    assert runtime.run_desktop(harness.options()) == 0
    assert store.load() == DesktopState(port=18765)


def test_main_parses_runtime_argv_and_returns_run_result(monkeypatch, tmp_path):
    from asomforge.desktop import __main__ as desktop_main

    recorded: list[DesktopOptions] = []

    def fake_run(options: DesktopOptions) -> int:
        recorded.append(options)
        return 7

    monkeypatch.setattr(desktop_main, "run_desktop", fake_run)
    monkeypatch.setattr(
        sys, "argv", ["asomforge.desktop", "--autostart", "--data-dir", str(tmp_path)]
    )
    assert desktop_main.main() == 7
    assert recorded == [DesktopOptions(data_dir=tmp_path, autostart=True)]


def test_run_desktop_reports_fatal_and_uses_fallback_log_when_data_dir_unavailable(
    harness, monkeypatch, tmp_path
):
    local_app_data = tmp_path / "localappdata"
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")

    code = runtime.run_desktop(harness.options(data_dir=blocker))

    assert code == 1
    assert harness.locks == []
    assert harness.backends == []
    log_file = local_app_data / "AsomForge" / "desktop.log"
    assert log_file.is_file()
    assert "准备桌面数据目录失败" in log_file.read_text("utf-8")
    assert len(harness.fatal) == 1
    assert "无法准备桌面数据目录" in harness.fatal[0]
    assert str(log_file) in harness.fatal[0]


def test_run_desktop_reports_fatal_when_ui_dir_resolution_fails(harness, monkeypatch):
    def failing_resolve(_explicit):
        raise OSError("ui broken")

    monkeypatch.setattr(runtime, "resolve_ui_directory", failing_resolve)

    code = runtime.run_desktop(harness.options())

    assert code == 1
    assert harness.locks == []
    log_file = harness.data_dir / "logs" / "desktop.log"
    assert "ui broken" in log_file.read_text("utf-8")
    assert len(harness.fatal) == 1
    assert "无法定位前端产物目录" in harness.fatal[0]
    assert str(log_file) in harness.fatal[0]


def test_run_desktop_allows_window_close_when_tray_not_running(harness):
    harness.tray_running = False
    results: dict[str, Any] = {}

    def driver(window: FakeWindow, _webview: FakeWebview) -> None:
        results["cancelled"] = window.events.closing.fire()
        results["calls"] = list(window.calls)

    harness.webview.driver = driver
    code = runtime.run_desktop(harness.options())

    assert code == 0
    assert results == {"cancelled": False, "calls": []}
    assert harness.trays[0].stopped == 1
    assert harness.backends[0].stopped == 1


def test_run_desktop_clamps_restored_window_bounds_to_screen(harness):
    offscreen = WindowBounds(x=5000, y=5000, width=1100, height=720)
    StateStore(harness.data_dir).save(DesktopState(port=18765, window=offscreen))

    def driver(_window: FakeWindow, _webview: FakeWebview) -> None:
        harness.trays[0].options["on_quit"]()

    harness.webview.driver = driver
    assert runtime.run_desktop(harness.options()) == 0
    window = harness.webview.windows[0]
    assert (window.kwargs["x"], window.kwargs["y"]) == (820, 360)
    assert (window.kwargs["width"], window.kwargs["height"]) == (1100, 720)


def test_clamp_bounds_keeps_window_inside_screen_unchanged():
    bounds = WindowBounds(x=300, y=200, width=1100, height=720)
    assert clamp_bounds(bounds, (0, 0, 1920, 1080)) == bounds


def test_clamp_bounds_pulls_offscreen_positions_back_into_screen():
    negative = WindowBounds(x=-200, y=-50, width=1000, height=700)
    assert clamp_bounds(negative, (0, 0, 1920, 1080)) == WindowBounds(
        x=0, y=0, width=1000, height=700
    )
    beyond = WindowBounds(x=1800, y=900, width=1000, height=700)
    assert clamp_bounds(beyond, (0, 0, 1920, 1080)) == WindowBounds(
        x=920, y=380, width=1000, height=700
    )


def test_clamp_bounds_pins_oversized_window_to_screen_origin():
    oversized = WindowBounds(x=100, y=100, width=3000, height=2000)
    assert clamp_bounds(oversized, (0, 0, 1920, 1080)) == WindowBounds(
        x=0, y=0, width=3000, height=2000
    )


def test_clamp_bounds_supports_virtual_screen_with_negative_origin():
    bounds = WindowBounds(x=-3000, y=200, width=1000, height=700)
    assert clamp_bounds(bounds, (-1920, 0, 3840, 1080)) == WindowBounds(
        x=-1920, y=200, width=1000, height=700
    )


def test_clamp_bounds_leaves_bounds_when_screen_invalid_or_unavailable(monkeypatch):
    bounds = WindowBounds(x=5000, y=5000, width=800, height=600)
    assert clamp_bounds(bounds, (0, 0, 0, 1080)) == bounds
    assert clamp_bounds(bounds, (0, 0, 1920, 0)) == bounds
    monkeypatch.setattr(window_module.sys, "platform", "linux")
    assert clamp_bounds(bounds) == bounds


class FakeIntPtr:
    """模拟 pythonnet IntPtr，支持 ToInt64 与整型转换。"""

    def __init__(self, value: int):
        self.value = value

    def ToInt64(self) -> int:
        """返回句柄整数值。"""
        return self.value

    def __int__(self) -> int:
        return self.value


def test_native_visible_reads_handle_through_user32(monkeypatch):
    calls: list[int] = []

    def is_window_visible(hwnd):
        calls.append(hwnd)
        return 1 if hwnd == 42 else 0

    fake_ctypes = types.SimpleNamespace(
        windll=types.SimpleNamespace(
            user32=types.SimpleNamespace(IsWindowVisible=is_window_visible)
        )
    )
    monkeypatch.setattr(window_module.sys, "platform", "win32")
    monkeypatch.setattr(window_module, "ctypes", fake_ctypes)
    with_handle = types.SimpleNamespace(native=types.SimpleNamespace(Handle=FakeIntPtr(42)))
    plain_handle = types.SimpleNamespace(native=types.SimpleNamespace(Handle=7))

    assert native_visible(with_handle) is True
    assert native_visible(plain_handle) is False
    assert calls == [42, 7]


def test_native_visible_returns_none_without_native_or_on_failure(monkeypatch):
    def failing(_hwnd):
        raise OSError("no window")

    fake_ctypes = types.SimpleNamespace(
        windll=types.SimpleNamespace(user32=types.SimpleNamespace(IsWindowVisible=failing))
    )
    monkeypatch.setattr(window_module.sys, "platform", "win32")
    monkeypatch.setattr(window_module, "ctypes", fake_ctypes)
    native = types.SimpleNamespace(native=types.SimpleNamespace(Handle=1))

    assert native_visible(types.SimpleNamespace(native=None)) is None
    assert native_visible(native) is None
    assert native_visible(types.SimpleNamespace()) is None
    monkeypatch.setattr(window_module.sys, "platform", "linux")
    assert native_visible(native) is None


def test_desktop_window_prefers_native_visibility_for_state_and_toggle(monkeypatch, tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    window = FakeWindow("AsomForge", "http://127.0.0.1/", {})
    monkeypatch.setattr(window_module, "native_visible", lambda _window: True)
    controller = DesktopWindow(
        window, FakeWebview(), StateStore(data_dir), hidden=True, gate=ToggleGate()
    )

    assert controller.is_visible() is True
    controller.toggle()
    assert window.calls == ["hide"]


def test_desktop_window_falls_back_to_local_flag_when_native_visibility_unknown(
    monkeypatch, tmp_path
):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    window = FakeWindow("AsomForge", "http://127.0.0.1/", {})
    monkeypatch.setattr(window_module, "native_visible", lambda _window: None)
    visible = DesktopWindow(
        window, FakeWebview(), StateStore(data_dir), hidden=False, gate=ToggleGate()
    )
    hidden = DesktopWindow(
        window, FakeWebview(), StateStore(data_dir), hidden=True, gate=ToggleGate()
    )

    assert visible.is_visible() is True
    assert hidden.is_visible() is False
    hidden.toggle()
    assert window.calls == ["show", "restore"]


def test_desktop_window_allows_close_when_tray_not_running(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    window = FakeWindow("AsomForge", "http://127.0.0.1/", {})
    controller = DesktopWindow(
        window,
        FakeWebview(),
        StateStore(data_dir),
        hidden=False,
        gate=ToggleGate(),
        tray_running=lambda: False,
    )

    assert controller.is_visible() is True
    assert window.events.closing.fire() is False
    assert window.calls == []
    window.destroy()
    assert window.calls == ["destroy"]


def test_desktop_window_defaults_to_hiding_on_close_without_tray_check(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    window = FakeWindow("AsomForge", "http://127.0.0.1/", {})
    controller = DesktopWindow(
        window, FakeWebview(), StateStore(data_dir), hidden=False, gate=ToggleGate()
    )

    assert window.events.closing.fire() is True
    assert window.calls == ["hide"]
    assert controller.is_visible() is False


def test_configure_file_logging_is_idempotent_and_writes_under_data_dir(tmp_path):
    data_dir = tmp_path / "data"
    try:
        first = diagnostics.configure_file_logging(data_dir)
        second = diagnostics.configure_file_logging(data_dir)
        marked = [
            handler
            for handler in logging.getLogger().handlers
            if getattr(handler, diagnostics.HANDLER_MARKER, False)
        ]
        assert first == data_dir / "logs" / "desktop.log"
        assert second == first
        assert len(marked) == 1
        logging.getLogger("asomforge.desktop.test").info("写入日志验证")
        assert "写入日志验证" in first.read_text("utf-8")
    finally:
        remove_desktop_log_handlers()


def test_fallback_log_path_uses_localappdata_or_home(monkeypatch, tmp_path):
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    assert diagnostics.fallback_log_path() == local / "AsomForge" / "desktop.log"
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert diagnostics.fallback_log_path() == Path.home() / ".asomforge" / "desktop.log"


def test_configure_file_logging_falls_back_and_skips_when_unwritable(monkeypatch, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    local_app_data = tmp_path / "localappdata"
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    try:
        fallback = diagnostics.configure_file_logging(blocker)
        assert fallback == local_app_data / "AsomForge" / "desktop.log"
        assert fallback.is_file()
        remove_desktop_log_handlers()
        broken_local = tmp_path / "broken-localappdata"
        broken_local.write_text("x", encoding="utf-8")
        monkeypatch.setenv("LOCALAPPDATA", str(broken_local))
        assert diagnostics.configure_file_logging(blocker) is None
    finally:
        remove_desktop_log_handlers()


def test_report_fatal_logs_and_shows_message_box_on_windows(monkeypatch, caplog):
    calls: list[tuple[Any, ...]] = []
    fake_ctypes = types.SimpleNamespace(
        windll=types.SimpleNamespace(
            user32=types.SimpleNamespace(MessageBoxW=lambda *args: calls.append(args) or 1)
        )
    )
    monkeypatch.setattr(diagnostics.sys, "platform", "win32")
    monkeypatch.setattr(diagnostics, "ctypes", fake_ctypes)

    with caplog.at_level(logging.ERROR, logger="asomforge.desktop.diagnostics"):
        diagnostics.report_fatal("启动失败")

    assert calls == [(None, "启动失败", "AsomForge", 0x10)]
    assert "启动失败" in caplog.text


def test_report_fatal_swallows_dialog_errors_and_skips_non_windows(monkeypatch):
    def failing(*_args):
        raise OSError("no desktop")

    monkeypatch.setattr(diagnostics.sys, "platform", "win32")
    monkeypatch.setattr(
        diagnostics,
        "ctypes",
        types.SimpleNamespace(
            windll=types.SimpleNamespace(user32=types.SimpleNamespace(MessageBoxW=failing))
        ),
    )
    diagnostics.report_fatal("第一处")

    calls: list[tuple[Any, ...]] = []
    monkeypatch.setattr(diagnostics.sys, "platform", "linux")
    monkeypatch.setattr(
        diagnostics,
        "ctypes",
        types.SimpleNamespace(
            windll=types.SimpleNamespace(
                user32=types.SimpleNamespace(MessageBoxW=lambda *args: calls.append(args))
            )
        ),
    )
    diagnostics.report_fatal("第二处")
    assert calls == []
