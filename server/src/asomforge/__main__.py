# 解析启动参数并运行本机 FastAPI 服务。
# @author tianjun
import argparse
import os
from pathlib import Path

import uvicorn

from asomforge.main import create_app


def main():
    """解析启动参数，抑制传输库日志并运行本机服务。"""
    parser = argparse.ArgumentParser(description="AsomForge 本地配置中心")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--data-dir", type=Path, help="本地数据根目录，默认项目 doc/")
    parser.add_argument(
        "--workspace-dir",
        type=Path,
        help="默认工作区目录，默认用户文档目录下 AsomForge/default-workspace",
    )
    args = parser.parse_args()
    uvicorn.run(
        create_app(args.data_dir, args.workspace_dir),
        host="127.0.0.1",
        port=args.port,
        log_level=os.getenv("ASOMFORGE_LOG_LEVEL", "info"),
        access_log=False,
    )


if __name__ == "__main__":
    main()
