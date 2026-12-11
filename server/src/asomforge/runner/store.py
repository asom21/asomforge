# 以 SQLite 保存运行、节点尝试、聊天线程、消息、请求、产物索引和事件。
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
    ChatMessage,
    ChatRequest,
    ChatTurn,
    Conversation,
    InboxItem,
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
    workspace_id TEXT NOT NULL DEFAULT '',
    workspace_path TEXT NOT NULL DEFAULT '',
    workspace_mode TEXT NOT NULL DEFAULT 'worktree',
    workspace_branch TEXT NOT NULL DEFAULT '',
    auto_recovered INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL DEFAULT '',
    node_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'node',
    title TEXT NOT NULL,
    agent_profile_id TEXT NOT NULL DEFAULT '',
    agent_name TEXT NOT NULL DEFAULT '',
    last_run_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_turns (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    status TEXT NOT NULL,
    session_id TEXT NOT NULL DEFAULT '',
    error TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    turn_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    tool_name TEXT,
    tool_call_id TEXT,
    tool_calls TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_requests (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    turn_id TEXT NOT NULL,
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
CREATE TABLE IF NOT EXISTS node_runs (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    node_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    order_index INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    current_attempt_id TEXT REFERENCES attempts(id),
    input_artifact_id TEXT,
    output_artifact_id TEXT,
    review_status TEXT,
    review_feedback TEXT NOT NULL DEFAULT '',
    reviewed_at TEXT,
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
    conversation_id TEXT NOT NULL DEFAULT '',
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
CREATE INDEX IF NOT EXISTS idx_conversations_workspace ON conversations(workspace_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_chat_turns_conversation ON chat_turns(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_chat_messages_conversation ON chat_messages(conversation_id, seq);
CREATE INDEX IF NOT EXISTS idx_chat_requests_conversation ON chat_requests(conversation_id, status);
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
                        "workspace_id": "TEXT NOT NULL DEFAULT ''",
                        "workspace_path": "TEXT NOT NULL DEFAULT ''",
                        "workspace_mode": "TEXT NOT NULL DEFAULT 'worktree'",
                        "workspace_branch": "TEXT NOT NULL DEFAULT ''",
                        "auto_recovered": "INTEGER NOT NULL DEFAULT 0",
                    },
                )
                await self._add_columns(
                    db,
                    "conversations",
                    {"kind": "TEXT NOT NULL DEFAULT 'node'"},
                )
                await self._add_columns(
                    db,
                    "node_runs",
                    {
                        "conversation_id": "TEXT NOT NULL DEFAULT ''",
                        "review_status": "TEXT",
                        "review_feedback": "TEXT NOT NULL DEFAULT ''",
                        "reviewed_at": "TEXT",
                    },
                )
                await self._add_columns(
                    db,
                    "messages",
                    {"conversation_id": "TEXT NOT NULL DEFAULT ''"},
                )
                await db.execute(
                    "CREATE INDEX IF NOT EXISTS idx_messages_conversation "
                    "ON messages(conversation_id, seq)"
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

    async def create_run(
        self,
        run: Run,
        nodes: list[NodeRun],
        workflow_snapshot: str,
        conversations: list[Conversation] | None = None,
    ) -> None:
        """在事务中创建 Run、新对话线程、节点记录和流程定义快照。"""
        db = await self._connect()
        try:
            await db.execute(
                "INSERT INTO runs (id, workflow_id, workflow_revision, title, input, status, "
                "created_at, started_at, finished_at, error, workflow_snapshot, workspace_id, "
                "workspace_path, workspace_mode, workspace_branch) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                    run.workspace_id,
                    run.workspace_path,
                    run.workspace_mode,
                    run.workspace_branch,
                ),
            )
            for conversation in conversations or []:
                await db.execute(
                    "INSERT INTO conversations (id, workspace_id, workflow_id, node_id, title, "
                    "agent_profile_id, agent_name, last_run_id, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        conversation.id,
                        conversation.workspace_id,
                        conversation.workflow_id,
                        conversation.node_id,
                        conversation.title,
                        conversation.agent_profile_id,
                        conversation.agent_name,
                        conversation.last_run_id,
                        iso(conversation.created_at),
                        iso(conversation.updated_at),
                    ),
                )
            for node in nodes:
                await db.execute(
                    "INSERT INTO node_runs (id, run_id, node_id, conversation_id, name, "
                    "order_index, status, attempt_count, current_attempt_id, input_artifact_id, "
                    "output_artifact_id, review_status, review_feedback, reviewed_at, error, "
                    "created_at, started_at, finished_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        node.id,
                        node.run_id,
                        node.node_id,
                        node.conversation_id,
                        node.name,
                        node.order_index,
                        node.status,
                        node.attempt_count,
                        node.current_attempt_id,
                        node.input_artifact_id,
                        node.output_artifact_id,
                        node.review_status,
                        node.review_feedback,
                        iso(node.reviewed_at),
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

    async def list_runs(
        self, workflow_id: str | None = None, workspace_id: str | None = None
    ) -> list[RunSummary]:
        """按 Workflow 或工作区筛选运行摘要。"""
        db = await self._connect()
        try:
            query = (
                "SELECT r.id, r.workflow_id, r.workspace_id, r.title, r.status, r.created_at, "
                "r.finished_at, (SELECT COUNT(*) FROM node_runs nr WHERE nr.run_id = r.id "
                "AND nr.conversation_id <> '') AS conversation_count FROM runs r"
            )
            conditions = []
            parameters: list[str] = []
            if workflow_id:
                conditions.append("r.workflow_id = ?")
                parameters.append(workflow_id)
            if workspace_id:
                conditions.append("r.workspace_id = ?")
                parameters.append(workspace_id)
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            cursor = await db.execute(query + " ORDER BY r.created_at DESC", tuple(parameters))
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [RunSummary.model_validate(dict(row)) for row in rows]

    async def list_conversations(
        self, workspace_id: str | None = None, workflow_id: str | None = None
    ) -> list[Conversation]:
        """按工作区或 Workflow 列出对话线程及消息数量。"""
        db = await self._connect()
        try:
            query = (
                "SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) "
                "+ (SELECT COUNT(*) FROM chat_messages cm WHERE cm.conversation_id = c.id) "
                "AS message_count FROM conversations c"
            )
            conditions = ["c.kind = 'node'"]
            parameters: list[str] = []
            if workspace_id:
                conditions.append("c.workspace_id = ?")
                parameters.append(workspace_id)
            if workflow_id:
                conditions.append("c.workflow_id = ?")
                parameters.append(workflow_id)
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            cursor = await db.execute(query + " ORDER BY c.updated_at DESC", tuple(parameters))
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [Conversation.model_validate(dict(row)) for row in rows]

    async def list_inbox(self, workspace_id: str | None = None) -> list[InboxItem]:
        """汇总待回答、待确认和失败的运行事项。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM ("
                "SELECT 'request:' || rr.id AS id, 'request' AS kind, rr.kind AS request_kind, "
                "rr.run_id, rr.node_run_id, r.workspace_id, r.workflow_id, r.title AS run_title, "
                "nr.name AS node_name, rr.prompt, rr.created_at "
                "FROM runtime_requests rr JOIN runs r ON r.id = rr.run_id "
                "JOIN node_runs nr ON nr.id = rr.node_run_id WHERE rr.status = 'pending' "
                "UNION ALL "
                "SELECT 'review:' || nr.id AS id, 'review' AS kind, NULL AS request_kind, "
                "nr.run_id, nr.id AS node_run_id, r.workspace_id, r.workflow_id, "
                "r.title AS run_title, nr.name AS node_name, '节点已完成，等待确认' AS prompt, "
                "COALESCE(nr.finished_at, nr.started_at, nr.created_at) AS created_at "
                "FROM node_runs nr JOIN runs r ON r.id = nr.run_id "
                "WHERE nr.status = 'waiting_review' "
                "UNION ALL "
                "SELECT 'failed:' || nr.id AS id, 'failed' AS kind, NULL AS request_kind, "
                "nr.run_id, nr.id AS node_run_id, r.workspace_id, r.workflow_id, "
                "r.title AS run_title, nr.name AS node_name, "
                "COALESCE(nr.error, '节点执行失败') AS prompt, "
                "COALESCE(nr.finished_at, nr.started_at, nr.created_at) AS created_at "
                "FROM node_runs nr JOIN runs r ON r.id = nr.run_id "
                "WHERE nr.status = 'failed'"
                ") WHERE (? = '' OR workspace_id = ?) ORDER BY created_at DESC",
                (workspace_id or "", workspace_id or ""),
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [InboxItem.model_validate(dict(row)) for row in rows]

    async def get_conversation(self, conversation_id: str) -> Conversation:
        """读取单个对话线程及消息数量。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT c.*, (SELECT COUNT(*) FROM messages m "
                    "WHERE m.conversation_id = c.id) "
                    "+ (SELECT COUNT(*) FROM chat_messages cm "
                    "WHERE cm.conversation_id = c.id) AS message_count "
                    "FROM conversations c WHERE c.id = ?",
                    (conversation_id,),
                )
            ).fetchone()
        finally:
            await db.close()
        if row is None:
            raise ConfigurationError("对话线程不存在", 404)
        return Conversation.model_validate(dict(row))

    async def list_run_conversations(self, run_id: str) -> list[Conversation]:
        """读取 Run 中节点使用的对话线程。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) "
                "AS message_count FROM conversations c "
                "JOIN node_runs nr ON nr.conversation_id = c.id "
                "WHERE nr.run_id = ? GROUP BY c.id ORDER BY MIN(nr.order_index)",
                (run_id,),
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [Conversation.model_validate(dict(row)) for row in rows]

    async def list_conversation_messages(self, conversation_id: str) -> list[Message]:
        """按序号读取对话线程的全部消息。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at, seq",
                (conversation_id,),
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [self._message_row(row) for row in rows]

    async def touch_conversation(self, conversation_id: str, run_id: str) -> None:
        """更新对话线程的最后运行时间和消息时间。"""
        if not conversation_id:
            return
        db = await self._connect()
        try:
            await db.execute(
                "UPDATE conversations SET updated_at = ?, last_run_id = ? WHERE id = ?",
                (iso(datetime.now(UTC)), run_id, conversation_id),
            )
            await db.commit()
        finally:
            await db.close()

    async def create_chat_conversation(self, conversation: Conversation) -> None:
        """保存一个独立聊天线程。"""
        db = await self._connect()
        try:
            await db.execute(
                "INSERT INTO conversations (id, workspace_id, workflow_id, node_id, kind, "
                "title, agent_profile_id, agent_name, last_run_id, created_at, updated_at) "
                "VALUES (?, ?, '', '', 'chat', ?, ?, ?, '', ?, ?)",
                (
                    conversation.id,
                    conversation.workspace_id,
                    conversation.title,
                    conversation.agent_profile_id,
                    conversation.agent_name,
                    iso(conversation.created_at),
                    iso(conversation.updated_at),
                ),
            )
            await db.commit()
        finally:
            await db.close()

    async def list_chat_conversations(self, workspace_id: str | None = None) -> list[Conversation]:
        """按工作区列出独立聊天线程及最近回合状态。"""
        db = await self._connect()
        try:
            query = (
                "SELECT c.*, (SELECT COUNT(*) FROM chat_messages cm "
                "WHERE cm.conversation_id = c.id) AS message_count, "
                "COALESCE((SELECT t.status FROM chat_turns t WHERE t.conversation_id = c.id "
                "ORDER BY t.created_at DESC LIMIT 1), '') AS status "
                "FROM conversations c WHERE c.kind = 'chat'"
            )
            parameters: list[str] = []
            if workspace_id:
                query += " AND c.workspace_id = ?"
                parameters.append(workspace_id)
            cursor = await db.execute(query + " ORDER BY c.updated_at DESC", tuple(parameters))
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [Conversation.model_validate(dict(row)) for row in rows]

    async def touch_chat_conversation(self, conversation_id: str) -> None:
        """更新聊天线程的最近消息时间。"""
        db = await self._connect()
        try:
            await db.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (iso(datetime.now(UTC)), conversation_id),
            )
            await db.commit()
        finally:
            await db.close()

    async def add_chat_turn(self, turn: ChatTurn) -> None:
        """保存一轮聊天执行记录。"""
        db = await self._connect()
        try:
            await db.execute(
                "INSERT INTO chat_turns (id, conversation_id, status, session_id, error, "
                "created_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    turn.id,
                    turn.conversation_id,
                    turn.status,
                    turn.session_id,
                    turn.error,
                    iso(turn.created_at),
                    iso(turn.finished_at),
                ),
            )
            await db.commit()
        finally:
            await db.close()

    async def update_chat_turn(self, turn_id: str, **fields: Any) -> None:
        """更新聊天回合的允许字段。"""
        allowed = {"status", "session_id", "error", "finished_at"}
        await self._update("chat_turns", "id", turn_id, fields, allowed)

    @staticmethod
    def _chat_turn_row(row: aiosqlite.Row) -> ChatTurn:
        """把数据库行转换为聊天回合记录。"""
        return ChatTurn.model_validate(dict(row))

    async def list_chat_turns(self, conversation_id: str) -> list[ChatTurn]:
        """按时间读取聊天线程的全部回合。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM chat_turns WHERE conversation_id = ? ORDER BY created_at, rowid",
                (conversation_id,),
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [self._chat_turn_row(row) for row in rows]

    async def latest_chat_turn(self, conversation_id: str) -> ChatTurn | None:
        """读取聊天线程最近一轮回合。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT * FROM chat_turns WHERE conversation_id = ? "
                    "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                    (conversation_id,),
                )
            ).fetchone()
        finally:
            await db.close()
        return self._chat_turn_row(row) if row else None

    async def last_chat_session(self, conversation_id: str) -> str:
        """返回最近一次成功保存的 CLI 会话 ID。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT session_id FROM chat_turns WHERE conversation_id = ? "
                    "AND session_id <> '' ORDER BY created_at DESC, rowid DESC LIMIT 1",
                    (conversation_id,),
                )
            ).fetchone()
        finally:
            await db.close()
        return str(row[0]) if row else ""

    async def add_chat_message(self, message: ChatMessage) -> ChatMessage:
        """按对话追加一条聊天消息并返回带序号的消息。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT COALESCE(MAX(seq), 0) + 1 FROM chat_messages WHERE conversation_id = ?",
                    (message.conversation_id,),
                )
            ).fetchone()
            stored = message.model_copy(update={"seq": int(row[0])})
            await db.execute(
                "INSERT INTO chat_messages (id, conversation_id, turn_id, seq, role, content, "
                "tool_name, tool_call_id, tool_calls, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    stored.id,
                    stored.conversation_id,
                    stored.turn_id,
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

    @staticmethod
    def _chat_message_row(row: aiosqlite.Row) -> ChatMessage:
        """把数据库行转换为聊天消息记录。"""
        data = dict(row)
        data["tool_calls"] = json.loads(data["tool_calls"]) if data["tool_calls"] else None
        return ChatMessage.model_validate(data)

    async def list_chat_messages(self, conversation_id: str) -> list[ChatMessage]:
        """按序号读取聊天线程的全部消息。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM chat_messages WHERE conversation_id = ? ORDER BY seq",
                (conversation_id,),
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        return [self._chat_message_row(row) for row in rows]

    async def add_chat_request(self, request: ChatRequest) -> None:
        """保存一条聊天回合的运行时请求。"""
        db = await self._connect()
        try:
            await db.execute(
                "INSERT INTO chat_requests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    request.id,
                    request.conversation_id,
                    request.turn_id,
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
    def _chat_request_row(row: aiosqlite.Row) -> ChatRequest:
        """把数据库行转换为聊天运行时请求。"""
        data = dict(row)
        data["options"] = [
            RuntimeOption.model_validate(item) for item in json.loads(data["options"])
        ]
        data["multiple"] = bool(data["multiple"])
        data["allow_custom"] = bool(data["allow_custom"])
        data["answer"] = json.loads(data["answer"]) if data["answer"] else None
        return ChatRequest.model_validate(data)

    async def get_chat_request(self, conversation_id: str, request_id: str) -> ChatRequest:
        """按对话和请求 ID 读取聊天运行时请求。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT * FROM chat_requests WHERE conversation_id = ? AND request_id = ?",
                    (conversation_id, request_id),
                )
            ).fetchone()
        finally:
            await db.close()
        if row is None:
            raise ConfigurationError("请求不存在", 404)
        return self._chat_request_row(row)

    async def get_pending_chat_request(self, conversation_id: str) -> ChatRequest | None:
        """读取聊天线程最新的待处理请求。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT * FROM chat_requests WHERE conversation_id = ? "
                    "AND status = 'pending' ORDER BY created_at DESC, rowid DESC LIMIT 1",
                    (conversation_id,),
                )
            ).fetchone()
        finally:
            await db.close()
        return self._chat_request_row(row) if row else None

    async def answer_chat_request(self, record_id: str, answer: dict) -> ChatRequest:
        """标记聊天运行时请求已回答并返回更新记录。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "UPDATE chat_requests SET status = 'answered', answer = ?, answered_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (json.dumps(answer, ensure_ascii=False), iso(datetime.now(UTC)), record_id),
            )
            if cursor.rowcount != 1:
                raise ConfigurationError("请求已处理或不存在", 409)
            row = await (
                await db.execute("SELECT * FROM chat_requests WHERE id = ?", (record_id,))
            ).fetchone()
            await db.commit()
        finally:
            await db.close()
        return self._chat_request_row(row)

    async def cancel_pending_chat_requests(self, conversation_id: str) -> None:
        """取消聊天线程中所有未处理的请求。"""
        db = await self._connect()
        try:
            await db.execute(
                "UPDATE chat_requests SET status = 'canceled' "
                "WHERE conversation_id = ? AND status = 'pending'",
                (conversation_id,),
            )
            await db.commit()
        finally:
            await db.close()

    async def has_chat_conversations_in_workspace(self, workspace_id: str) -> bool:
        """判断工作区中是否存在独立聊天线程。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT 1 FROM conversations WHERE workspace_id = ? AND kind = 'chat' LIMIT 1",
                    (workspace_id,),
                )
            ).fetchone()
        finally:
            await db.close()
        return row is not None

    async def chat_references_agent(self, agent_id: str) -> bool:
        """判断是否有独立聊天线程引用该 Agent 配置。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT 1 FROM conversations WHERE kind = 'chat' "
                    "AND agent_profile_id = ? LIMIT 1",
                    (agent_id,),
                )
            ).fetchone()
        finally:
            await db.close()
        return row is not None

    async def delete_chat_conversation(self, conversation_id: str) -> None:
        """删除聊天线程及其消息、回合和请求记录。"""
        db = await self._connect()
        try:
            for table in ("chat_messages", "chat_turns", "chat_requests"):
                await db.execute(
                    f"DELETE FROM {table} WHERE conversation_id = ?", (conversation_id,)
                )
            await db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
            await db.commit()
        finally:
            await db.close()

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
                "workspace_id",
                "workspace_path",
                "workspace_mode",
                "workspace_branch",
                "auto_recovered",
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
                "conversation_id",
                "input_artifact_id",
                "output_artifact_id",
                "review_status",
                "review_feedback",
                "reviewed_at",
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
                "INSERT INTO messages (id, run_id, node_run_id, attempt_id, conversation_id, seq, "
                "role, content, tool_name, tool_call_id, tool_calls, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    stored.id,
                    stored.run_id,
                    stored.node_run_id,
                    stored.attempt_id,
                    stored.conversation_id,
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

    @staticmethod
    def _message_row(row: aiosqlite.Row) -> Message:
        """把数据库行转换为消息记录。"""
        data = dict(row)
        data["tool_calls"] = json.loads(data["tool_calls"]) if data["tool_calls"] else None
        return Message.model_validate(data)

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
        return [self._message_row(row) for row in rows]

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

    async def interrupt_chat_turns(self) -> None:
        """应用启动或停止时把没有存活进程的聊天回合标记为中断。"""
        db = await self._connect()
        try:
            await db.execute(
                "UPDATE chat_turns SET status = 'interrupted', finished_at = ?, "
                "error = '应用已停止' WHERE status IN ('running', 'waiting_input')",
                (iso(datetime.now(UTC)),),
            )
            await db.execute(
                "UPDATE chat_requests SET status = 'canceled' WHERE status = 'pending'"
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
        """判断 Workflow 是否存在执行中、等待回答或待确认的 Run。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT 1 FROM runs WHERE workflow_id = ? AND status IN "
                    "('running', 'waiting_input', 'waiting_review') LIMIT 1",
                    (workflow_id,),
                )
            ).fetchone()
        finally:
            await db.close()
        return row is not None

    async def list_interrupted_runs(self) -> list[Run]:
        """列出应用停止后中断且尚未自动恢复的 Run。"""
        db = await self._connect()
        try:
            cursor = await db.execute(
                "SELECT * FROM runs WHERE status = 'interrupted' AND auto_recovered = 0 "
                "ORDER BY created_at"
            )
            rows = await cursor.fetchall()
        finally:
            await db.close()
        runs = []
        for row in rows:
            data = dict(row)
            data.pop("workflow_snapshot", None)
            runs.append(Run.model_validate(data))
        return runs

    async def has_runs_in_workspace(self, workspace_id: str) -> bool:
        """判断工作区是否已有运行记录。"""
        db = await self._connect()
        try:
            row = await (
                await db.execute(
                    "SELECT 1 FROM runs WHERE workspace_id = ? LIMIT 1",
                    (workspace_id,),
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
