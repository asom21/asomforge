# 验证桌面后端端口选择、状态端口持久化与后台 uvicorn 服务的启停和健康探测。
# @author tianjun
import json
import socket
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from asomforge.desktop.backend import (
    BackendServer,
    bind_listening_socket,
    choose_port,
    load_or_save_port,
)
from asomforge.desktop.contracts import DesktopState, WindowBounds
from asomforge.desktop.state import StateStore
from asomforge.main import create_app


class RecordingStateStore(StateStore):
    """记录每次保存的状态，用于断言端口未变化时不写回状态文件。"""

    def __init__(self, data_root: Path):
        """保存数据根目录并初始化已保存状态记录列表。"""
        super().__init__(data_root)
        self.saved: list[DesktopState] = []

    def save(self, state: DesktopState) -> None:
        self.saved.append(state)
        super().save(state)


def connect_and_accept(sock: socket.socket, port: int) -> None:
    """向端口发起真实连接并在监听套接字上接受，确认其处于监听状态。"""
    with socket.create_connection(("127.0.0.1", port), timeout=2):
        for _ in range(200):
            try:
                connection, _ = sock.accept()
            except BlockingIOError:
                time.sleep(0.01)
                continue
            connection.close()
            return
    raise AssertionError("监听套接字未接受连接")


def acquire_free_port() -> int:
    """绑定系统分配的端口后立即释放，返回一个当前空闲的端口号。"""
    probe = bind_listening_socket(0)
    try:
        return probe.getsockname()[1]
    finally:
        probe.close()


def test_bind_listening_socket_prepares_nonblocking_listener_without_reuseaddr():
    sock = bind_listening_socket(0)
    try:
        host, port = sock.getsockname()
        assert (sock.family, sock.type) == (socket.AF_INET, socket.SOCK_STREAM)
        assert host == "127.0.0.1"
        assert port > 0
        assert sock.gettimeout() == 0.0
        assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) == 0
        connect_and_accept(sock, port)
    finally:
        sock.close()


def test_bind_listening_socket_rejects_port_already_bound():
    first = bind_listening_socket(0)
    try:
        with pytest.raises(OSError):
            bind_listening_socket(first.getsockname()[1])
    finally:
        first.close()


def test_choose_port_falls_back_when_preferred_port_is_occupied():
    occupied = bind_listening_socket(0)
    taken_port = occupied.getsockname()[1]
    try:
        sock, port = choose_port(taken_port)
        try:
            assert port != taken_port
            assert sock.getsockname()[1] == port
            connect_and_accept(sock, port)
        finally:
            sock.close()
    finally:
        occupied.close()


def test_choose_port_keeps_free_preferred_port():
    free_port = acquire_free_port()
    sock, port = choose_port(free_port)
    try:
        assert port == free_port
        assert sock.getsockname()[1] == free_port
    finally:
        sock.close()


def test_choose_port_falls_back_for_out_of_range_port():
    sock, port = choose_port(70000)
    try:
        assert 0 < port <= 65535
        assert sock.getsockname()[1] == port
    finally:
        sock.close()


def test_load_or_save_port_persists_actual_port_when_state_has_none(tmp_path):
    store = StateStore(tmp_path)
    sock, port, state = load_or_save_port(store)
    try:
        assert 0 < port <= 65535
        assert sock.getsockname()[1] == port
        assert state.port == port
        assert store.load().port == port
    finally:
        sock.close()


def test_load_or_save_port_uses_preferred_when_saved_port_is_zero(tmp_path):
    free_port = acquire_free_port()
    store = StateStore(tmp_path)
    sock, port, state = load_or_save_port(store, preferred=free_port)
    try:
        assert port == free_port
        assert state.port == free_port
        assert store.load().port == free_port
    finally:
        sock.close()


def test_load_or_save_port_replaces_occupied_saved_port_and_keeps_fields(tmp_path):
    occupied = bind_listening_socket(0)
    taken_port = occupied.getsockname()[1]
    store = StateStore(tmp_path)
    window = WindowBounds(x=10, y=20, width=1280, height=820)
    store.save(DesktopState(port=taken_port, window=window, last_directory="D:/keep"))
    try:
        sock, port, state = load_or_save_port(store)
        try:
            assert port != taken_port
            assert state.port == port
            assert state.window == window
            assert state.last_directory == "D:/keep"
            assert store.load() == state
        finally:
            sock.close()
    finally:
        occupied.close()


def test_load_or_save_port_reuses_free_saved_port_without_saving(tmp_path):
    free_port = acquire_free_port()
    store = RecordingStateStore(tmp_path)
    store.save(DesktopState(port=free_port, last_directory="D:/keep"))
    store.saved.clear()
    sock, port, state = load_or_save_port(store)
    try:
        assert port == free_port
        assert state.port == free_port
        assert store.saved == []
        assert store.load().port == free_port
    finally:
        sock.close()


def test_load_or_save_port_replaces_out_of_range_saved_port(tmp_path):
    store = StateStore(tmp_path)
    store.save(DesktopState(port=70000))
    sock, port, state = load_or_save_port(store)
    try:
        assert 0 < port <= 65535
        assert state.port == port
        assert store.load().port == port
    finally:
        sock.close()


def test_backend_server_is_not_running_before_start():
    sock = socket.socket()
    try:
        backend = BackendServer(object(), sock, 54320)
        assert backend.running is False
    finally:
        sock.close()


def test_backend_server_stop_before_start_closes_socket_and_is_idempotent():
    sock = socket.socket()
    backend = BackendServer(object(), sock, 54320)
    backend.stop()
    backend.stop()
    assert sock.fileno() == -1
    assert backend.running is False


def test_wait_ready_polls_probe_until_it_reports_ready():
    sock = socket.socket()
    try:
        backend = BackendServer(object(), sock, 54321)
        calls: list[str] = []

        def probe(url: str) -> bool:
            calls.append(url)
            return len(calls) >= 3

        assert backend.wait_ready(timeout=5.0, probe=probe) is True
    finally:
        sock.close()
    assert calls == ["http://127.0.0.1:54321/api/health"] * 3


def test_wait_ready_returns_false_after_timeout():
    sock = socket.socket()
    try:
        backend = BackendServer(object(), sock, 54321)
        calls: list[str] = []

        def probe(url: str) -> bool:
            calls.append(url)
            return False

        started = time.monotonic()
        assert backend.wait_ready(timeout=0.25, probe=probe) is False
        elapsed = time.monotonic() - started
    finally:
        sock.close()
    assert len(calls) >= 2
    assert set(calls) == {"http://127.0.0.1:54321/api/health"}
    assert 0.25 <= elapsed < 2.0


def test_backend_server_serves_app_and_stops(tmp_path):
    ui_dir = tmp_path / "ui"
    ui_dir.mkdir()
    (ui_dir / "index.html").write_text("<!doctype html><title>AsomForge</title>", "utf-8")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    app = create_app(data_dir, tmp_path / "workspace", ui_dir=ui_dir)
    sock, port = choose_port(0)
    backend = BackendServer(app, sock, port)
    backend.start()
    try:
        assert backend.wait_ready(15.0) is True
        assert backend.running is True
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as response:
            assert response.status == 200
            assert json.loads(response.read())["status"] == "ok"
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
            assert response.status == 200
            assert "AsomForge" in response.read().decode("utf-8")
    finally:
        backend.stop()
        backend.stop()
    assert backend.running is False
    assert sock.fileno() == -1


def test_backend_server_start_works_when_stdout_and_stderr_are_none(tmp_path, monkeypatch):
    ui_dir = tmp_path / "ui"
    ui_dir.mkdir()
    (ui_dir / "index.html").write_text("<!doctype html>", "utf-8")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    app = create_app(data_dir, tmp_path / "workspace", ui_dir=ui_dir)
    sock, port = choose_port(0)
    backend = BackendServer(app, sock, port)
    # 模拟 PyInstaller 窗口模式：标准输出与标准错误均不存在。
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    try:
        backend.start()
        assert backend.wait_ready(15.0) is True
    finally:
        backend.stop()
        monkeypatch.undo()
    assert backend.running is False
    assert sock.fileno() == -1
