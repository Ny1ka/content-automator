"""Crash-safe SQLite-backed jobs."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
import uuid
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger("engine.jobs")


def _dumps(value: dict[str, Any] | None) -> str | None:
    return json.dumps(value, sort_keys=True) if value is not None else None


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class InvalidTransition(ValueError):
    """Raised when an operation does not apply to a job's current state."""


@dataclass(frozen=True)
class Job:
    id: str
    kind: str
    params: dict[str, Any]
    state: JobState
    stage: str | None
    progress: float
    eta_s: float | None
    result: dict[str, Any] | None
    error: str | None
    attempts: int
    worker: str | None
    created_at: float
    updated_at: float
    heartbeat_at: float | None
    cancel_requested: bool


class JobQueue:
    """A SQLite job queue safe for independent workers."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    params TEXT NOT NULL,
                    dedupe_key TEXT,
                    state TEXT NOT NULL,
                    stage TEXT,
                    progress REAL NOT NULL DEFAULT 0,
                    eta_s REAL,
                    result TEXT,
                    error TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    worker TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    heartbeat_at REAL,
                    cancel_requested INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS jobs_dedupe_active
                    ON jobs (dedupe_key, state);
                CREATE INDEX IF NOT EXISTS jobs_claim_order
                    ON jobs (state, created_at, id);
                CREATE TABLE IF NOT EXISTS job_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    type TEXT NOT NULL,
                    data TEXT NOT NULL,
                    ts REAL NOT NULL
                );
                """
            )

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection]:
        """One short-lived connection per operation: commit on success, roll back on error, always close."""
        connection = sqlite3.connect(self.db_path, timeout=30.0, isolation_level=None)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("PRAGMA busy_timeout=30000")
            yield connection
            if connection.in_transaction:
                connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    @staticmethod
    def _job(row: sqlite3.Row) -> Job:
        result_text = row["result"]
        return Job(
            id=str(row["id"]),
            kind=str(row["kind"]),
            params=json.loads(str(row["params"])),
            state=JobState(str(row["state"])),
            stage=str(row["stage"]) if row["stage"] is not None else None,
            progress=float(row["progress"]),
            eta_s=float(row["eta_s"]) if row["eta_s"] is not None else None,
            result=json.loads(str(result_text)) if result_text is not None else None,
            error=str(row["error"]) if row["error"] is not None else None,
            attempts=int(row["attempts"]),
            worker=str(row["worker"]) if row["worker"] is not None else None,
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
            heartbeat_at=float(row["heartbeat_at"]) if row["heartbeat_at"] is not None else None,
            cancel_requested=bool(row["cancel_requested"]),
        )

    @staticmethod
    def _event(connection: sqlite3.Connection, job_id: str, event_type: str, data: dict[str, Any]) -> None:
        connection.execute(
            "INSERT INTO job_events (job_id, type, data, ts) VALUES (?, ?, ?, ?)",
            (job_id, event_type, json.dumps(data, sort_keys=True), time.time()),
        )

    @staticmethod
    def _require(row: sqlite3.Row | None, job_id: str) -> sqlite3.Row:
        if row is None:
            raise KeyError(job_id)
        return row

    def _get_connection(self, connection: sqlite3.Connection, job_id: str) -> Job:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job(self._require(row, job_id))

    def submit(self, kind: str, params: dict[str, Any], *, dedupe_key: str | None = None) -> Job:
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if dedupe_key is not None:
                row = connection.execute(
                    "SELECT * FROM jobs WHERE dedupe_key = ? AND state IN (?, ?)",
                    (dedupe_key, JobState.QUEUED.value, JobState.RUNNING.value),
                ).fetchone()
                if row is not None:
                    return self._job(row)
            while True:
                job_id = f"job_{uuid.uuid4().hex[:12]}"
                try:
                    connection.execute(
                        """INSERT INTO jobs
                        (id, kind, params, dedupe_key, state, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (job_id, kind, json.dumps(params, sort_keys=True), dedupe_key, JobState.QUEUED.value, now, now),
                    )
                except sqlite3.IntegrityError:
                    continue
                break
            self._event(connection, job_id, "submitted", {"kind": kind})
            return self._get_connection(connection, job_id)

    def get(self, job_id: str) -> Job:
        with self._connect() as connection:
            return self._get_connection(connection, job_id)

    def list(
        self,
        *,
        states: Iterable[JobState] | None = None,
        kind: str | None = None,
        limit: int = 100,
    ) -> list[Job]:
        clauses: list[str] = []
        values: list[str | int] = []
        if states is not None:
            state_values = [state.value for state in states]
            if not state_values:
                return []
            clauses.append("state IN (" + ", ".join("?" for _ in state_values) + ")")
            values.extend(state_values)
        if kind is not None:
            clauses.append("kind = ?")
            values.append(kind)
        values.append(max(0, limit))
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM jobs{where} ORDER BY rowid DESC LIMIT ?",
                values,  # noqa: S608
            ).fetchall()
            return [self._job(row) for row in rows]

    def claim_next(self, worker: str, kinds: Iterable[str] | None = None) -> Job | None:
        kind_values = list(kinds) if kinds is not None else []
        if kinds is not None and not kind_values:
            return None
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            clause = ""
            values: list[str] = [JobState.QUEUED.value]
            if kind_values:
                clause = " AND kind IN (" + ", ".join("?" for _ in kind_values) + ")"
                values.extend(kind_values)
            row = connection.execute(
                "SELECT id FROM jobs WHERE state = ?" + clause + " ORDER BY rowid ASC LIMIT 1", values
            ).fetchone()
            if row is None:
                return None
            job_id = str(row["id"])
            now = time.time()
            connection.execute(
                """UPDATE jobs SET state = ?, worker = ?, heartbeat_at = ?, attempts = attempts + 1,
                updated_at = ? WHERE id = ? AND state = ?""",
                (JobState.RUNNING.value, worker, now, now, job_id, JobState.QUEUED.value),
            )
            self._event(connection, job_id, "claimed", {"worker": worker})
            return self._get_connection(connection, job_id)

    def heartbeat(self, job_id: str, worker: str) -> None:
        now = time.time()
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE jobs SET heartbeat_at = ?, updated_at = ? WHERE id = ? AND state = ? AND worker = ?",
                (now, now, job_id, JobState.RUNNING.value, worker),
            )
            if cursor.rowcount != 1:
                self._get_connection(connection, job_id)
                raise InvalidTransition(f"cannot heartbeat job {job_id}")

    def progress(self, job_id: str, *, stage: str, progress: float, eta_s: float | None = None) -> None:
        now = time.time()
        bounded = min(1.0, max(0.0, progress))
        with self._connect() as connection:
            cursor = connection.execute(
                """UPDATE jobs SET stage = ?, progress = ?, eta_s = ?, updated_at = ?
                WHERE id = ? AND state = ?""",
                (stage, bounded, eta_s, now, job_id, JobState.RUNNING.value),
            )
            if cursor.rowcount != 1:
                self._get_connection(connection, job_id)
                raise InvalidTransition(f"cannot update progress for job {job_id}")
            self._event(connection, job_id, "progress", {"stage": stage, "progress": bounded, "eta_s": eta_s})

    def complete(self, job_id: str, result: dict[str, Any]) -> Job:
        return self._finish(job_id, JobState.DONE, result=result, error=None, event_type="done")

    def fail(self, job_id: str, error: str) -> Job:
        return self._finish(job_id, JobState.FAILED, result=None, error=error, event_type="failed")

    def _finish(
        self,
        job_id: str,
        state: JobState,
        *,
        result: dict[str, Any] | None,
        error: str | None,
        event_type: str,
    ) -> Job:
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = self._get_connection(connection, job_id)
            if job.state is not JobState.RUNNING:
                raise InvalidTransition(f"cannot mark {job_id} as {state.value} from {job.state.value}")
            if job.cancel_requested and state is not JobState.CANCELLED:
                raise InvalidTransition(f"cannot mark cancellation-requested job {job_id} as {state.value}")
            connection.execute(
                """UPDATE jobs SET state = ?, result = ?, error = ?, progress = ?, eta_s = NULL,
                updated_at = ? WHERE id = ?""",
                (state.value, _dumps(result), error, 1.0, now, job_id),
            )
            self._event(connection, job_id, event_type, {})
            return self._get_connection(connection, job_id)

    def cancel(self, job_id: str) -> Job:
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = self._get_connection(connection, job_id)
            if job.state is JobState.QUEUED:
                connection.execute(
                    "UPDATE jobs SET state = ?, updated_at = ? WHERE id = ?", (JobState.CANCELLED.value, now, job_id)
                )
                self._event(connection, job_id, "cancelled", {})
            elif job.state is JobState.RUNNING:
                connection.execute("UPDATE jobs SET cancel_requested = 1, updated_at = ? WHERE id = ?", (now, job_id))
                self._event(connection, job_id, "cancel_requested", {})
            return self._get_connection(connection, job_id)

    def finish_cancelled(self, job_id: str) -> Job:
        """Worker-side end of a cancellation: RUNNING (with cancel requested) -> CANCELLED."""
        return self._finish(job_id, JobState.CANCELLED, result=None, error=None, event_type="cancelled")

    def requeue_stale(self, *, older_than_s: float) -> list[str]:
        threshold = time.time() - older_than_s
        now = time.time()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                """SELECT id, cancel_requested FROM jobs WHERE state = ? AND (heartbeat_at IS NULL OR heartbeat_at < ?)
                ORDER BY rowid ASC""",
                (JobState.RUNNING.value, threshold),
            ).fetchall()
            ids: list[str] = []
            for row in rows:
                job_id = str(row["id"])
                if row["cancel_requested"]:
                    # The worker died after a cancel request: honour the cancel instead of resuming.
                    connection.execute(
                        "UPDATE jobs SET state = ?, worker = NULL, updated_at = ? WHERE id = ?",
                        (JobState.CANCELLED.value, now, job_id),
                    )
                    self._event(connection, job_id, "cancelled", {"reason": "stale"})
                    continue
                connection.execute(
                    """UPDATE jobs SET state = ?, worker = NULL, heartbeat_at = NULL,
                    updated_at = ? WHERE id = ?""",
                    (JobState.QUEUED.value, now, job_id),
                )
                self._event(connection, job_id, "requeued", {})
                ids.append(job_id)
            return ids

    def note(self, job_id: str, event_type: str, data: dict[str, Any] | None = None) -> None:
        """Record an informational event (e.g. held/resumed) without changing the job."""
        with self._connect() as connection:
            self._event(connection, job_id, event_type, data or {})

    def events(self, *, after: int = 0, limit: int = 500) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT seq, job_id, type, data, ts FROM job_events WHERE seq > ? ORDER BY seq ASC LIMIT ?",
                (after, max(0, limit)),
            ).fetchall()
            return [
                {
                    "seq": int(row["seq"]),
                    "job_id": str(row["job_id"]),
                    "type": str(row["type"]),
                    "data": json.loads(str(row["data"])),
                    "ts": float(row["ts"]),
                }
                for row in rows
            ]
