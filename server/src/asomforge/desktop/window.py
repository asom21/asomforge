# 封装桌面主窗口控制：显隐切换、关闭拦截、位置保存与约束、目录选择与退出销毁。
# @author tianjun
import ctypes
import logging
import sys
import threading
from collections.abc import Callable
from typing import Any

from asomforge.desktop.contracts import WindowBounds
from asomforge.desktop.state import StateStore
from asomforge.desktop.tray import ToggleGate

logger = logging.getLogger(__name__)

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


def _virtual_screen() -> tuple[int, int, int, int] | None:
    """读取 Windows 虚拟桌面矩形（左上角与宽高），非 Windows 或读取失败时返回 None。"""
    if sys.platform != "win32":
        return None
    try:
        get_metric = ctypes.windll.user32.GetSystemMetrics
        rect = (
            get_metric(SM_XVIRTUALSCREEN),
            get_metric(SM_YVIRTUALSCREEN),
            get_metric(SM_CXVIRTUALSCREEN),
            get_metric(SM_CYVIRTUALSCREEN),
        )
    except Exception:
        return None
    return rect


def clamp_bounds(
    bounds: WindowBounds, screen: tuple[int, int, int, int] | None = None
) -> WindowBounds:
    """把窗口位置约束到屏幕矩形内，尺寸超出屏幕时固定在屏幕左上角。"""
    if screen is None:
        screen = _virtual_screen()
    if screen is None:
        return bounds
    vx, vy, vw, vh = screen
    if vw <= 0 or vh <= 0:
        return bounds
    x = min(max(bounds.x, vx), max(vx, vx + vw - bounds.width))
    y = min(max(bounds.y, vy), max(vy, vy + vh - bounds.height))
    if x == bounds.x and y == bounds.y:
        return bounds
    return bounds.model_copy(update={"x": x, "y": y})


def native_visible(window: Any) -> bool | None:
    """读取窗口原生句柄的当前可见性，非 Windows、无原生句柄或读取失败时返回 None。"""
    if sys.platform != "win32":
        return None
    native = getattr(window, "native", None)
    if native is None:
        return None
    try:
        handle = native.Handle
        to_int64 = getattr(handle, "ToInt64", None)
        hwnd = int(to_int64()) if callable(to_int64) else int(handle)
        return bool(ctypes.windll.user32.IsWindowVisible(hwnd))
    except Exception:
        return None


def invoke_on_ui_thread(window: Any, callback: Callable[[], None]) -> bool:
    """经 WinForms Invoke 把回调编组到窗口 UI 线程同步执行，无法编组时返回 False。"""
    native = getattr(window, "native", None)
    if native is None:
        return False
    try:
        from System import Action
    except ImportError:
        return False
    try:
        native.Invoke(Action(callback))
    except Exception:
        logger.warning("窗口 UI 线程编组失败", exc_info=True)
        return False
    return True


class DesktopWindow:
    """封装 pywebview 主窗口的可见状态、关闭拦截、位置保存、目录选择与退出销毁。"""

    def __init__(
        self,
        window: Any,
        webview: Any,
        state_store: StateStore,
        *,
        hidden: bool,
        gate: ToggleGate,
        tray_running: Callable[[], bool] | None = None,
    ):
        """绑定窗口与状态存储，记录初始可见状态并注册关闭拦截处理器。"""
        self._window = window
        self._webview = webview
        self._state_store = state_store
        self._quitting = threading.Event()
        self._visible = threading.Event()
        if not hidden:
            self._visible.set()
        self._gate = gate
        self._tray_running = tray_running
        window.events.closing += self._on_closing

    def is_visible(self) -> bool:
        """返回主窗口当前可见性，优先读取原生窗口句柄，读取不到时回退本地记录。"""
        native = native_visible(self._window)
        if native is not None:
            return native
        return self._visible.is_set()

    def show(self) -> None:
        """显示并恢复主窗口，同时记录主窗口为可见。"""
        self._window.show()
        self._window.restore()
        self._visible.set()

    def hide(self) -> None:
        """隐藏主窗口到托盘，同时记录主窗口为不可见。"""
        self._window.hide()
        self._visible.clear()

    def toggle(self) -> None:
        """经防抖门控后按当前可见状态在显示与隐藏主窗口之间切换。"""
        if not self._gate.should_toggle():
            return
        if self.is_visible():
            self.hide()
        else:
            self.show()

    def pick_directory(self, start: str) -> str | None:
        """在窗口 UI 线程弹出目录选择框并返回首个选中目录，无法编组或取消时返回 None。"""
        picked: list[str | None] = [None]

        def choose() -> None:
            """打开系统目录选择框并把首个选中结果写入闭包槽位。"""
            try:
                result = self._window.create_file_dialog(
                    self._webview.FileDialog.FOLDER, directory=start
                )
            except Exception:
                logger.exception("打开目录选择对话框失败")
                return
            picked[0] = str(result[0]) if result else None

        if not invoke_on_ui_thread(self._window, choose):
            logger.warning("无法在窗口 UI 线程弹出目录选择框，已跳过")
            return None
        return picked[0]

    def save_bounds(self) -> None:
        """读取主窗口位置与尺寸并写回桌面状态，未显示、读取失败或尺寸非正时跳过。"""
        shown = getattr(getattr(self._window, "events", None), "shown", None)
        if shown is not None and not shown.is_set():
            return
        try:
            bounds = WindowBounds(
                x=int(self._window.x),
                y=int(self._window.y),
                width=int(self._window.width),
                height=int(self._window.height),
            )
        except Exception:
            logger.debug("主窗口位置不可用，跳过保存", exc_info=True)
            return
        if bounds.width <= 0 or bounds.height <= 0:
            return
        try:
            latest = self._state_store.load()
            latest.window = bounds
            self._state_store.save(latest)
        except Exception:
            logger.exception("保存主窗口位置失败")

    def begin_quit(self) -> None:
        """标记进入退出流程，使后续关闭事件放行窗口销毁。"""
        self._quitting.set()

    def destroy(self) -> None:
        """销毁主窗口以结束 pywebview 事件循环。"""
        self._window.destroy()

    def _on_closing(self) -> bool:
        """保存窗口位置，退出中或托盘不可用时放行关闭，否则取消关闭并隐藏到托盘。"""
        self.save_bounds()
        if self._quitting.is_set():
            return True
        if self._tray_running is not None and not self._tray_running():
            self._quitting.set()
            return True
        self.hide()
        return False
