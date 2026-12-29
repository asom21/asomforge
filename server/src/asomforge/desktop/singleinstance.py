# 用命名互斥量保证桌面应用单实例运行，并恢复前置已有主窗口。
# @author tianjun
import ctypes
import sys
from typing import Protocol

MUTEX_NAME = "Local\\AsomForge.Desktop.SingleInstance"
WINDOW_TITLE = "AsomForge"
ERROR_ALREADY_EXISTS = 183
SW_RESTORE = 9
IS_WINDOWS = sys.platform == "win32"
_TITLE_BUFFER_LENGTH = 512


class MutexBackend(Protocol):
    """声明命名互斥量的创建、错误码读取与句柄关闭接口。"""

    def create_mutex(self, name: str) -> int: ...
    def last_error(self) -> int: ...
    def close_handle(self, handle: int) -> None: ...


class _Win32MutexBackend:
    """通过 kernel32 命名互斥量 API 实现默认互斥量后端。"""

    def __init__(self):
        """加载 kernel32 并声明所调用函数的参数与返回类型。"""
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        kernel32.CloseHandle.restype = ctypes.c_bool
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        kernel32.GetLastError.restype = ctypes.c_uint
        kernel32.GetLastError.argtypes = ()
        self._kernel32 = kernel32

    def create_mutex(self, name: str) -> int:
        """调用 CreateMutexW 创建或打开命名互斥量并返回句柄。"""
        return self._kernel32.CreateMutexW(None, False, name) or 0

    def last_error(self) -> int:
        """返回最近一次 Win32 调用记录的线程错误码。"""
        return self._kernel32.GetLastError()

    def close_handle(self, handle: int) -> None:
        """调用 CloseHandle 释放已持有的互斥量句柄。"""
        self._kernel32.CloseHandle(handle)


class InstanceLock:
    """持有桌面应用单实例命名互斥量，决定当前进程是否为主实例。"""

    def __init__(self, name: str = MUTEX_NAME, backend: MutexBackend | None = None):
        """记录互斥量名称、可注入后端与当前持有的句柄。"""
        self.name = name
        self._backend = backend
        self._handle: int | None = None

    def acquire(self) -> bool:
        """尝试取得命名互斥量，已有实例或创建失败时返回 False。"""
        if self._handle is not None:
            return True
        if self._backend is None:
            if not IS_WINDOWS:
                return True
            self._backend = _Win32MutexBackend()
        handle = self._backend.create_mutex(self.name)
        if not handle:
            return False
        if self._backend.last_error() == ERROR_ALREADY_EXISTS:
            self._backend.close_handle(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        """关闭持有的互斥量句柄并清空状态，未持有或重复调用为空操作。"""
        if self._backend is None or self._handle is None:
            return
        handle, self._handle = self._handle, None
        self._backend.close_handle(handle)


def focus_existing_window(title: str = WINDOW_TITLE, user32=None) -> bool:
    """枚举顶层窗口并把标题匹配的第一个窗口恢复前置到前台。"""
    if user32 is None:
        if not IS_WINDOWS:
            return False
        user32 = ctypes.windll.user32
    matched: list[int] = []

    def _collect(hwnd: int, _lparam: int) -> bool:
        """读取顶层窗口标题，命中目标标题时记录句柄并停止枚举。"""
        buffer = ctypes.create_unicode_buffer(_TITLE_BUFFER_LENGTH)
        user32.GetWindowTextW(hwnd, buffer, _TITLE_BUFFER_LENGTH)
        if buffer.value != title:
            return True
        matched.append(hwnd)
        return False

    callback_type = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
    callback = callback_type(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(_collect)
    user32.EnumWindows(callback, 0)
    if not matched:
        return False
    hwnd = matched[0]
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    return True
