import asyncio
import inspect
import json
import logging
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

@dataclass
class TaskRecord:
    id: str
    title: str
    status: str
    created_at: str
    finished_at: str | None = None
    retryable: bool = False
    author: str = "system"


def task_started_headers(record: TaskRecord) -> dict[str, str]:
    return {
        "HX-Trigger": json.dumps(
            {
                "task-started": {
                    "id": record.id,
                    "title": record.title,
                    "status": record.status,
                }
            }
        )
    }


def enqueue_with_author(
    task_svc: Any,
    title: str,
    fn: Callable[[], Any],
    author: str = "system",
) -> TaskRecord:
    try:
        return task_svc.enqueue(title, fn, author=author)
    except TypeError:
        return task_svc.enqueue(title, fn)


class TaskService:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._background_tasks: set[asyncio.Task[Any]] = set()
        self._retryable: dict[str, tuple[str, Callable[[], Any]]] = {}

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    finished_at TEXT,
                    author TEXT NOT NULL DEFAULT 'system'
                )
                """
            )
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
            if "author" not in cols:
                conn.execute("ALTER TABLE tasks ADD COLUMN author TEXT NOT NULL DEFAULT 'system'")
            conn.commit()

    def mark_interrupted_tasks(self) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE tasks SET status = 'failed', finished_at = ? WHERE status = 'running'",
                (now,),
            )
            conn.commit()
            return cursor.rowcount

    def _insert_task(self, record: TaskRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO tasks (id, title, status, created_at, finished_at, author) VALUES (?, ?, ?, ?, ?, ?)",
                (record.id, record.title, record.status, record.created_at, record.finished_at, record.author),
            )
            conn.commit()

    def _update_status(self, task_id: str, status: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE tasks SET status = ?, finished_at = ? WHERE id = ?",
                (status, now, task_id),
            )
            conn.commit()

    def enqueue(self, title: str, fn: Callable[[], Any], author: str = "system") -> TaskRecord:
        self.init_db()
        clean_author = (author or "system").strip() or "system"
        record = TaskRecord(
            id=str(uuid.uuid4()),
            title=title,
            status="running",
            created_at=datetime.now(timezone.utc).isoformat(),
            finished_at=None,
            author=clean_author,
        )
        self._insert_task(record)
        self._retryable[record.id] = (title, fn)

        async def _runner() -> None:
            try:
                if inspect.iscoroutinefunction(fn):
                    await fn()
                else:
                    result = await asyncio.to_thread(fn)
                    if inspect.isawaitable(result):
                        await result
                self._retryable.pop(record.id, None)
                self._update_status(record.id, "completed")
            except Exception:
                logger.exception("Background task %s (%s) failed", record.id, title)
                self._update_status(record.id, "failed")

        task = asyncio.create_task(_runner())
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return record

    def retry(self, task_id: str, author: str = "system") -> TaskRecord | None:
        entry = self._retryable.get(task_id)
        if entry is None or self._task_status(task_id) != "failed":
            return None
        self._retryable.pop(task_id, None)
        title, fn = entry
        return self.enqueue(title, fn, author=author)

    def _task_status(self, task_id: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        return row["status"] if row else None

    def list_tasks(self, limit: int = 50) -> list[TaskRecord]:
        self.init_db()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, status, created_at, finished_at, author FROM tasks ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            TaskRecord(
                id=row["id"],
                title=row["title"],
                status=row["status"],
                created_at=row["created_at"],
                finished_at=row["finished_at"],
                retryable=row["status"] == "failed" and row["id"] in self._retryable,
                author=str(row["author"] or "system"),
            )
            for row in rows
        ]
