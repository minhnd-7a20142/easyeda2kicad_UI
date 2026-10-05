from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from contextlib import contextmanager
import queue
import sqlite3
import threading
from pathlib import Path
from typing import Callable


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class ImportRequest:
    lcsc: str
    duplicate_mode: str
    include_3d: bool


class JobStore:
    def __init__(self, database: Path) -> None:
        self.database = database
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lcsc TEXT NOT NULL,
                    duplicate_mode TEXT NOT NULL,
                    include_3d INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT NOT NULL DEFAULT '',
                    commit_sha TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def create(self, request: ImportRequest) -> int:
        now = _now()
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO jobs
                    (lcsc, duplicate_mode, include_3d, status, created_at, updated_at)
                VALUES (?, ?, ?, 'queued', ?, ?)
                """,
                (request.lcsc, request.duplicate_mode, int(request.include_3d), now, now),
            )
            return int(cursor.lastrowid)

    def update(self, job_id: int, status: str, message: str = "", commit_sha: str = "") -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE jobs SET status = ?, message = ?, commit_sha = ?, updated_at = ? WHERE id = ?""",
                (status, message[:2000], commit_sha, _now(), job_id),
            )

    def recent(self, limit: int = 30) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (max(1, min(limit, 100)),)
            ).fetchall()
        return [dict(row) for row in rows]

    def pending(self) -> list[tuple[int, ImportRequest]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM jobs WHERE status IN ('queued', 'running') ORDER BY id"
            ).fetchall()
        return [
            (
                int(row["id"]),
                ImportRequest(
                    lcsc=row["lcsc"],
                    duplicate_mode=row["duplicate_mode"],
                    include_3d=bool(row["include_3d"]),
                ),
            )
            for row in rows
        ]


class JobRunner:
    def __init__(self, store: JobStore, handler: Callable[[ImportRequest], tuple[str, str]]) -> None:
        self.store = store
        self.handler = handler
        self.queue: queue.Queue[tuple[int, ImportRequest]] = queue.Queue()
        self.thread = threading.Thread(target=self._run, name="easyeda-import-worker", daemon=True)

    def start(self) -> None:
        if self.thread.is_alive():
            return
        self.thread.start()
        for item in self.store.pending():
            self.queue.put(item)

    def submit(self, request: ImportRequest) -> int:
        job_id = self.store.create(request)
        self.queue.put((job_id, request))
        return job_id

    def _run(self) -> None:
        while True:
            job_id, request = self.queue.get()
            try:
                self.store.update(job_id, "running", "Đang cập nhật thư viện")
                message, commit_sha = self.handler(request)
                self.store.update(job_id, "completed", message, commit_sha)
            except Exception as exc:  # Worker must remain alive after a failed job.
                self.store.update(job_id, "failed", str(exc))
            finally:
                self.queue.task_done()
