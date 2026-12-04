# 以 SQLite 保存运行、节点尝试、消息、问题、产物索引和事件。
# @author tianjun
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite

from asomforge.configuration.errors import ConfigurationError
from asomforge.execution.contracts import (
    Artifact,
    Attempt,
    Message,
    NodeRun,
    PendingQuestion,
    Run,
    RunEvent,
    RunSummary,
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
    workflow_snapshot TEXT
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
    thread_id TEXT NOT NULL,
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
CREATE TABLE IF NOT EXISTS pending_questions (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    node_run_id TEXT NOT NULL REFERENCES node_runs(id),
    attempt_id TEXT NOT NULL REFERENCES attempts(id),
    question TEXT NOT NULL,
    status TEXT NOT NULL,
    answer TEXT,
    asked_at TEXT NOT NULL,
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
CREATE INDEX IF NOT EXISTS idx_questions_node_run ON pending_questions(node_run_id, status);
"""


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

    async def _ensure(self) -> None:
        """按需创建数据库目录和表结构。"""
        async with self._lock:
            if self._initialized:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            async with aiosqlite.connect(self.path) as db:
                await db.execute("PRAGMA journal_mode=WAL")
                await db.execute("PRAGMA busy_timeout=5000")
                await db.executescript(SCHEMA)
                cursor = await db.execute("PRAGMA table_info(runs)")
                columns = {row[1] for row in await cursor.fetchall()}
                if "workflow_snapshot" not in columns:
                    await db.execute("ALTER TABLE runs ADD COLUMN workflow_snapshot TEXT")
                await db.commit()
            self._initialized = True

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
                "created_at, started_at, finished_at, error, workflow_snapshot) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                "SELECT attempts.* FROM attempts "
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
            if workflow_id:
                cursor = await db.execute(
                    "SELECT id, workflow_id, title, status, created_at, finished_at "
                    "FROM runs WHERE workflow_id = ? ORDER BY created_at DESC",
                    (workflow_id,),
                )
            else:
                cursor = await db.execute(
                    "SELECT id, workflow_id, title, status, created_at, finished_at "
                    "FROM runs ORDER BY created_at DESC"
                )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [RunSummary.model_validate(dict(row)) for row in rows]

    async def update_run(self, run_id: str, **fields: Any) -> None:
        """更新 Run 的允许字段。"""
        await self._update(
            "runs", "id", run_id, fields, {"status", "error", "started_at", "finished_at"}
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
            await db.execute(
                "INSERT INTO attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    attempt.id,
                    attempt.node_run_id,
                    attempt.attempt_no,
                    attempt.thread_id,
                    attempt.status,
                    json.dumps(attempt.config_refs, ensure_ascii=False),
                    attempt.message_count,
                    iso(attempt.started_at),
                    iso(attempt.finished_at),
                    attempt.error,
                ),
            )
            await db.commit()
        finally:
            await db.close()

    async def get_attempt(self, attempt_id: str) -> Attempt:
        """读取执行尝试。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute("SELECT * FROM attempts WHERE id = ?", (attempt_id,))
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
            {"status", "message_count", "finished_at", "error"},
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

    async def list_message_ids(self, attempt_id: str) -> set[str]:
        """读取一次尝试已保存的消息 ID。"""
        db = await self._connect()
        try:
            cursor = await db.execute("SELECT id FROM messages WHERE attempt_id = ?", (attempt_id,))
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return {row[0] for row in rows}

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

    async def add_question(self, question: PendingQuestion) -> None:
        """保存待回答问题。"""
        db = await self._connect()
        try:
            await db.execute(
                "INSERT INTO pending_questions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    question.id,
                    question.run_id,
                    question.node_run_id,
                    question.attempt_id,
                    question.question,
                    question.status,
                    question.answer,
                    iso(question.asked_at),
                    iso(question.answered_at),
                ),
            )
            await db.commit()
        finally:
            await db.close()

    async def get_pending_question(
        self, run_id: str, node_run_id: str | None = None
    ) -> PendingQuestion | None:
        """读取最新的待回答问题。"""
        db = await self._connect()
        try:
            if node_run_id:
                cursor = await db.execute(
                    "SELECT * FROM pending_questions WHERE run_id = ? AND node_run_id = ? "
                    "AND status = 'pending' ORDER BY asked_at DESC LIMIT 1",
                    (run_id, node_run_id),
                )
            else:
                cursor = await db.execute(
                    "SELECT * FROM pending_questions WHERE run_id = ? AND status = 'pending' "
                    "ORDER BY asked_at DESC LIMIT 1",
                    (run_id,),
                )
            row = await cursor.fetchone()
        finally:
            await db.close()
        return PendingQuestion.model_validate(dict(row)) if row else None

    async def answer_question(self, question_id: str, answer: str) -> PendingQuestion:
        """标记问题已回答并返回更新记录。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "UPDATE pending_questions SET status = 'answered', answer = ?, answered_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (answer, iso(datetime.now(UTC)), question_id),
            )
            if cursor.rowcount != 1:
                raise ConfigurationError("问题已处理或不存在", 409)
            row = await (
                await db.execute("SELECT * FROM pending_questions WHERE id = ?", (question_id,))
            ).fetchone()
            await db.commit()
        finally:
            await db.close()
        return PendingQuestion.model_validate(dict(row))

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

    async def cancel_pending_questions(self, run_id: str) -> None:
        """取消 Run 下所有未回答的问题。"""
        db = await self._connect()
        try:
            await db.execute(
                "UPDATE pending_questions SET status = 'canceled' "
                "WHERE run_id = ? AND status = 'pending'",
                (run_id,),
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
