# 桌面应用入口：解析参数并启动窗口、托盘与同进程后端。
# @author tianjun
import sys

from asomforge.desktop.runtime import parse_args, run_desktop


def main() -> int:
    """解析进程命令行参数并运行桌面应用，返回进程退出码。"""
    return run_desktop(parse_args(sys.argv[1:]))


if __name__ == "__main__":
    sys.exit(main())
