# 编排桌面应用启动流程：日志与致命错误提示、单实例锁、后端线程、主窗口与托盘装配以及退出收尾。
# @author tianjun
import argparse
import logging
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from asomforge.desktop.autostart import get_autostart, set_autostart
from asomforge.desktop.backend import BackendServer, load_or_save_port
from asomforge.desktop.bridge import DesktopBridge
from asomforge.desktop.contracts import (
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
)
from asomforge.desktop.diagnostics import configure_file_logging, report_fatal
from asomforge.desktop.paths import (
    DEFAULT_PORT,
    allowed_roots,
    resolve_data_directory,
    resolve_ui_directory,
)
from asomforge.desktop.singleinstance import WINDOW_TITLE, InstanceLock, focus_existing_window
from asomforge.desktop.state import StateStore
from asomforge.desktop.tray import ToggleGate, Tray
from asomforge.desktop.window import DesktopWindow, clamp_bounds
from asomforge.main import create_app

logger = logging.getLogger(__name__)


@dataclass
class DesktopOptions:
    """保存桌面应用启动参数：目录覆盖项、开机自启标志与偏好端口。"""

    data_dir: Path | None = None
    workspace_dir: Path | None = None
    ui_dir: Path | None = None
    autostart: bool = False
    preferred_port: int = DEFAULT_PORT


def parse_args(argv: Sequence[str]) -> DesktopOptions:
    """解析桌面应用命令行参数，未知参数由 argparse 报错退出。"""
    parser = argparse.ArgumentParser(
        prog="asomforge.desktop",
        description="启动 AsomForge 桌面应用（主窗口、系统托盘与同进程后端）。",
    )
    parser.add_argument("--data-dir", type=Path, help="覆盖默认数据目录")
    parser.add_argument("--workspace-dir", type=Path, help="覆盖默认工作区目录")
    parser.add_argument("--ui-dir", type=Path, help="覆盖默认前端产物目录")
    parser.add_argument("--autostart", action="store_true", help="开机自启启动时隐藏主窗口")
    args = parser.parse_args(list(argv))
    return DesktopOptions(
        data_dir=args.data_dir,
        workspace_dir=args.workspace_dir,
        ui_dir=args.ui_dir,
        autostart=args.autostart,
    )


def icon_path() -> Path | None:
    """返回桌面图标文件路径，冻结包与开发态分别定位，文件不存在时返回 None。"""
    bundle_root = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle_root:
        candidate = Path(bundle_root) / "desktop" / "asomforge.ico"
    else:
        candidate = Path(__file__).resolve().parents[4] / "desktop" / "asomforge.ico"
    return candidate if candidate.is_file() else None


def _load_webview() -> Any:
    """延迟导入 pywebview 模块，避免导入阶段加载 GUI 库并便于测试注入替身。"""
    import webview

    return webview


def run_desktop(options: DesktopOptions) -> int:
    """启动桌面应用：配置日志后执行启动编排，并记录最终退出码。"""
    code = _launch(options)
    logger.info("桌面应用退出，退出码 %s", code)
    return code


def _startup_failure(detail: str, log_path: Path | None) -> str:
    """拼接致命启动失败提示，日志可用时附带实际日志文件路径。"""
    if log_path is None:
        return f"桌面应用启动失败：{detail}"
    return f"桌面应用启动失败：{detail}。请查看日志：{log_path}"


def _launch(options: DesktopOptions) -> int:
    """校验目录、前端产物与单实例后拉起后端、窗口和托盘，阻塞到退出并返回退出码。"""
    try:
        data_dir = resolve_data_directory(options.data_dir)
    except Exception:
        log_path = configure_file_logging(None)
        logger.exception("准备桌面数据目录失败")
        report_fatal(_startup_failure("无法准备桌面数据目录", log_path))
        return 1
    log_path = configure_file_logging(data_dir)
    try:
        ui_dir = resolve_ui_directory(options.ui_dir)
    except Exception:
        logger.exception("定位前端产物目录失败")
        report_fatal(_startup_failure("无法定位前端产物目录", log_path))
        return 1
    if not (ui_dir / "index.html").is_file():
        message = f"未找到前端产物 index.html，请先构建界面：{ui_dir}"
        print(message, file=sys.stderr)
        report_fatal(_startup_failure(message, log_path))
        return 1
    lock = InstanceLock()
    if not lock.acquire():
        focus_existing_window()
        return 0
    backend: BackendServer | None = None
    tray: Tray | None = None
    controller: DesktopWindow | None = None
    try:
        state_store = StateStore(data_dir)
        sock, port, state = load_or_save_port(state_store, options.preferred_port)
        app = create_app(data_dir, options.workspace_dir, ui_dir=ui_dir)
        backend = BackendServer(app, sock, port)
        backend.start()
        if not backend.wait_ready():
            logger.error("后端服务未能按时就绪，退出桌面应用")
            report_fatal(_startup_failure("后端服务未能按时就绪", log_path))
            return 1
        webview = _load_webview()

        def reveal(path: str) -> bool:
            """用系统默认程序打开指定路径，失败时返回 False。"""
            try:
                os.startfile(path)
            except OSError:
                logger.warning("打开路径失败：%s", path, exc_info=True)
                return False
            return True

        def notify(title: str, body: str) -> None:
            """把桌面通知转交给托盘，托盘尚未创建时忽略。"""
            if tray is not None:
                tray.notify(title, body)

        def pick_directory(start: str) -> str | None:
            """把前端的目录选择请求转交给主窗口控制器。"""
            return controller.pick_directory(start) if controller is not None else None

        def tray_running() -> bool:
            """托盘对象创建后以其实时状态为准，创建前视为可用以免关闭窗口误退出。"""
            if tray is None:
                return True
            return bool(getattr(tray, "running", True))

        bridge = DesktopBridge(
            state_store=state_store,
            roots=lambda: allowed_roots(data_dir),
            pick_directory=pick_directory,
            reveal=reveal,
            notifier=notify,
            autostart_get=get_autostart,
            autostart_set=set_autostart,
        )
        bounds = clamp_bounds(state.window) if state.window is not None else None
        window = webview.create_window(
            WINDOW_TITLE,
            f"http://127.0.0.1:{port}/",
            js_api=bridge,
            width=bounds.width if bounds is not None else DEFAULT_WINDOW_WIDTH,
            height=bounds.height if bounds is not None else DEFAULT_WINDOW_HEIGHT,
            x=bounds.x if bounds is not None else None,
            y=bounds.y if bounds is not None else None,
            min_size=(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT),
            hidden=options.autostart,
        )
        controller = DesktopWindow(
            window,
            webview,
            state_store,
            hidden=options.autostart,
            gate=ToggleGate(),
            tray_running=tray_running,
        )

        def quit_app() -> None:
            """标记退出并停止托盘、销毁主窗口以结束事件循环。"""
            controller.begin_quit()
            if tray is not None:
                try:
                    tray.stop()
                except Exception:
                    logger.exception("停止系统托盘失败")
            try:
                controller.destroy()
            except Exception:
                logger.exception("销毁主窗口失败")

        tray_icon = icon_path()
        tray = Tray(
            icon_path=tray_icon,
            on_toggle=controller.toggle,
            on_open_data=lambda: os.startfile(str(data_dir)),
            on_quit=quit_app,
            autostart_get=get_autostart,
            autostart_set=set_autostart,
            visible_get=controller.is_visible,
        )
        tray.start()
        webview.start(
            gui="edgechromium",
            icon=str(tray_icon) if tray_icon is not None else None,
            private_mode=False,
            storage_path=str(data_dir / "webview"),
        )
        return 0
    except Exception:
        logger.exception("桌面应用运行异常，正在退出")
        report_fatal(_startup_failure("运行异常", log_path))
        return 1
    finally:
        if tray is not None:
            try:
                tray.stop()
            except Exception:
                logger.exception("停止系统托盘失败")
        if backend is not None:
            try:
                backend.stop()
            except Exception:
                logger.exception("停止后端服务失败")
        if controller is not None:
            try:
                controller.save_bounds()
            except Exception:
                logger.exception("保存主窗口位置失败")
        lock.release()
