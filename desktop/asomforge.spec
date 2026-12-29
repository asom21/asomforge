# PyInstaller 打包配置：把桌面应用入口、前端产物与图标打成目录式可执行包。
# @author tianjun
import os

# PyInstaller 按 spec 文件所在目录解析相对路径，这里显式回到仓库根目录。
ROOT = os.path.dirname(SPECPATH)

# uvicorn、托盘与窗口平台按配置动态导入，需显式声明才能被打包收集。
HIDDEN_IMPORTS = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "pystray._win32",
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
]

a = Analysis(
    [os.path.join(ROOT, "server", "src", "asomforge", "desktop", "__main__.py")],
    pathex=[os.path.join(ROOT, "server", "src")],
    binaries=[],
    datas=[
        (os.path.join(ROOT, "ui", "dist"), "ui/dist"),
        (os.path.join(ROOT, "desktop", "asomforge.ico"), "desktop"),
    ],
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[os.path.join(ROOT, "desktop", "rthook_stdio.py")],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AsomForge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=os.path.join(ROOT, "desktop", "asomforge.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AsomForge",
)
