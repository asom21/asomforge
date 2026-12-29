# PyInstaller 运行时钩子：为无控制台窗口模式补齐标准流，避免依赖终端的库在打包后报错。
# @author tianjun
import os
import sys
from typing import TextIO


def _devnull_stream() -> TextIO:
    """打开空设备作为替代输出流，进程期间保持可写且写入内容直接丢弃。"""
    return open(os.devnull, "w", encoding="utf-8")


# 无控制台窗口启动时 PyInstaller 把 sys.stdout/sys.stderr 置为 None，
# uvicorn 等库会调用 isatty 或写入流而失败；缺失时改接空设备。
if sys.stdout is None:
    sys.stdout = _devnull_stream()
if sys.stderr is None:
    sys.stderr = _devnull_stream()
