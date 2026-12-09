# 以 SQLite 保存运行、节点尝试、消息、运行时请求、产物索引和事件。
# @author tianjun
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite

from asomforge.configuration.errors import ConfigurationError
from asomforge.runner.contracts import (
    Artifact,
    Attempt,
    Message,
    NodeRun,
    Run,
    RunEvent,
    RunSummary,
    RuntimeOption,
    RuntimeRequest,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    workflow_revision INTEGER NOT NULL,
    title TEXT NOT NULL,
    input TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    error TEXT,
    workflow_snapshot TEXT,
    workspace_path TEXT NOT NULL DEFAULT '',
    workspace_mode TEXT NOT NULL DEFAULT 'worktree',
    workspace_branch TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS node_runs (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    node_id TEXT NOT NULL,
    name TEXT NOT NULL,
    order_index INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    current_attempt_id TEXT REFERENCES attempts(id),
    input_artifact_id TEXT,
    output_artifact_id TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS attempts (
    id TEXT PRIMARY KEY,
    node_run_id TEXT NOT NULL REFERENCES node_runs(id),
    attempt_no INTEGER NOT NULL,
    platform TEXT NOT NULL DEFAULT '',
    session_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    config_refs TEXT NOT NULL DEFAULT '{}',
    message_count INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    node_run_id TEXT NOT NULL REFERENCES node_runs(id),
    attempt_id TEXT NOT NULL REFERENCES attempts(id),
    seq INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    tool_name TEXT,
    tool_call_id TEXT,
    tool_calls TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runtime_requests (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    node_run_id TEXT NOT NULL REFERENCES node_runs(id),
    attempt_id TEXT NOT NULL REFERENCES attempts(id),
    request_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    prompt TEXT NOT NULL,
    options TEXT NOT NULL DEFAULT '[]',
    multiple INTEGER NOT NULL DEFAULT 0,
    allow_custom INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL,
    answer TEXT,
    created_at TEXT NOT NULL,
    answered_at TEXT
);
CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    node_run_id TEXT NOT NULL REFERENCES node_runs(id),
    attempt_id TEXT NOT NULL REFERENCES attempts(id),
    format TEXT NOT NULL,
    path TEXT NOT NULL,
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    contract TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS run_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id),
    node_run_id TEXT REFERENCES node_runs(id),
    type TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_workflow ON runs(workflow_id);
CREATE INDEX IF NOT EXISTS idx_node_runs_run ON node_runs(run_id);
CREATE INDEX IF NOT EXISTS idx_attempts_node_run ON attempts(node_run_id);
CREATE INDEX IF NOT EXISTS idx_messages_run ON messages(run_id, seq);
CREATE INDEX IF NOT EXISTS idx_events_run ON run_events(run_id, seq);
CREATE INDEX IF NOT EXISTS idx_requests_node_run ON runtime_requests(node_run_id, status);
"""

ATTEMPT_FIELDS = (
    "id, node_run_id, attempt_no, platform, session_id, status, config_refs, "
    "message_count, started_at, finished_at, error"
)
ATTEMPT_COLUMNS = ", ".join(f"attempts.{name.strip()}" for name in ATTEMPT_FIELDS.split(","))


def iso(value: datetime | None) -> str | None:
    """把时间转换为 SQLite 文本。"""
    return value.astimezone(UTC).isoformat() if value is not None else None


class RunStore:
    """实现运行记录的 SQLite 仓储。"""

    def __init__(self, path: Path):
        """保存数据库路径并准备初始化锁。"""
        self.path = path.resolve()
        self._lock = asyncio.Lock()
        self._initialized = False
        self._legacy_thread = False

    async def _ensure(self) -> None:
        """按需创建表结构并补齐旧数据库缺少的列。"""
        async with self._lock:
            if self._initialized:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            async with aiosqlite.connect(self.path) as db:
                await db.execute("PRAGMA journal_mode=WAL")
                await db.execute("PRAGMA busy_timeout=5000")
                await db.executescript(SCHEMA)
                await self._add_columns(
                    db,
                    "runs",
                    {
                        "workflow_snapshot": "TEXT",
                        "workspace_path": "TEXT NOT NULL DEFAULT ''",
                        "workspace_mode": "TEXT NOT NULL DEFAULT 'worktree'",
                        "workspace_branch": "TEXT NOT NULL DEFAULT ''",
                    },
                )
                await self._add_columns(
                    db,
                    "attempts",
                    {
                        "platform": "TEXT NOT NULL DEFAULT ''",
                        "session_id": "TEXT NOT NULL DEFAULT ''",
                    },
                )
                columns = await self._columns(db, "attempts")
                self._legacy_thread = "thread_id" in columns
                if "thread_id" in columns:
                    await db.execute(
                        "UPDATE attempts SET session_id = thread_id "
                        "WHERE session_id = '' AND thread_id IS NOT NULL"
                    )
                await db.commit()
            self._initialized = True

    @staticmethod
    async def _columns(db: aiosqlite.Connection, table: str) -> set[str]:
        """读取表的列名。"""
        cursor = await db.execute(f"PRAGMA table_info({table})")
        return {row[1] for row in await cursor.fetchall()}

    async def _add_columns(
        self, db: aiosqlite.Connection, table: str, columns: dict[str, str]
    ) -> None:
        """为旧数据库补齐缺失的列。"""
        existing = await self._columns(db, table)
        for name, definition in columns.items():
            if name not in existing:
                await db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    async def _connect(self) -> aiosqlite.Connection:
        """打开连接并启用行字典。"""
        await self._ensure()
        db = await aiosqlite.connect(self.path)
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA foreign_keys=ON")
        return db

    async def create_run(self, run: Run, nodes: list[NodeRun], workflow_snapshot: str) -> None:
        """在事务中创建 Run、节点记录和流程定义快照。"""
        db = await self._connect()
        try:
            await db.execute(
                "INSERT INTO runs (id, workflow_id, workflow_revision, title, input, status, "
                "created_at, started_at, finished_at, error, workflow_snapshot, workspace_path, "
                "workspace_mode, workspace_branch) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run.id,
                    run.workflow_id,
                    run.workflow_revision,
                    run.title,
                    run.input,
                    run.status,
                    iso(run.created_at),
                    iso(run.started_at),
                    iso(run.finished_at),
                    run.error,
                    workflow_snapshot,
                    run.workspace_path,
                    run.workspace_mode,
                    run.workspace_branch,
                ),
            )
            for node in nodes:
                await db.execute(
                    "INSERT INTO node_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        node.id,
                        node.run_id,
                        node.node_id,
                        node.name,
                        node.order_index,
                        node.status,
                        node.attempt_count,
                        node.current_attempt_id,
                        node.input_artifact_id,
                        node.output_artifact_id,
                        node.error,
                        iso(node.created_at),
                        iso(node.started_at),
                        iso(node.finished_at),
                    ),
                )
            await db.commit()
        finally:
            await db.close()

    async def get_run(self, run_id: str) -> Run:
        """读取 Run。"""
        db = await self._connect()
        try:
            row = await (await db.execute("SELECT * FROM runs WHERE id = ?", (run_id,))).fetchone()
        finally:
            await db.close()
        if row is None:
            raise ConfigurationError("运行不存在", 404)
        data = dict(row)
        data.pop("workflow_snapshot", None)
        return Run.model_validate(data)

    async def get_run_snapshot(self, run_id: str) -> dict | None:
        """读取 Run 启动时固定的 Workflow 定义。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute("SELECT workflow_snapshot FROM runs WHERE id = ?", (run_id,))
            ).fetchone()
        finally:
            await db.close()
        if row is None:
            raise ConfigurationError("运行不存在", 404)
        return json.loads(row[0]) if row[0] else None

    async def list_attempts(self, run_id: str) -> list[Attempt]:
        """按节点顺序读取 Run 的全部执行尝试。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                f"SELECT {ATTEMPT_COLUMNS} FROM attempts "
                "JOIN node_runs ON node_runs.id = attempts.node_run_id "
                "WHERE node_runs.run_id = ? ORDER BY node_runs.order_index, attempts.attempt_no",
                (run_id,),
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        attempts = []
        for row in rows:
            data = dict(row)
            data["config_refs"] = json.loads(data["config_refs"] or "{}")
            attempts.append(Attempt.model_validate(data))
        return attempts

    async def list_runs(self, workflow_id: str | None = None) -> list[RunSummary]:
        """列出运行摘要。"""
        db = await self._connect()
        try:
            query = "SELECT id, workflow_id, title, status, created_at, finished_at FROM runs"
            parameters: tuple[str, ...] = ()
            if workflow_id:
                query += " WHERE workflow_id = ?"
                parameters = (workflow_id,)
            cursor = await db.execute(query + " ORDER BY created_at DESC", parameters)
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [RunSummary.model_validate(dict(row)) for row in rows]

    async def update_run(self, run_id: str, **fields: Any) -> None:
        """更新 Run 的允许字段。"""
        await self._update(
            "runs",
            "id",
            run_id,
            fields,
            {
                "status",
                "error",
                "started_at",
                "finished_at",
                "workspace_path",
                "workspace_mode",
                "workspace_branch",
            },
        )

    async def get_node_runs(self, run_id: str) -> list[NodeRun]:
        """读取 Run 的全部节点运行。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM node_runs WHERE run_id = ? ORDER BY order_index, id", (run_id,)
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [NodeRun.model_validate(dict(row)) for row in rows]

    async def get_node_run(self, node_run_id: str) -> NodeRun:
        """读取单个节点运行。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute("SELECT * FROM node_runs WHERE id = ?", (node_run_id,))
            ).fetchone()
        finally:
            await db.close()
        if row is None:
            raise ConfigurationError("节点运行不存在", 404)
        return NodeRun.model_validate(dict(row))

    async def update_node_run(self, node_run_id: str, **fields: Any) -> None:
        """更新节点运行的允许字段。"""
        await self._update(
            "node_runs",
            "id",
            node_run_id,
            fields,
            {
                "status",
                "attempt_count",
                "current_attempt_id",
                "input_artifact_id",
                "output_artifact_id",
                "error",
                "started_at",
                "finished_at",
            },
        )

    async def create_attempt(self, attempt: Attempt) -> None:
        """创建一次执行尝试。"""
        db = await self._connect()
        try:
            fields = ATTEMPT_FIELDS
            values: tuple = (
                attempt.id,
                attempt.node_run_id,
                attempt.attempt_no,
                attempt.platform,
                attempt.session_id,
                attempt.status,
                json.dumps(attempt.config_refs, ensure_ascii=False),
                attempt.message_count,
                iso(attempt.started_at),
                iso(attempt.finished_at),
                attempt.error,
            )
            if self._legacy_thread:
                # 旧库的 thread_id 列仍然非空，用原生会话 ID 同步填充。
                fields += ", thread_id"
                values += (attempt.session_id,)
            placeholders = ", ".join("?" for _ in values)
            await db.execute(f"INSERT INTO attempts ({fields}) VALUES ({placeholders})", values)
            await db.commit()
        finally:
            await db.close()

    async def get_attempt(self, attempt_id: str) -> Attempt:
        """读取执行尝试。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    f"SELECT {ATTEMPT_COLUMNS} FROM attempts WHERE id = ?", (attempt_id,)
                )
            ).fetchone()
        finally:
            await db.close()
        if row is None:
            raise ConfigurationError("执行尝试不存在", 404)
        data = dict(row)
        data["config_refs"] = json.loads(data["config_refs"] or "{}")
        return Attempt.model_validate(data)

    async def update_attempt(self, attempt_id: str, **fields: Any) -> None:
        """更新执行尝试的允许字段。"""
        await self._update(
            "attempts",
            "id",
            attempt_id,
            fields,
            {"status", "message_count", "finished_at", "error", "session_id"},
        )

    async def add_message(self, message: Message) -> Message:
        """分配序号并保存一条消息。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM messages WHERE run_id = ?", (message.run_id,)
            )
            seq = int((await cursor.fetchone())[0])
            stored = message.model_copy(update={"seq": seq})
            await db.execute(
                "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    stored.id,
                    stored.run_id,
                    stored.node_run_id,
                    stored.attempt_id,
                    stored.seq,
                    stored.role,
                    stored.content,
                    stored.tool_name,
                    stored.tool_call_id,
                    json.dumps(stored.tool_calls, ensure_ascii=False)
                    if stored.tool_calls
                    else None,
                    iso(stored.created_at),
                ),
            )
            await db.commit()
        finally:
            await db.close()
        return stored

    async def list_messages(self, run_id: str) -> list[Message]:
        """按序号读取 Run 的全部消息。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM messages WHERE run_id = ? ORDER BY seq", (run_id,)
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        messages = []
        for row in rows:
            data = dict(row)
            data["tool_calls"] = json.loads(data["tool_calls"]) if data["tool_calls"] else None
            messages.append(Message.model_validate(data))
        return messages

    async def add_request(self, request: RuntimeRequest) -> None:
        """保存一条待处理的运行时请求。"""
        db = await self._connect()
        try:
            await db.execute(
                "INSERT INTO runtime_requests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    request.id,
                    request.run_id,
                    request.node_run_id,
                    request.attempt_id,
                    request.request_id,
                    request.kind,
                    request.prompt,
                    json.dumps(
                        [option.model_dump() for option in request.options], ensure_ascii=False
                    ),
                    int(request.multiple),
                    int(request.allow_custom),
                    request.status,
                    json.dumps(request.answer, ensure_ascii=False) if request.answer else None,
                    iso(request.created_at),
                    iso(request.answered_at),
                ),
            )
            await db.commit()
        finally:
            await db.close()

    @staticmethod
    def _request_row(row: aiosqlite.Row) -> RuntimeRequest:
        """把数据库行转换为运行时请求。"""
        data = dict(row)
        data["options"] = [
            RuntimeOption.model_validate(item) for item in json.loads(data["options"])
        ]
        data["multiple"] = bool(data["multiple"])
        data["allow_custom"] = bool(data["allow_custom"])
        data["answer"] = json.loads(data["answer"]) if data["answer"] else None
        return RuntimeRequest.model_validate(data)

    async def list_requests(self, run_id: str) -> list[RuntimeRequest]:
        """读取 Run 的全部运行时请求。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM runtime_requests WHERE run_id = ? ORDER BY created_at",
                (run_id,),
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [self._request_row(row) for row in rows]

    async def get_request(self, run_id: str, request_id: str) -> RuntimeRequest:
        """按运行时请求 ID 读取记录。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT * FROM runtime_requests WHERE run_id = ? AND request_id = ?",
                    (run_id, request_id),
                )
            ).fetchone()
        finally:
            await db.close()
        if row is None:
            raise ConfigurationError("请求不存在", 404)
        return self._request_row(row)

    async def count_messages(self, attempt_id: str) -> int:
        """统计一次尝试已保存的消息数量。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT COUNT(*) FROM messages WHERE attempt_id = ?", (attempt_id,)
                )
            ).fetchone()
        finally:
            await db.close()
        return int(row[0])

    async def get_pending_request(
        self, run_id: str, node_run_id: str | None = None
    ) -> RuntimeRequest | None:
        """读取最新的待处理请求。"""
        db = await self._connect()
        try:
            if node_run_id:
                cursor = await db.execute(
                    "SELECT * FROM runtime_requests WHERE run_id = ? AND node_run_id = ? "
                    "AND status = 'pending' ORDER BY created_at DESC LIMIT 1",
                    (run_id, node_run_id),
                )
            else:
                cursor = await db.execute(
                    "SELECT * FROM runtime_requests WHERE run_id = ? AND status = 'pending' "
                    "ORDER BY created_at DESC LIMIT 1",
                    (run_id,),
                )
            row = await cursor.fetchone()
        finally:
            await db.close()
        return self._request_row(row) if row else None

    async def answer_request(self, record_id: str, answer: dict) -> RuntimeRequest:
        """按记录主键标记请求已回答并返回更新记录。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "UPDATE runtime_requests SET status = 'answered', answer = ?, answered_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (json.dumps(answer, ensure_ascii=False), iso(datetime.now(UTC)), record_id),
            )
            if cursor.rowcount != 1:
                raise ConfigurationError("请求已处理或不存在", 409)
            row = await (
                await db.execute("SELECT * FROM runtime_requests WHERE id = ?", (record_id,))
            ).fetchone()
            await db.commit()
        finally:
            await db.close()
        return self._request_row(row)

    async def update_attempt_config_refs(self, attempt_id: str, config_refs: dict) -> None:
        """保存本次尝试使用的资源引用。"""
        db = await self._connect()
        try:
            await db.execute(
                "UPDATE attempts SET config_refs = ? WHERE id = ?",
                (json.dumps(config_refs, ensure_ascii=False), attempt_id),
            )
            await db.commit()
        finally:
            await db.close()

    async def cancel_pending_requests(self, run_id: str) -> None:
        """取消 Run 下所有未处理的请求。"""
        db = await self._connect()
        try:
            await db.execute(
                "UPDATE runtime_requests SET status = 'canceled' "
                "WHERE run_id = ? AND status = 'pending'",
                (run_id,),
            )
            await db.commit()
        finally:
            await db.close()

    async def interrupt_unfinished(self) -> None:
        """应用启动时把没有存活进程的运行标记为中断。"""
        db = await self._connect()
        try:
            await db.execute(
                "UPDATE runs SET status = 'interrupted', error = '应用已停止，可手动恢复' "
                "WHERE status IN ('running', 'waiting_input')"
            )
            await db.execute(
                "UPDATE node_runs SET status = 'interrupted' "
                "WHERE status IN ('running', 'waiting_input')"
            )
            await db.execute(
                "UPDATE attempts SET status = 'interrupted', finished_at = ? "
                "WHERE status IN ('running', 'waiting_input')",
                (iso(datetime.now(UTC)),),
            )
            await db.execute(
                "UPDATE runtime_requests SET status = 'canceled' WHERE status = 'pending'"
            )
            await db.commit()
        finally:
            await db.close()

    async def add_artifact(self, artifact: Artifact) -> None:
        """保存产物索引。"""
        db = await self._connect()
        try:
            await db.execute(
                "INSERT INTO artifacts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    artifact.id,
                    artifact.run_id,
                    artifact.node_run_id,
                    artifact.attempt_id,
                    artifact.format,
                    artifact.path,
                    artifact.size,
                    artifact.sha256,
                    json.dumps(artifact.contract, ensure_ascii=False)
                    if artifact.contract
                    else None,
                    iso(artifact.created_at),
                ),
            )
            await db.commit()
        finally:
            await db.close()

    async def list_artifacts(self, run_id: str) -> list[Artifact]:
        """列出 Run 的全部产物。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM artifacts WHERE run_id = ? ORDER BY created_at", (run_id,)
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        artifacts = []
        for row in rows:
            data = dict(row)
            data["contract"] = json.loads(data["contract"]) if data["contract"] else None
            artifacts.append(Artifact.model_validate(data))
        return artifacts

    async def get_artifact(self, run_id: str, artifact_id: str) -> Artifact:
        """读取单个产物索引。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT * FROM artifacts WHERE run_id = ? AND id = ?",
                    (run_id, artifact_id),
                )
            ).fetchone()
        finally:
            await db.close()
        if row is None:
            raise ConfigurationError("产物不存在", 404)
        data = dict(row)
        data["contract"] = json.loads(data["contract"]) if data["contract"] else None
        return Artifact.model_validate(data)

    async def add_event(
        self, run_id: str, node_run_id: str | None, event_type: str, payload: dict
    ) -> RunEvent:
        """追加一条运行事件并返回递增序号。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "INSERT INTO run_events (run_id, node_run_id, type, payload, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    run_id,
                    node_run_id,
                    event_type,
                    json.dumps(payload, ensure_ascii=False),
                    iso(datetime.now(UTC)),
                ),
            )
            await db.commit()
            seq = int(cursor.lastrowid)
        finally:
            await db.close()
        return RunEvent(
            seq=seq,
            run_id=run_id,
            node_run_id=node_run_id,
            type=event_type,
            payload=payload,
        )

    async def list_events(self, run_id: str, after: int = 0) -> list[RunEvent]:
        """读取指定序号之后的运行事件。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq",
                (run_id, after),
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        events = []
        for row in rows:
            data = dict(row)
            data["payload"] = json.loads(data["payload"])
            events.append(RunEvent.model_validate(data))
        return events

    async def has_active_runs(self, workflow_id: str) -> bool:
        """判断 Workflow 是否存在执行中或等待回答的 Run。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT 1 FROM runs WHERE workflow_id = ? AND status IN "
                    "('running', 'waiting_input') LIMIT 1",
                    (workflow_id,),
                )
            ).fetchone()
        finally:
            await db.close()
        return row is not None

    async def _update(
        self, table: str, key: str, value: str, fields: dict[str, Any], allowed: set[str]
    ) -> None:
        """按白名单字段更新一行记录。"""
        values = {name: field for name, field in fields.items() if name in allowed}
        if not values:
            return
        columns = ", ".join(f"{name} = ?" for name in values)
        parameters = [
            iso(field) if isinstance(field, datetime) else field for field in values.values()
        ]
        db = await self._connect()
        try:
            await db.execute(f"UPDATE {table} SET {columns} WHERE {key} = ?", (*parameters, value))
            await db.commit()
        finally:
            await db.close()
