"""SQLite job tracking shared by the MCP server, CLI and WebGUI (data/jobs.db)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

Status = Literal["queued", "running", "done", "failed"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, status TEXT NOT NULL,
  created TEXT NOT NULL, updated TEXT NOT NULL, result TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS job_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL, ts TEXT NOT NULL, line TEXT NOT NULL);
"""


class Job(BaseModel):
    id: int
    kind: str
    status: Status
    created: str
    updated: str
    result: dict[str, Any] | None = None
    error: str | None = None


def _utcnow() -> datetime:
    return datetime.now(UTC)


class JobManager:
    def __init__(self, db_path: Path, now: Callable[[], datetime] = _utcnow) -> None:
        self.db_path, self.now = db_path, now
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _stamp(self) -> str:
        return self.now().isoformat()

    @staticmethod
    def _job(row: sqlite3.Row) -> Job:
        return Job(
            id=row["id"],
            kind=row["kind"],
            status=row["status"],
            created=row["created"],
            updated=row["updated"],
            result=json.loads(row["result"]) if row["result"] else None,
            error=row["error"],
        )

    def _set(self, job_id: int, status: Status, result: dict[str, Any] | None, error: str | None) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE jobs SET status=?, updated=?, result=?, error=? WHERE id=?",
                (status, self._stamp(), json.dumps(result) if result is not None else None, error, job_id),
            )

    def create(self, kind: str) -> Job:
        stamp = self._stamp()
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO jobs(kind,status,created,updated) VALUES (?,?,?,?)", (kind, "queued", stamp, stamp)
            )
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (cur.lastrowid,)).fetchone()
        return self._job(row)

    def start(self, job_id: int) -> None:
        self._set(job_id, "running", None, None)

    def finish(self, job_id: int, result: dict[str, Any]) -> None:
        self._set(job_id, "done", result, None)

    def fail(self, job_id: int, error: str) -> None:
        self._set(job_id, "failed", None, error)

    def get(self, job_id: int) -> Job | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return self._job(row) if row else None

    def recent(self, limit: int = 20) -> list[Job]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._job(r) for r in rows]

    def log(self, job_id: int, line: str) -> None:
        with self._conn() as conn:
            conn.execute("INSERT INTO job_logs(job_id,ts,line) VALUES (?,?,?)", (job_id, self._stamp(), line))

    def logs(self, job_id: int, after: int = 0) -> list[tuple[int, str]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, line FROM job_logs WHERE job_id=? AND id>? ORDER BY id", (job_id, after)
            ).fetchall()
        return [(r["id"], r["line"]) for r in rows]

    def run(self, kind: str, fn: Callable[[], dict[str, Any]]) -> Job:
        job = self.create(kind)
        self.start(job.id)
        try:
            self.finish(job.id, fn())
        except Exception as exc:
            self.log(job.id, f"ERROR {exc}")
            self.fail(job.id, str(exc))
        return self.get(job.id)  # type: ignore[return-value]
