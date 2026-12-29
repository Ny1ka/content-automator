"""SQLite storage for private chat threads and messages."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

Part = dict[str, Any]


@dataclass(frozen=True)
class Thread:
    id: str
    title: str
    renamed: bool
    created_at: float
    updated_at: float
    style: str | None
    footage: list[str]
    current: dict[str, Any] | None
    state: dict[str, Any]

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Message:
    id: str
    thread_id: str
    seq: int
    role: str
    created_at: float
    parts: list[Part]

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def _title(title: str) -> str:
    clean = " ".join(title.split())[:80].rstrip()
    if not clean:
        raise ValueError("title must not be empty")
    return clean


def _require(row: sqlite3.Row | None, identifier: str) -> sqlite3.Row:
    if row is None:
        raise KeyError(identifier)
    return row


class ChatStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS threads (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    renamed INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    style TEXT,
                    footage TEXT NOT NULL,
                    current TEXT NOT NULL DEFAULT 'null',
                    state TEXT NOT NULL DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS threads_updated ON threads (updated_at);
                CREATE TABLE IF NOT EXISTS messages (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT NOT NULL UNIQUE,
                    thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK (role IN ('user', 'editor')),
                    created_at REAL NOT NULL,
                    parts TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS messages_thread_seq ON messages (thread_id, seq);
                CREATE TABLE IF NOT EXISTS wording (
                    said TEXT PRIMARY KEY,
                    means TEXT NOT NULL,
                    thread_id TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                """
            )

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path, timeout=30.0, isolation_level=None)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("PRAGMA foreign_keys=ON")
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _thread(row: sqlite3.Row) -> Thread:
        return Thread(
            id=row["id"],
            title=row["title"],
            renamed=bool(row["renamed"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            style=row["style"],
            footage=json.loads(row["footage"]),
            current=json.loads(row["current"]),
            state=json.loads(row["state"]),
        )

    @staticmethod
    def _message(row: sqlite3.Row) -> Message:
        return Message(
            id=row["id"],
            thread_id=row["thread_id"],
            seq=row["seq"],
            role=row["role"],
            created_at=row["created_at"],
            parts=json.loads(row["parts"]),
        )

    def create_thread(
        self, title: str, *, style: str | None = None, footage: Sequence[str] = (), created_at: float | None = None
    ) -> Thread:
        identifier = f"chat_{uuid.uuid4().hex[:12]}"
        timestamp = time.time() if created_at is None else created_at
        with self._connect() as connection:
            row = connection.execute(
                """INSERT INTO threads (id, title, created_at, updated_at, style, footage)
                VALUES (?, ?, ?, ?, ?, ?) RETURNING *""",
                (identifier, _title(title), timestamp, timestamp, style, json.dumps(list(footage))),
            ).fetchone()
            return self._thread(_require(row, identifier))

    def thread(self, thread_id: str) -> Thread:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM threads WHERE id = ?", (thread_id,)).fetchone()
            return self._thread(_require(row, thread_id))

    def threads(self, *, limit: int = 100, query: str = "") -> list[Thread]:
        with self._connect() as connection:
            if not query:
                rows = connection.execute(
                    "SELECT * FROM threads ORDER BY updated_at DESC, rowid DESC LIMIT ?", (max(0, limit),)
                )
            else:
                # instr searches literally, including %, _ and backslash.
                connection.create_function("casefold", 1, str.casefold, deterministic=True)
                rows = connection.execute(
                    """
                    SELECT * FROM threads
                    WHERE instr(casefold(title), :query) > 0 OR EXISTS (
                        SELECT 1 FROM messages, json_each(messages.parts) AS part
                        WHERE messages.thread_id = threads.id
                        AND part.value ->> '$.type' = 'text'
                        AND json_type(part.value, '$.text') = 'text'
                        AND instr(casefold(COALESCE(CAST(part.value ->> '$.text' AS TEXT), '')), :query) > 0
                    )
                    ORDER BY updated_at DESC, rowid DESC LIMIT :limit
                    """,
                    {"query": query.casefold(), "limit": max(0, limit)},
                )
            return [self._thread(row) for row in rows]

    def update_thread(self, thread_id: str, *, touch: bool = True, **changes: Any) -> Thread:
        unexpected = changes.keys() - {"style", "footage", "current", "state"}
        if unexpected:
            raise ValueError(f"cannot update thread fields: {', '.join(sorted(unexpected))}")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM threads WHERE id = ?", (thread_id,)).fetchone()
            thread = self._thread(_require(row, thread_id))
            updated_at = max(thread.updated_at, time.time()) if touch else thread.updated_at
            updated = replace(thread, updated_at=updated_at, **changes)
            row = connection.execute(
                "UPDATE threads SET style = ?, footage = ?, current = ?, state = ?, updated_at = ? "
                "WHERE id = ? RETURNING *",
                (
                    updated.style,
                    json.dumps(updated.footage),
                    json.dumps(updated.current),
                    json.dumps(updated.state),
                    updated.updated_at,
                    thread_id,
                ),
            ).fetchone()
            return self._thread(_require(row, thread_id))

    def set_title(self, thread_id: str, title: str, *, by_user: bool) -> Thread:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM threads WHERE id = ?", (thread_id,)).fetchone()
            thread = self._thread(_require(row, thread_id))
            if thread.renamed and not by_user:
                return thread
            row = connection.execute(
                "UPDATE threads SET title = ?, renamed = ?, updated_at = max(updated_at, ?) WHERE id = ? RETURNING *",
                (_title(title), by_user, time.time(), thread_id),
            ).fetchone()
            return self._thread(_require(row, thread_id))

    def delete_thread(self, thread_id: str) -> None:
        with self._connect() as connection:
            if not connection.execute("DELETE FROM threads WHERE id = ?", (thread_id,)).rowcount:
                raise KeyError(thread_id)

    def add_message(
        self, thread_id: str, role: str, parts: Sequence[Part], *, created_at: float | None = None
    ) -> Message:
        if role not in ("user", "editor"):
            raise ValueError("role must be user or editor")
        identifier = f"msg_{uuid.uuid4().hex[:12]}"
        timestamp = time.time() if created_at is None else created_at
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            updated = connection.execute(
                "UPDATE threads SET updated_at = max(updated_at, ?) WHERE id = ?", (timestamp, thread_id)
            )
            if not updated.rowcount:
                raise KeyError(thread_id)
            row = connection.execute(
                "INSERT INTO messages (id, thread_id, role, created_at, parts) VALUES (?, ?, ?, ?, ?) RETURNING *",
                (identifier, thread_id, role, timestamp, json.dumps(list(parts))),
            ).fetchone()
            return self._message(_require(row, identifier))

    def message(self, message_id: str) -> Message:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            return self._message(_require(row, message_id))

    def messages(self, thread_id: str, *, limit: int | None = None) -> list[Message]:
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT * FROM (SELECT * FROM messages WHERE thread_id = ? ORDER BY seq DESC LIMIT ?)
                ORDER BY seq""",
                (thread_id, -1 if limit is None else max(0, limit)),
            )
            return [self._message(row) for row in rows]

    def _write_parts(self, connection: sqlite3.Connection, message_id: str, parts: Sequence[Part]) -> Message:
        row = connection.execute(
            "UPDATE messages SET parts = ? WHERE id = ? RETURNING *", (json.dumps(list(parts)), message_id)
        ).fetchone()
        return self._message(_require(row, message_id))

    def update_message(self, message_id: str, parts: Sequence[Part]) -> Message:
        with self._connect() as connection:
            return self._write_parts(connection, message_id, parts)

    def update_part(self, message_id: str, index: int, **changes: Any) -> Message:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            message = self._message(_require(row, message_id))
            message.parts[index].update(changes)
            return self._write_parts(connection, message_id, message.parts)

    def messages_with_part(self, part_type: str) -> list[Message]:
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT * FROM messages WHERE EXISTS (
                    SELECT 1 FROM json_each(messages.parts) AS part WHERE part.value ->> '$.type' = ?
                ) ORDER BY seq""",
                (part_type,),
            )
            return [self._message(row) for row in rows]

    def message_by_key(self, key: str) -> Message | None:
        """The message the panel sent under this key, if it got here."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM messages WHERE role = 'user' AND parts ->> '$[0].key' = ? LIMIT 1", (key,)
            ).fetchone()
            return self._message(row) if row else None

    def messages_for_job(self, job_id: str) -> list[Message]:
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT * FROM messages WHERE EXISTS (
                    SELECT 1 FROM json_each(messages.parts) AS part
                    WHERE part.value ->> '$.job_id' = :job OR (
                        json_type(part.value, '$.jobs') = 'array' AND EXISTS (
                            SELECT 1 FROM json_each(part.value, '$.jobs') WHERE value = :job
                        )
                    )
                ) ORDER BY seq""",
                {"job": job_id},
            )
            return [self._message(row) for row in rows]

    def get_meta(self, key: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row is not None else None

    def wording(self) -> dict[str, str]:
        """The user's own words for a change, as they confirmed them: {what they say: what it means}."""
        with self._connect() as connection:
            return {str(r["said"]): str(r["means"]) for r in connection.execute("SELECT said, means FROM wording")}

    def learn_wording(self, thread_id: str, said: str, means: str) -> None:
        """It goes when the chat it was learned in is deleted."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO wording (said, means, thread_id) VALUES (?, ?, ?) "
                "ON CONFLICT(said) DO UPDATE SET means = excluded.means, thread_id = excluded.thread_id",
                (said, means, thread_id),
            )

    def forget_wording(self, said: Sequence[str]) -> None:
        with self._connect() as connection:
            connection.executemany("DELETE FROM wording WHERE said = ?", [(s,) for s in said])

    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
