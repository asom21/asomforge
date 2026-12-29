# 选择后端监听端口、持久化实际端口并在后台守护线程中运行 uvicorn 服务。
# @author tianjun
import http.client
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

import uvicorn

from asomforge.desktop.contracts import DesktopState
from asomforge.desktop.paths import DEFAULT_PORT
from asomforge.desktop.state import StateStore

LISTEN_BACKLOG = 128
HEALTH_PATH = "/api/health"
READY_POLL_INTERVAL = 0.1
# 绕过系统代理：Windows 注册表代理可能把 127.0.0.1 的探测请求转发给代理而误判未就绪。
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def bind_listening_socket(port: int, host: str = "127.0.0.1") -> socket.socket:
    """创建监听套接字并绑定到指定地址与端口，失败时关闭套接字并抛出异常。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # 不启用 SO_REUSEADDR，避免 Windows 上多个进程抢占同一端口。
        sock.bind((host, port))
        sock.listen(LISTEN_BACKLOG)
        sock.setblocking(False)
    except (OSError, OverflowError):
        sock.close()
        raise
    return sock


def choose_port(preferred: int, host: str = "127.0.0.1") -> tuple[socket.socket, int]:
    """先尝试绑定偏好端口，无法绑定时改由系统分配空闲端口并返回套接字。"""
    try:
        sock = bind_listening_socket(preferred, host)
    except (OSError, OverflowError):
        sock = bind_listening_socket(0, host)
    return sock, sock.getsockname()[1]


def _probe_health(url: str) -> bool:
    """请求健康检查地址并判断响应状态是否为 200。"""
    try:
        with _DIRECT_OPENER.open(url, timeout=1) as response:
            return response.status == 200
    except urllib.error.HTTPError as error:
        error.close()
        return False
    except (OSError, http.client.HTTPException):
        return False


class BackendServer:
    """在后台守护线程中运行 FastAPI 应用的 uvicorn 服务并支持启停与就绪探测。"""

    def __init__(self, app: Any, sock: socket.socket, port: int):
        """保存待运行的应用、已绑定的监听套接字与访问端口。"""
        self._app = app
        self._sock = sock
        self.port = port
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        """返回后台 uvicorn 线程是否仍在运行。"""
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """创建 uvicorn 服务并在后台守护线程中启动，先于线程设置服务对象便于立即停止。"""
        config = uvicorn.Config(
            self._app,
            log_level=os.getenv("ASOMFORGE_LOG_LEVEL", "warning"),
            access_log=False,
            # PyInstaller 窗口模式下 sys.stdout 为 None，禁用颜色可避免格式化器调用 isatty。
            use_colors=False,
        )
        server = uvicorn.Server(config)
        self._server = server
        self._thread = threading.Thread(
            target=self._run,
            args=(server,),
            name="asomforge-backend",
            daemon=True,
        )
        self._thread.start()

    def _run(self, server: uvicorn.Server) -> None:
        """在后台线程中运行 uvicorn 服务直到收到退出请求。"""
        # uvicorn 仅在主线程注册信号处理，后台线程依靠 should_exit 退出。
        server.run(sockets=[self._sock])

    def wait_ready(self, timeout: float = 30.0, probe: Callable[[str], bool] | None = None) -> bool:
        """等待 uvicorn 完成启动并轮询健康检查地址，返回后端是否已就绪。"""
        url = f"http://127.0.0.1:{self.port}{HEALTH_PATH}"
        check = probe or _probe_health
        deadline = time.monotonic() + timeout
        while True:
            # uvicorn 完成启动流程前先等其 started 标志，避免反复发起无效的健康探测。
            if (self._server is None or self._server.started) and check(url):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(READY_POLL_INTERVAL)

    def stop(self, timeout: float = 10.0) -> None:
        """请求 uvicorn 退出并等待后台线程结束，最后关闭监听套接字。"""
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout)
        self._sock.close()


def load_or_save_port(
    state_store: StateStore, preferred: int = DEFAULT_PORT
) -> tuple[socket.socket, int, DesktopState]:
    """按状态中保存的端口绑定监听套接字，端口变化时写回状态文件并返回最新状态。"""
    state = state_store.load()
    sock, port = choose_port(state.port or preferred)
    if port != state.port:
        state.port = port
        state_store.save(state)
    return sock, port, state
