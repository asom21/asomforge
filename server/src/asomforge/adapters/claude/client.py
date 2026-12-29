# 驱动本机 Claude Code CLI 子进程，完成握手、消息分发与会话清理。
# @author tianjun
from __future__ import annotations

import asyncio
import json
import os
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from uuid import uuid4

from asomforge.adapters.claude.protocol import (
    CliOptions,
    HandoffCall,
    build_command,
    control_error,
    control_success,
    handle_mcp_message,
    initialize_request,
    user_message,
)
from asomforge.adapters.processes import terminate

PermissionHandler = Callable[[str, dict, list], Awaitable[dict]]

STDERR_MAX_LINES = 40
STREAM_LIMIT = 8 * 1024 * 1024
PROCESS_EXIT_TIMEOUT = 3.0
STDERR_DRAIN_TIMEOUT = 1.0
RAW_SNIPPET_LIMIT = 200


def _environment(overrides: dict[str, str] | None) -> dict[str, str]:
    """构造子进程环境：去掉 CLAUDECODE，写入 SDK 入口标记并叠加覆盖项。"""
    env = {key: value for key, value in os.environ.items() if key.upper() != "CLAUDECODE"}
    env["CLAUDE_CODE_ENTRYPOINT"] = "sdk-py"
    if overrides:
        env.update(overrides)
    return env


def _consume_exception(future: asyncio.Future[dict]) -> None:
    """读取已完成 future 的异常，避免无人等待的异常触发未检索告警。"""
    if not future.cancelled():
        future.exception()


class ClaudeCliSession:
    """驱动单个 Claude Code CLI 子进程完成握手、读写与清理。"""

    def __init__(
        self,
        cli_path: str,
        cwd: str,
        options: CliOptions,
        permission_handler: PermissionHandler | None = None,
        handoff: HandoffCall | None = None,
        env: dict[str, str] | None = None,
        initialize_timeout: float = 60.0,
    ) -> None:
        """保存启动参数并初始化待应答请求、帧队列与清理状态。"""
        self.cli_path = cli_path
        self.cwd = cwd
        self.options = options
        self.permission_handler = permission_handler
        self.handoff = handoff
        self.env = env
        self.initialize_timeout = initialize_timeout
        self.process: asyncio.subprocess.Process | None = None
        self._write_lock = asyncio.Lock()
        self._frames: asyncio.Queue[dict | None] = asyncio.Queue()
        self._pending: dict[str, asyncio.Future[dict]] = {}
        self._inflight: dict[str, asyncio.Task[None]] = {}
        self._stderr_lines: deque[str] = deque(maxlen=STDERR_MAX_LINES)
        self._read_error: RuntimeError | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._closing: asyncio.Task[None] | None = None
        self._closed = False
        self._kill_requested = False
        self._counter = 0

    async def start(self) -> None:
        """启动 CLI 子进程并开始后台读取标准输出与标准错误。"""
        command = build_command(self.cli_path, self.options)
        self.process = await asyncio.create_subprocess_exec(
            *command,
            cwd=self.cwd,
            env=_environment(self.env),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=os.name != "nt",
            limit=STREAM_LIMIT,
        )
        self._reader_task = asyncio.create_task(self._reader_stdout())
        self._stderr_task = asyncio.create_task(self._reader_stderr())

    async def initialize(self) -> dict:
        """发送 initialize 控制请求并等待 CLI 返回初始化结果。"""
        request_id = self._next_request_id()
        future: asyncio.Future[dict] = asyncio.get_running_loop().create_future()
        future.add_done_callback(_consume_exception)
        self._pending[request_id] = future
        try:
            await self._write(initialize_request(request_id, self.options.skills))
            try:
                async with asyncio.timeout(self.initialize_timeout):
                    response = await future
            except TimeoutError as error:
                raise RuntimeError("Claude Code 初始化超时") from error
            return response.get("response") or {}
        finally:
            self._pending.pop(request_id, None)
            if future.done() and not future.cancelled():
                future.exception()

    async def send_user_message(self, text: str) -> None:
        """向 CLI 标准输入写入一帧用户消息。"""
        await self._write(user_message(text))

    async def read(self) -> AsyncIterator[dict]:
        """逐帧产出 CLI 输出消息，队列结束且存在读取错误时抛出异常。"""
        while True:
            frame = await self._frames.get()
            if frame is None:
                break
            yield frame
        if self._read_error is not None:
            raise self._read_error

    def stderr_tail(self) -> str:
        """返回捕获到的 CLI 标准错误尾部，按行连接。"""
        return "\n".join(self._stderr_lines)

    async def close(self) -> None:
        """幂等关闭会话，外层被取消时直接终止进程树并在清理完成后抛出取消。"""
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            self._kill_requested = True
        if self._closing is None:
            self._closed = True
            self._closing = asyncio.create_task(self._shutdown())
        cancelled: asyncio.CancelledError | None = None
        while not self._closing.done():
            try:
                await asyncio.shield(self._closing)
            except asyncio.CancelledError as error:
                cancelled = error
                self._kill_requested = True
        if cancelled is not None:
            raise cancelled
        await self._closing

    def _next_request_id(self) -> str:
        """生成带自增计数与随机后缀的请求标识。"""
        self._counter += 1
        return f"req_{self._counter}_{uuid4().hex[:8]}"

    async def _write(self, message: dict) -> None:
        """加锁写入一行 JSON 消息并刷新管道，会话不可写时抛错。"""
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        async with self._write_lock:
            process = self.process
            stdin = process.stdin if process is not None else None
            if self._closed or process is None or process.returncode is not None or stdin is None:
                raise RuntimeError("Claude Code 会话已关闭")
            try:
                stdin.write(data)
                await stdin.drain()
            except (OSError, RuntimeError) as error:
                raise RuntimeError("Claude Code 会话已关闭") from error

    async def _shutdown(self) -> None:
        """关闭输入管道、取消后台任务与进行中的控制请求并终止子进程树。"""
        process = self.process
        stdin = process.stdin if process is not None else None
        if stdin is not None:
            try:
                stdin.close()
            except Exception:
                pass
        tasks = [task for task in (self._reader_task, self._stderr_task) if task is not None]
        tasks.extend(self._inflight.values())
        self._inflight.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if process is not None:
            await self._stop_process(process)

    async def _stop_process(self, process: asyncio.subprocess.Process) -> None:
        """等待子进程自行退出，超时、出错或取消时终止整个进程树。"""
        if not self._kill_requested:
            try:
                await asyncio.wait_for(process.wait(), timeout=PROCESS_EXIT_TIMEOUT)
                return
            except Exception:
                pass
        await asyncio.shield(terminate(process))

    async def _reader_stderr(self) -> None:
        """持续读取 CLI 标准错误并保留末尾若干行。"""
        process = self.process
        if process is None or process.stderr is None:
            return
        try:
            async for raw in process.stderr:
                line = raw.decode("utf-8", errors="replace").strip()
                if line:
                    self._stderr_lines.append(line)
        except (OSError, ValueError):
            pass

    async def _reader_stdout(self) -> None:
        """后台逐行读取 CLI 输出，分发控制请求与应答，其余消息入队并在结束时投递哨兵。"""
        try:
            process = self.process
            if process is None or process.stdout is None:
                return
            async for raw in process.stdout:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    message = None
                if not isinstance(message, dict):
                    self._read_error = RuntimeError(
                        f"Claude Code 输出无法解析：{line[:RAW_SNIPPET_LIMIT]}"
                    )
                    break
                message_type = message.get("type")
                if message_type == "control_response":
                    self._resolve_control_response(message)
                    continue
                if message_type == "control_request":
                    request_id = message.get("request_id")
                    task = asyncio.create_task(self._handle_control_request(message))
                    self._inflight[request_id] = task
                    task.add_done_callback(lambda _, key=request_id: self._inflight.pop(key, None))
                    continue
                if message_type == "control_cancel_request":
                    task = self._inflight.pop(message.get("request_id"), None)
                    if task is not None:
                        task.cancel()
                    continue
                await self._frames.put(message)
        except (OSError, ValueError) as error:
            self._read_error = RuntimeError(f"Claude Code 输出读取失败：{error}")
        finally:
            await self._wait_stderr_drained()
            error = self._read_error or RuntimeError("Claude Code 已退出")
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(error)
            self._frames.put_nowait(None)

    async def _wait_stderr_drained(self) -> None:
        """输出结束后有限等待标准错误读完，确保失败信息包含已输出的错误尾行。"""
        task = self._stderr_task
        if task is None or task.done():
            return
        try:
            await asyncio.wait_for(asyncio.shield(task), STDERR_DRAIN_TIMEOUT)
        except asyncio.CancelledError:
            pass
        except Exception:
            pass

    def _resolve_control_response(self, message: dict) -> None:
        """把控制应答交给等待中的请求，失败应答转为异常。"""
        response = message.get("response")
        if not isinstance(response, dict):
            return
        request_id = response.get("request_id")
        future = self._pending.pop(request_id, None) if isinstance(request_id, str) else None
        if future is None or future.done():
            return
        if response.get("subtype") == "error":
            future.set_exception(RuntimeError(response.get("error") or "控制请求失败"))
        else:
            future.set_result(response)

    async def _handle_control_request(self, message: dict) -> None:
        """分发 CLI 发出的控制请求并写回成功或错误应答，取消时不响应。"""
        request_id = message.get("request_id")
        request = message.get("request") or {}
        subtype = request.get("subtype")
        try:
            if subtype == "can_use_tool":
                if self.permission_handler is None:
                    raise RuntimeError("canUseTool callback is not provided")
                response_data = await self.permission_handler(
                    str(request.get("tool_name") or ""),
                    dict(request.get("input") or {}),
                    list(request.get("permission_suggestions") or []),
                )
            elif subtype == "mcp_message":
                server_name = request.get("server_name")
                mcp_message = request.get("message")
                if not server_name or not isinstance(mcp_message, dict):
                    raise RuntimeError("Missing server_name or message for MCP request")
                response = await handle_mcp_message(str(server_name), mcp_message, self.handoff)
                fallback = {"jsonrpc": "2.0", "result": {}}
                response_data = {"mcp_response": response if response is not None else fallback}
            else:
                raise RuntimeError(f"Unsupported control request subtype: {subtype}")
            await self._write(control_success(request_id, response_data))
        except asyncio.CancelledError:
            raise
        except Exception as error:
            try:
                await self._write(control_error(request_id, str(error) or "控制请求处理失败"))
            except Exception:
                pass
