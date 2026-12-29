# 定义托盘切换防抖门控与系统托盘封装，提供显隐切换、开机自启、打开数据目录、通知与退出。
# @author tianjun
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
READY_TIMEOUT = 5.0
READY_POLL_INTERVAL = 0.02


def _wait_until_running(icon: Any, timeout: float | None = None) -> bool:
    """轮询等待 pystray 图标进入运行状态，超时前未就绪时返回 False。"""
    if timeout is None:
        timeout = READY_TIMEOUT
    deadline = time.monotonic() + timeout
    while True:
        # pystray 0.19 在运行线程调用 _mark_ready 前 _running 为 False，此时 stop() 无效。
        if getattr(icon, "_running", True):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(READY_POLL_INTERVAL)


class ToggleGate:
    """用单调时钟抑制间隔内的重复切换触发，避免托盘双击导致窗口反复显隐。"""

    def __init__(self):
        """初始化上次放行时间并创建保护锁，保证托盘线程与回调读取一致。"""
        self._lock = threading.Lock()
        self._last: float | None = None

    def should_toggle(self, now: float | None = None, interval: float = 0.35) -> bool:
        """判断本次切换是否放行，间隔内的调用返回 False 且不更新时间。"""
        current = time.monotonic() if now is None else now
        with self._lock:
            if self._last is not None and current - self._last < interval:
                return False
            self._last = current
            return True


class Tray:
    """封装 pystray 托盘图标，菜单动作与状态查询全部委托注入的回调。"""

    def __init__(
        self,
        *,
        icon_path: Path | None,
        on_toggle: Callable[[], None],
        on_open_data: Callable[[], None],
        on_quit: Callable[[], None],
        autostart_get: Callable[[], bool],
        autostart_set: Callable[[bool], bool],
        visible_get: Callable[[], bool],
    ):
        """保存图标路径与主窗口切换、数据目录、退出、自启和可见性回调。"""
        self._icon_path = icon_path
        self._on_toggle = on_toggle
        self._on_open_data = on_open_data
        self._on_quit = on_quit
        self._autostart_get = autostart_get
        self._autostart_set = autostart_set
        self._visible_get = visible_get
        self._lock = threading.Lock()
        self._icon: Any = None

    @property
    def running(self) -> bool:
        """返回托盘图标是否已创建启动且尚未停止。"""
        with self._lock:
            return self._icon is not None

    def start(self) -> None:
        """加载图标并创建、启动托盘图标，缺依赖或图标无效时记录警告后跳过。"""
        with self._lock:
            if self._icon is not None:
                return
        try:
            import pystray
            from PIL import Image
        except ImportError:
            logger.warning("未安装 pystray 或 Pillow，系统托盘不可用")
            return
        image = self._load_image(Image)
        if image is None:
            return
        menu = pystray.Menu(
            pystray.MenuItem(self._toggle_text, self._handle_toggle, default=True),
            pystray.MenuItem("开机自启", self._handle_autostart, checked=self._autostart_checked),
            pystray.MenuItem("打开数据目录", self._handle_open_data),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", self._handle_quit),
        )
        try:
            icon = pystray.Icon("asomforge", image, "AsomForge", menu=menu)
        except Exception:
            logger.warning("创建系统托盘图标失败", exc_info=True)
            return
        with self._lock:
            self._icon = icon
        try:
            icon.run_detached()
        except Exception:
            with self._lock:
                self._icon = None
            logger.warning("启动系统托盘失败", exc_info=True)
            return
        if not _wait_until_running(icon):
            logger.warning("系统托盘图标未在超时时间内就绪")

    def notify(self, title: str, body: str) -> None:
        """以系统气泡展示标题与正文，托盘未启动时忽略，发送失败只记录日志。"""
        with self._lock:
            icon = self._icon
        if icon is None:
            return
        try:
            icon.notify(body, title)
        except Exception:
            logger.exception("发送系统托盘通知失败")

    def stop(self) -> None:
        """停止托盘图标线程，未启动或重复调用为空操作，停止失败只记录日志。"""
        with self._lock:
            icon, self._icon = self._icon, None
        if icon is None:
            return
        try:
            icon.stop()
        except Exception:
            logger.exception("停止系统托盘失败")

    def _load_image(self, image_module: Any) -> Any:
        """读取图标文件并转为 RGBA 图像，缺失或解码失败时记录警告并返回 None。"""
        if self._icon_path is None or not self._icon_path.is_file():
            logger.warning("未找到托盘图标文件：%s", self._icon_path)
            return None
        try:
            with image_module.open(self._icon_path) as image:
                return image.convert("RGBA")
        except Exception:
            logger.warning("读取托盘图标失败：%s", self._icon_path, exc_info=True)
            return None

    def _toggle_text(self, _item: Any) -> str:
        """按主窗口当前是否可见返回切换菜单项的动态文案。"""
        return "隐藏主窗口" if self._visible_get() else "显示主窗口"

    def _autostart_checked(self, _item: Any) -> bool:
        """读取当前开机自启状态供菜单显示勾选，读取失败按未启用处理。"""
        try:
            return bool(self._autostart_get())
        except Exception:
            logger.exception("读取开机自启状态失败")
            return False

    def _handle_toggle(self) -> None:
        """响应托盘默认点击与切换菜单项，调用注入的主窗口切换回调。"""
        self._dispatch("切换主窗口", self._on_toggle)

    def _handle_autostart(self) -> None:
        """响应开机自启菜单项，把当前自启状态取反后写回。"""
        self._dispatch("切换开机自启", self._toggle_autostart)

    def _handle_open_data(self) -> None:
        """响应打开数据目录菜单项，调用注入的数据目录回调。"""
        self._dispatch("打开数据目录", self._on_open_data)

    def _handle_quit(self) -> None:
        """响应退出菜单项，调用注入的应用退出回调。"""
        self._dispatch("退出应用", self._on_quit)

    def _toggle_autostart(self) -> None:
        """把开机自启状态切换到当前状态的反面。"""
        self._autostart_set(not self._autostart_get())

    def _dispatch(self, label: str, action: Callable[[], None]) -> None:
        """执行托盘回调并捕获异常记录日志，避免异常打断托盘线程。"""
        try:
            action()
        except Exception:
            logger.exception("托盘操作失败：%s", label)
