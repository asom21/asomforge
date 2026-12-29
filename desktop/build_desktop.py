# 一条命令构建桌面应用：先构建前端产物，再用 PyInstaller 生成目录式可执行包。
# @author tianjun
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST_PATH = Path("dist") / "desktop"
WORK_PATH = Path("build") / "desktop"
SPEC_FILE = Path("desktop") / "asomforge.spec"
EXECUTABLE = DIST_PATH / "AsomForge" / "AsomForge.exe"


def run(command: list[str], description: str) -> None:
    """在仓库根目录执行子命令，失败时说明原因并以子命令的非零退出码结束脚本。"""
    print(f"==> {description}: {' '.join(command)}", flush=True)
    completed = subprocess.run(command, cwd=ROOT, check=False)
    if completed.returncode != 0:
        print(f"{description}失败，退出码 {completed.returncode}", file=sys.stderr)
        raise SystemExit(completed.returncode)


def build_ui() -> None:
    """定位 pnpm 可执行文件并在仓库根目录构建前端产物到 ui/dist。"""
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        print("未找到 pnpm，请先安装 Node.js 与 pnpm", file=sys.stderr)
        raise SystemExit(1)
    run([pnpm, "--dir", "ui", "build"], "构建前端产物")


def build_executable() -> None:
    """用当前解释器以模块方式运行 PyInstaller，按 spec 生成 dist/desktop 下的产物。"""
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(DIST_PATH),
        "--workpath",
        str(WORK_PATH),
        str(SPEC_FILE),
    ]
    run(command, "打包桌面应用")


def main() -> int:
    """依次构建前端与桌面可执行包，并确认最终可执行文件存在，返回进程退出码。"""
    build_ui()
    build_executable()
    executable = ROOT / EXECUTABLE
    if not executable.is_file():
        print(f"构建完成但未找到可执行文件：{executable}", file=sys.stderr)
        return 1
    print(f"构建完成：{executable}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
