# 配置桌面运行时文件日志，并在致命启动失败时弹出原生错误对话框告知用户。
# @author tianjun
import ctypes
import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

HANDLER_MARKER = "_asomforge_desktop_file_handler"
_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def fallback_log_path() -> Path:
    """返回数据目录不可用时使用的用户本地日志文件路径。"""
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "AsomForge" / "desktop.log"
    return Path.home() / ".asomforge" / "desktop.log"


def configure_file_logging(data_dir: Path | None) -> Path | None:
    """在根日志器上挂载桌面日志文件处理器，幂等且失败时静默跳过，返回实际日志路径。"""
    root = logging.getLogger()
    candidates = [fallback_log_path()]
    if data_dir is not None:
        candidates.insert(0, data_dir / "logs" / "desktop.log")
    existing = next(
        (handler for handler in root.handlers if getattr(handler, HANDLER_MARKER, False)), None
    )
    if existing is not None:
        existing_path = Path(existing.baseFilename)
        if any(_same_path(existing_path, candidate) for candidate in candidates):
            return existing_path
    for path in candidates:
        handler = _open_file_handler(path)
        if handler is None:
            continue
        if existing is not None:
            root.removeHandler(existing)
            existing.close()
        setattr(handler, HANDLER_MARKER, True)
        root.addHandler(handler)
        if root.getEffectiveLevel() > logging.INFO:
            root.setLevel(logging.INFO)
        return Path(handler.baseFilename)
    if existing is not None:
        return Path(existing.baseFilename)
    return None


def report_fatal(message: str) -> None:
    """记录致命启动错误，并在 Windows 上弹出原生错误对话框告知用户。"""
    logger.error(message)
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.user32.MessageBoxW(None, message, "AsomForge", 0x10)
    except Exception:
        logger.debug("弹出启动错误对话框失败", exc_info=True)


def _same_path(first: Path, second: Path) -> bool:
    """按 Windows 路径规则比较两个日志路径是否指向同一文件。"""
    return os.path.normcase(str(first)) == os.path.normcase(str(second))


def _open_file_handler(path: Path) -> logging.FileHandler | None:
    """创建指向指定文件的日志处理器，目录创建或打开失败时返回 None。"""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(path, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    return handler
