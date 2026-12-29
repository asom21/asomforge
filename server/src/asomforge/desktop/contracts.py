# 定义桌面应用窗口尺寸常量、窗口位置与桌面状态文件契约。
# @author tianjun
from pydantic import BaseModel, ConfigDict

DEFAULT_WINDOW_WIDTH = 1280
DEFAULT_WINDOW_HEIGHT = 820
MIN_WINDOW_WIDTH = 1024
MIN_WINDOW_HEIGHT = 680
STATE_FILE_NAME = "desktop-state.json"


class WindowBounds(BaseModel):
    """记录桌面主窗口在屏幕上的位置与尺寸。"""

    model_config = ConfigDict(extra="forbid")

    x: int
    y: int
    width: int
    height: int


class DesktopState(BaseModel):
    """保存桌面应用重启后复用的后端端口、窗口位置与上次目录。"""

    model_config = ConfigDict(extra="forbid")

    port: int = 0
    window: WindowBounds | None = None
    last_directory: str = ""
