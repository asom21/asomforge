# 验证桌面单实例互斥、已有窗口前置与开机自启注册表读写行为。
# @author tianjun
import sys
from uuid import uuid4

import pytest

from asomforge.desktop import autostart, singleinstance
from asomforge.desktop.autostart import (
    RUN_KEY,
    VALUE_NAME,
    WinRegistry,
    autostart_command,
    get_autostart,
    set_autostart,
)
from asomforge.desktop.singleinstance import (
    ERROR_ALREADY_EXISTS,
    MUTEX_NAME,
    WINDOW_TITLE,
    InstanceLock,
    focus_existing_window,
)


class FakeMutexBackend:
    """模拟命名互斥量后端，记录创建与关闭调用并返回预设错误码。"""

    def __init__(self, last_error: int = 0, handle: int = 7):
        self.last_error_value = last_error
        self.handle = handle
        self.created_names: list[str] = []
        self.closed_handles: list[int] = []

    def create_mutex(self, name: str) -> int:
        self.created_names.append(name)
        return self.handle

    def last_error(self) -> int:
        return self.last_error_value

    def close_handle(self, handle: int) -> None:
        self.closed_handles.append(handle)


class FakeUser32:
    """模拟 user32 窗口枚举接口，按标题表回调并记录恢复与前置调用。"""

    def __init__(self, titles: dict[int, str]):
        self.titles = titles
        self.enumerated: list[int] = []
        self.show_calls: list[tuple[int, int]] = []
        self.foreground_calls: list[int] = []

    def EnumWindows(self, callback, lparam) -> int:
        for hwnd in self.titles:
            self.enumerated.append(hwnd)
            if not callback(hwnd, lparam):
                break
        return 1

    def GetWindowTextW(self, hwnd, buffer, size) -> int:
        title = self.titles[hwnd]
        buffer.value = title
        return len(title)

    def ShowWindow(self, hwnd, command) -> int:
        self.show_calls.append((hwnd, command))
        return 1

    def SetForegroundWindow(self, hwnd) -> int:
        self.foreground_calls.append(hwnd)
        return 1


class FakeRegistry:
    """用字典模拟注册表 Run 项，可预设读取异常以验证容错。"""

    def __init__(
        self,
        values: dict[str, str] | None = None,
        read_error: OSError | None = None,
    ):
        self.values = dict(values or {})
        self.read_error = read_error
        self.deleted: list[str] = []

    def read(self, name: str) -> str | None:
        if self.read_error is not None:
            raise self.read_error
        return self.values.get(name)

    def write(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete(self, name: str) -> None:
        self.deleted.append(name)
        self.values.pop(name, None)


def test_desktop_system_constants_match_contract():
    assert MUTEX_NAME == "Local\\AsomForge.Desktop.SingleInstance"
    assert WINDOW_TITLE == "AsomForge"
    assert ERROR_ALREADY_EXISTS == 183
    assert RUN_KEY == r"Software\Microsoft\Windows\CurrentVersion\Run"
    assert VALUE_NAME == "AsomForge"


def test_instance_lock_acquires_new_mutex_and_saves_handle():
    backend = FakeMutexBackend(last_error=0, handle=7)
    lock = InstanceLock(backend=backend)
    assert lock.acquire() is True
    assert backend.created_names == [MUTEX_NAME]
    assert lock._handle == 7
    assert lock.acquire() is True
    assert backend.created_names == [MUTEX_NAME]


def test_instance_lock_returns_false_when_mutex_already_exists():
    backend = FakeMutexBackend(last_error=ERROR_ALREADY_EXISTS, handle=7)
    lock = InstanceLock(backend=backend)
    assert lock.acquire() is False
    assert lock._handle is None
    assert backend.closed_handles == [7]
    lock.release()
    assert backend.closed_handles == [7]


def test_instance_lock_returns_false_when_mutex_creation_fails():
    backend = FakeMutexBackend(last_error=0, handle=0)
    lock = InstanceLock(backend=backend)
    assert lock.acquire() is False
    assert lock._handle is None
    assert backend.closed_handles == []


def test_instance_lock_release_closes_handle_once():
    backend = FakeMutexBackend(last_error=0, handle=7)
    lock = InstanceLock(name="Local\\Custom", backend=backend)
    assert lock.acquire() is True
    assert backend.created_names == ["Local\\Custom"]
    lock.release()
    lock.release()
    assert backend.closed_handles == [7]
    assert lock._handle is None


def test_instance_lock_release_without_acquire_is_noop():
    backend = FakeMutexBackend()
    InstanceLock(backend=backend).release()
    assert backend.closed_handles == []


def test_instance_lock_without_backend_is_true_on_non_windows(monkeypatch):
    monkeypatch.setattr(singleinstance, "IS_WINDOWS", False)
    lock = InstanceLock()
    assert lock.acquire() is True
    lock.release()


def test_instance_lock_injected_backend_runs_on_non_windows(monkeypatch):
    monkeypatch.setattr(singleinstance, "IS_WINDOWS", False)
    backend = FakeMutexBackend(last_error=ERROR_ALREADY_EXISTS)
    lock = InstanceLock(backend=backend)
    assert lock.acquire() is False
    assert backend.created_names == [MUTEX_NAME]


def test_focus_existing_window_restores_first_matching_window():
    user32 = FakeUser32({10: "Other", 42: WINDOW_TITLE, 50: WINDOW_TITLE})
    assert focus_existing_window(user32=user32) is True
    assert user32.enumerated == [10, 42]
    assert user32.show_calls == [(42, 9)]
    assert user32.foreground_calls == [42]


def test_focus_existing_window_returns_false_when_no_title_matches():
    user32 = FakeUser32({10: "Other", 11: f"{WINDOW_TITLE} - 2"})
    assert focus_existing_window(user32=user32) is False
    assert user32.enumerated == [10, 11]
    assert user32.show_calls == []
    assert user32.foreground_calls == []


def test_focus_existing_window_matches_custom_title():
    user32 = FakeUser32({1: WINDOW_TITLE, 2: "Custom"})
    assert focus_existing_window("Custom", user32=user32) is True
    assert user32.show_calls == [(2, 9)]
    assert user32.foreground_calls == [2]


def test_focus_existing_window_returns_false_on_non_windows_without_user32(monkeypatch):
    monkeypatch.setattr(singleinstance, "IS_WINDOWS", False)
    assert focus_existing_window() is False


def test_autostart_command_frozen_uses_quoted_executable():
    command = autostart_command(executable="C:/x/AsomForge.exe", frozen=True)
    assert command == '"C:/x/AsomForge.exe" --autostart'


def test_autostart_command_development_launches_module():
    command = autostart_command(executable="C:/Py/python.exe", frozen=False)
    assert command == '"C:/Py/python.exe" -m asomforge.desktop --autostart'
    assert "-m asomforge.desktop --autostart" in command


def test_autostart_command_defaults_to_sys_executable_and_frozen_flag(monkeypatch):
    monkeypatch.setattr(sys, "executable", "C:/Py/python.exe")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert autostart_command() == '"C:/Py/python.exe" --autostart'
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert autostart_command() == '"C:/Py/python.exe" -m asomforge.desktop --autostart'


def test_get_autostart_false_when_value_missing_or_empty():
    assert get_autostart(registry=FakeRegistry()) is False
    assert get_autostart(registry=FakeRegistry({VALUE_NAME: ""})) is False


def test_get_autostart_true_when_value_present():
    registry = FakeRegistry({VALUE_NAME: '"C:/x/AsomForge.exe" --autostart'})
    assert get_autostart(registry=registry) is True


def test_set_autostart_true_writes_command_and_returns_true(monkeypatch):
    monkeypatch.setattr(sys, "executable", "C:/Py/python.exe")
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    registry = FakeRegistry()
    assert set_autostart(True, registry=registry) is True
    value = registry.values[VALUE_NAME]
    assert value.startswith('"C:/Py/python.exe"')
    assert value.endswith("--autostart")
    assert "-m asomforge.desktop" in value


def test_set_autostart_true_prefers_explicit_command():
    registry = FakeRegistry()
    command = '"C:/x/AsomForge.exe" --autostart'
    assert set_autostart(True, command=command, registry=registry) is True
    assert registry.values == {VALUE_NAME: command}


def test_set_autostart_false_deletes_value_and_returns_false():
    registry = FakeRegistry({VALUE_NAME: '"C:/x/AsomForge.exe" --autostart'})
    assert set_autostart(False, registry=registry) is False
    assert registry.deleted == [VALUE_NAME]
    assert registry.values == {}


def test_set_autostart_false_without_existing_value_is_false():
    registry = FakeRegistry()
    assert set_autostart(False, registry=registry) is False
    assert registry.deleted == [VALUE_NAME]


def test_get_autostart_returns_false_when_registry_read_raises():
    registry = FakeRegistry(read_error=OSError("registry access denied"))
    assert get_autostart(registry=registry) is False


def test_win_registry_is_noop_on_non_windows(monkeypatch):
    monkeypatch.setattr(autostart, "IS_WINDOWS", False)
    registry = WinRegistry()
    assert registry.read(VALUE_NAME) is None
    registry.write(VALUE_NAME, '"C:/x/AsomForge.exe" --autostart')
    registry.delete(VALUE_NAME)


@pytest.mark.skipif(sys.platform != "win32", reason="仅验证 Windows 命名互斥量")
def test_windows_mutex_backend_blocks_second_acquire_until_release():
    name = f"Local\\AsomForge.Test.{uuid4().hex}"
    first = InstanceLock(name=name)
    second = InstanceLock(name=name)
    assert first.acquire() is True
    try:
        assert second.acquire() is False
    finally:
        first.release()
    second.release()
    assert second.acquire() is True
    second.release()


@pytest.mark.skipif(sys.platform != "win32", reason="仅验证 Windows 注册表只读行为")
def test_windows_registry_read_missing_value_returns_none():
    registry = WinRegistry()
    assert registry.read(f"{VALUE_NAME}.__missing_{uuid4().hex}") is None
