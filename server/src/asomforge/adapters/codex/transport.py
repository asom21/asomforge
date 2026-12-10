# 维护 codex app-server 的 JSON-RPC 子进程、请求响应与通知分发。
# @author tianjun
import asyncio
import json
import os
from collections.abc import Awaitable, Callable

from asomforge.adapters.processes import launch_arguments, terminate

NotificationHandler = Callable[[str, dict], Awaitable[None]]
RequestHandler = Callable[[str, dict], Awaitable[dict]]


class CodexRpc:
    """以换行分隔的 JSON-RPC 通道访问 Codex App Server。"""

    def __init__(
        self,
        executable: str,
        cwd: str,
        on_notification: NotificationHandler,
        on_request: RequestHandler,
        env: dict[str, str] | None = None,
    ):
        """保存启动参数和事件处理函数。"""
        self.executable = executable
        self.cwd = cwd
        self.on_notification = on_notification
        self.on_request = on_request
        self.env = env or {}
        self.process: asyncio.subprocess.Process | None = None
        self.reader_task: asyncio.Task | None = None
        self.requests: dict[int, asyncio.Future[dict]] = {}
        self.closed: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self.next_id = 0

    async def start(self) -> None:
        """启动 app-server 并开始读取协议消息。"""
        self.process = await asyncio.create_subprocess_exec(
            *launch_arguments([self.executable, "app-server"], self.cwd, self.env),
            cwd=self.cwd,
            env={**os.environ, **self.env},
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=os.name != "nt",
            limit=4 * 1024 * 1024,
        )
        self.reader_task = asyncio.create_task(self._read())

    async def request(self, method: str, params: dict) -> dict:
        """发送请求并等待对应响应。"""
        self.next_id += 1
        request_id = self.next_id
        future: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
        self.requests[request_id] = future
        await self._write({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        try:
            return await future
        finally:
            self.requests.pop(request_id, None)

    async def notify(self, method: str, params: dict) -> None:
        """发送无需响应的通知。"""
        await self._write({"jsonrpc": "2.0", "method": method, "params": params})

    async def respond(self, request_id: int | str, result: dict) -> None:
        """回应服务器发起的请求。"""
        await self._write({"jsonrpc": "2.0", "id": request_id, "result": result})

    async def _write(self, message: dict) -> None:
        """把一条协议消息写入子进程标准输入。"""
        if self.process is None or self.process.stdin is None:
            raise RuntimeError("Codex App Server 尚未启动")
        self.process.stdin.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
        await self.process.stdin.drain()

    async def _read(self) -> None:
        """持续读取消息并分发响应、通知和服务器请求。"""
        assert self.process is not None and self.process.stdout is not None
        try:
            while line := await self.process.stdout.readline():
                if not line.strip():
                    continue
                message = json.loads(line)
                if "method" in message and "id" in message:
                    asyncio.create_task(self._handle_request(message))
                elif "id" in message:
                    future = self.requests.get(int(message["id"]))
                    if future is not None and not future.done():
                        if "error" in message:
                            future.set_exception(
                                RuntimeError(message["error"].get("message") or "Codex 请求失败")
                            )
                        else:
                            future.set_result(message.get("result") or {})
                elif "method" in message:
                    await self.on_notification(str(message["method"]), message.get("params") or {})
        except asyncio.CancelledError:
            raise
        except Exception as error:
            for future in self.requests.values():
                if not future.done():
                    future.set_exception(error)
        finally:
            if not self.closed.done():
                self.closed.set_result(None)
            for future in self.requests.values():
                if not future.done():
                    future.set_exception(RuntimeError("Codex App Server 已关闭"))

    async def _handle_request(self, message: dict) -> None:
        """处理服务器发起的权限或提问请求。"""
        try:
            result = await self.on_request(str(message["method"]), message.get("params") or {})
            await self.respond(message["id"], result)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            await self.respond(
                message["id"], {"decision": "decline", "error": str(error) or "请求处理失败"}
            )

    async def close(self) -> None:
        """关闭读取任务并终止子进程。"""
        if not self.closed.done():
            self.closed.set_result(None)
        if self.reader_task is not None:
            self.reader_task.cancel()
            try:
                await self.reader_task
            except asyncio.CancelledError:
                pass
        if self.process is not None:
            await terminate(self.process)
