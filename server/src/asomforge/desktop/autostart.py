# 读写当前用户注册表 Run 项以查询和开关桌面应用开机自启。
# @author tianjun
import sys
from typing import Protocol

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "AsomForge"
IS_WINDOWS = sys.platform == "win32"


class RegistryBackend(Protocol):
    """声明开机自启注册表值的读取、写入与删除接口。"""

    def read(self, name: str) -> str | None: ...
    def write(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class WinRegistry:
    """通过 winreg 读写 HKCU Run 项中的开机自启值。"""

    def read(self, name: str) -> str | None:
        """读取指定值名的字符串，值不存在或非 Windows 时返回 None。"""
        if not IS_WINDOWS:
            return None
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, name)
        except OSError:
            return None
        return value if isinstance(value, str) else None

    def write(self, name: str, value: str) -> None:
        """在 HKCU Run 项下写入或覆盖字符串值，非 Windows 时为空操作。"""
        if not IS_WINDOWS:
            return
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    def delete(self, name: str) -> None:
        """删除 HKCU Run 项下的指定值，值不存在或非 Windows 时为空操作。"""
        if not IS_WINDOWS:
            return
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except OSError:
            return


def autostart_command(executable: str | None = None, frozen: bool | None = None) -> str:
    """生成写入 Run 项的自启命令，区分冻结程序与开发态模块启动。"""
    if executable is None:
        executable = sys.executable
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        return f'"{executable}" --autostart'
    return f'"{executable}" -m asomforge.desktop --autostart'


def get_autostart(registry: RegistryBackend | None = None) -> bool:
    """查询开机自启是否启用，注册表读取失败时视为未启用。"""
    backend = registry if registry is not None else WinRegistry()
    try:
        value = backend.read(VALUE_NAME)
    except OSError:
        return False
    return bool(value)


def set_autostart(
    enabled: bool,
    command: str | None = None,
    registry: RegistryBackend | None = None,
) -> bool:
    """写入或删除自启注册表值，并返回操作后的实际启用状态。"""
    backend = registry if registry is not None else WinRegistry()
    if enabled:
        backend.write(VALUE_NAME, command or autostart_command())
    else:
        backend.delete(VALUE_NAME)
    return get_autostart(backend)
