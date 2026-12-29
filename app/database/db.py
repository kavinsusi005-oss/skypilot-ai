"""Thread-safe SQLite storage layer."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    agent_mode TEXT NOT NULL DEFAULT 'computer',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    conversation_id TEXT,
    goal TEXT NOT NULL,
    agent_mode TEXT NOT NULL DEFAULT 'computer',
    status TEXT NOT NULL,
    plan_json TEXT NOT NULL DEFAULT '[]',
    result_summary TEXT NOT NULL DEFAULT '',
    error_message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS task_steps (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    step_index INTEGER NOT NULL,
    phase TEXT NOT NULL,
    tool_name TEXT NOT NULL DEFAULT '',
    args_json TEXT NOT NULL DEFAULT '{}',
    observation TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    screenshot_path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    action TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    decision TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kv_preferences (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_steps_task ON task_steps(task_id, step_index);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_logs(created_at DESC);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """SQLite database wrapper safe across GUI and background worker threads."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=15.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # --- Conversations ---
    def create_conversation(self, title: str, agent_mode: str = "computer") -> str:
        cid = uuid.uuid4().hex
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO conversations (id, title, agent_mode, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (cid, title[:120], agent_mode, now, now),
            )
        return cid

    def list_conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def update_conversation_title(self, conversation_id: str, title: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (title[:120], utc_now(), conversation_id),
            )

    def delete_conversation(self, conversation_id: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        mid = uuid.uuid4().hex
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO messages (id, conversation_id, role, content, metadata_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (mid, conversation_id, role, content, json.dumps(metadata or {}), now),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
        return mid

    def get_messages(self, conversation_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
                (conversation_id,),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
            result.append(item)
        return result

    # --- Tasks ---
    def create_task(self, goal: str, agent_mode: str = "computer", conversation_id: str | None = None) -> str:
        tid = uuid.uuid4().hex
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO tasks (id, conversation_id, goal, agent_mode, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (tid, conversation_id, goal, agent_mode, "pending", now, now),
            )
        return tid

    def update_task(
        self,
        task_id: str,
        *,
        status: str | None = None,
        plan: list[str] | None = None,
        result_summary: str | None = None,
        error_message: str | None = None,
    ) -> None:
        fields: list[str] = ["updated_at = ?"]
        values: list[Any] = [utc_now()]
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if plan is not None:
            fields.append("plan_json = ?")
            values.append(json.dumps(plan))
        if result_summary is not None:
            fields.append("result_summary = ?")
            values.append(result_summary)
        if error_message is not None:
            fields.append("error_message = ?")
            values.append(error_message)
        values.append(task_id)
        with self.connect() as conn:
            conn.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?", values)

    def add_task_step(
        self,
        task_id: str,
        step_index: int,
        phase: str,
        *,
        tool_name: str = "",
        args: dict[str, Any] | None = None,
        observation: str = "",
        status: str = "ok",
        screenshot_path: str = "",
    ) -> str:
        sid = uuid.uuid4().hex
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO task_steps (id, task_id, step_index, phase, tool_name, args_json, observation, status, screenshot_path, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sid,
                    task_id,
                    step_index,
                    phase,
                    tool_name,
                    json.dumps(args or {}),
                    observation,
                    status,
                    screenshot_path,
                    utc_now(),
                ),
            )
        return sid

    def list_tasks(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["plan"] = json.loads(item.pop("plan_json") or "[]")
            out.append(item)
        return out

    def get_task_steps(self, task_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM task_steps WHERE task_id = ? ORDER BY step_index ASC, created_at ASC",
                (task_id,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["args"] = json.loads(item.pop("args_json") or "{}")
            out.append(item)
        return out

    # --- Audit Logs ---
    def add_audit_log(
        self,
        category: str,
        action: str,
        risk_level: str,
        decision: str,
        details: dict[str, Any] | None = None,
    ) -> str:
        aid = uuid.uuid4().hex
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO audit_logs (id, category, action, risk_level, decision, details_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (aid, category, action, risk_level, decision, json.dumps(details or {}), utc_now()),
            )
        return aid

    def list_audit_logs(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["details"] = json.loads(item.pop("details_json") or "{}")
            out.append(item)
        return out

    # --- Preferences ---
    def set_preference(self, key: str, value: Any) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO kv_preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
                (key, json.dumps(value), utc_now()),
            )

    def get_preference(self, key: str, default: Any = None) -> Any:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM kv_preferences WHERE key = ?", (key,)
            ).fetchone()
        if not row:
            return default
        return json.loads(row["value_json"])
