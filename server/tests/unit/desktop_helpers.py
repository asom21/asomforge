# 提供桌面相关单元测试共用的状态存储记录器与用户主目录替身。
# @author tianjun
from pathlib import Path

from asomforge.desktop.contracts import DesktopState
from asomforge.desktop.state import StateStore


class RecordingStateStore(StateStore):
    """记录每次保存的状态，用于断言端口未变化时不写回状态文件。"""

    def __init__(self, data_root: Path):
        """保存数据根目录并初始化已保存状态记录列表。"""
        super().__init__(data_root)
        self.saved: list[DesktopState] = []

    def save(self, state: DesktopState) -> None:
        """记录状态快照后写回状态文件。"""
        self.saved.append(state)
        super().save(state)


def set_home(monkeypatch, home: Path) -> None:
    """把用户主目录环境变量指向指定目录，供 expanduser 展开波浪号。"""
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
