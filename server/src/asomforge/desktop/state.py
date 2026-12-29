# 读写数据根目录下的桌面状态文件，读取失败时回退为默认状态。
# @author tianjun
import json
from pathlib import Path

from asomforge.desktop.contracts import STATE_FILE_NAME, DesktopState
from asomforge.infrastructure.files import atomic_json


class StateStore:
    """管理桌面状态文件的本地存取，缺失或损坏时返回默认状态。"""

    def __init__(self, data_root: Path):
        """确定数据根目录下的状态文件路径。"""
        self.path = data_root / STATE_FILE_NAME

    def load(self) -> DesktopState:
        """读取状态文件，缺失、非 JSON 或校验失败时返回默认状态。"""
        try:
            data = json.loads(self.path.read_text("utf-8"))
            return DesktopState.model_validate(data)
        except (OSError, ValueError):
            return DesktopState()

    def save(self, state: DesktopState) -> None:
        """把状态原子写入状态文件，必要时创建所在目录。"""
        atomic_json(self.path, state.model_dump(mode="json"))
