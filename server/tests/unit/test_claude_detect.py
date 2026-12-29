# 验证本机 Claude Code 可执行文件在 Windows 与 POSIX 下的定位规则。
# @author tianjun
import os
from pathlib import Path

from asomforge.adapters.claude.detect import _locate_posix, _locate_windows


def touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    return path


def test_windows_prefers_explicit_native_path(tmp_path):
    exe = touch(tmp_path / "claude.exe")
    found = _locate_windows(str(exe), "", tmp_path / "home")
    assert Path(found) == exe.resolve()


def test_windows_rejects_batch_shim_as_explicit(tmp_path):
    shim = touch(tmp_path / "bin" / "claude.cmd")
    native = touch(tmp_path / "native" / "claude.exe")
    found = _locate_windows(str(shim), str(tmp_path / "native"), tmp_path / "home")
    assert Path(found) == native.resolve()
    assert _locate_windows(str(shim), "", tmp_path / "home") == ""


def test_windows_resolves_npm_shim_to_real_exe(tmp_path):
    npm = tmp_path / "npm"
    touch(npm / "claude.cmd")
    real = touch(npm / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe")
    found = _locate_windows("", str(npm), tmp_path / "home")
    assert Path(found) == real.resolve()


def test_windows_prefers_path_native_over_npm(tmp_path):
    npm = tmp_path / "npm"
    touch(npm / "claude.cmd")
    touch(npm / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe")
    native_dir = tmp_path / "native"
    native = touch(native_dir / "claude.exe")
    path_env = os.pathsep.join([str(npm), str(native_dir)])
    assert Path(_locate_windows("", path_env, tmp_path / "home")) == native.resolve()


def test_windows_strips_quotes_from_path_entries(tmp_path):
    native_dir = tmp_path / "native"
    native = touch(native_dir / "claude.exe")
    path_env = os.pathsep.join([f'"{native_dir}"'])
    assert Path(_locate_windows("", path_env, tmp_path / "home")) == native.resolve()


def test_windows_falls_back_to_official_install_location(tmp_path):
    official = touch(tmp_path / "home" / ".local" / "bin" / "claude.exe")
    assert Path(_locate_windows("", "", tmp_path / "home")) == official.resolve()
    assert _locate_windows("", "", tmp_path / "empty-home") == ""


def test_posix_accepts_explicit_script_and_path(tmp_path):
    script = touch(tmp_path / "claude")
    assert Path(_locate_posix(str(script), "", tmp_path / "home")) == script.resolve()
    bin_dir = tmp_path / "bin"
    on_path = touch(bin_dir / "claude")
    assert Path(_locate_posix("", str(bin_dir), tmp_path / "home")) == on_path.resolve()


def test_posix_falls_back_to_known_locations(tmp_path):
    home = tmp_path / "home"
    expected = touch(home / ".local" / "bin" / "claude")
    assert Path(_locate_posix("", "", home)) == expected.resolve()
    npm_global = touch(home / ".npm-global" / "bin" / "claude")
    (home / ".local" / "bin" / "claude").unlink()
    assert Path(_locate_posix("", "", home)) == npm_global.resolve()
    assert _locate_posix("", "", tmp_path / "empty-home") == ""
