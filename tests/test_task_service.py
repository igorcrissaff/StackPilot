import asyncio
import json
import sqlite3
from datetime import datetime, timezone

import pytest

from app.services.task_service import TaskRecord, TaskService, task_started_headers


def test_enqueue_sync_task_completes(tmp_path):
    async def _run():
        svc = TaskService(tmp_path / "stackpilot.db")
        svc.init_db()

        def work():
            return "ok"

        record = svc.enqueue("Pull da imagem nginx:latest", work)
        assert record.status == "running"

        await asyncio.sleep(0.05)

        tasks = svc.list_tasks()
        assert len(tasks) == 1
        assert tasks[0].title == "Pull da imagem nginx:latest"
        assert tasks[0].status == "completed"
        assert tasks[0].finished_at is not None

    asyncio.run(_run())


def test_enqueue_failing_task_marks_failed(tmp_path):
    async def _run():
        svc = TaskService(tmp_path / "stackpilot.db")
        svc.init_db()

        def failing_work():
            raise RuntimeError("boom")

        svc.enqueue("Remover imagem quebrada", failing_work)
        await asyncio.sleep(0.05)

        tasks = svc.list_tasks()
        assert len(tasks) == 1
        assert tasks[0].status == "failed"
        assert tasks[0].finished_at is not None

    asyncio.run(_run())


def test_mark_interrupted_tasks(tmp_path):
    db_path = tmp_path / "stackpilot.db"
    svc = TaskService(db_path)
    svc.init_db()

    now = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO tasks (id, title, status, created_at, finished_at) VALUES (?, ?, ?, ?, ?)",
            ("task-1", "Compose up", "running", now, None),
        )
        conn.commit()

    updated = svc.mark_interrupted_tasks()
    assert updated == 1

    tasks = svc.list_tasks()
    assert len(tasks) == 1
    assert tasks[0].status == "failed"
    assert tasks[0].finished_at is not None


def test_task_started_headers_builds_hx_trigger():
    record = TaskRecord(
        id="t1",
        title="Pull da imagem nginx:latest",
        status="running",
        created_at="2026-12-05T12:00:00+00:00",
    )
    headers = task_started_headers(record)
    payload = json.loads(headers["HX-Trigger"])
    assert payload == {
        "task-started": {
            "id": "t1",
            "title": "Pull da imagem nginx:latest",
            "status": "running",
        }
    }


def test_retry_failed_task_enqueues_new_task(tmp_path):
    async def _run():
        svc = TaskService(tmp_path / "stackpilot.db")
        svc.init_db()

        def failing_work():
            raise RuntimeError("boom")

        original = svc.enqueue("Remover imagem quebrada", failing_work)
        await asyncio.sleep(0.05)

        tasks = svc.list_tasks()
        assert tasks[0].status == "failed"
        assert tasks[0].retryable is True

        new_record = svc.retry(original.id)
        assert new_record is not None
        assert new_record.id != original.id
        assert new_record.title == "Remover imagem quebrada"
        assert new_record.status == "running"

        await asyncio.sleep(0.05)
        assert len(svc.list_tasks()) == 2

    asyncio.run(_run())


def test_completed_task_is_not_retryable(tmp_path):
    async def _run():
        svc = TaskService(tmp_path / "stackpilot.db")
        svc.init_db()

        record = svc.enqueue("Pull da imagem nginx:latest", lambda: "ok")
        await asyncio.sleep(0.05)

        tasks = svc.list_tasks()
        assert tasks[0].status == "completed"
        assert tasks[0].retryable is False
        assert svc.retry(record.id) is None

    asyncio.run(_run())


def test_retry_unknown_task_returns_none(tmp_path):
    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    assert svc.retry("missing") is None


def test_retry_running_task_returns_none(tmp_path):
    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    svc._insert_task(
        TaskRecord(
            id="t-run",
            title="Ação em andamento",
            status="running",
            created_at="2026-12-16T12:00:00+00:00",
        )
    )
    svc._retryable["t-run"] = ("Ação em andamento", lambda: None)

    assert svc.retry("t-run") is None
    assert len(svc.list_tasks()) == 1


def test_running_task_not_marked_retryable(tmp_path):
    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    svc._insert_task(
        TaskRecord(
            id="t-run",
            title="Ação em andamento",
            status="running",
            created_at="2026-12-16T12:00:00+00:00",
        )
    )
    svc._retryable["t-run"] = ("Ação em andamento", lambda: None)

    tasks = svc.list_tasks()
    assert tasks[0].retryable is False


def test_retry_persisted_failed_task_after_restart(tmp_path):
    async def _run():
        db_path = tmp_path / "stackpilot.db"
        svc = TaskService(db_path)
        svc.init_db()
        calls = []
        spec = {"type": "image.pull", "params": {"ref": "bad/image"}}

        def failing_work():
            calls.append("run")
            raise RuntimeError("boom")

        original = svc.enqueue("Pull da imagem bad/image", failing_work, action=spec)
        await asyncio.sleep(0.05)

        restarted = TaskService(db_path)
        restarted.init_db()
        tasks = restarted.list_tasks()
        assert tasks[0].status == "failed"
        assert tasks[0].retryable is True

        def resolve(received_spec):
            assert received_spec == spec

            def retried_work():
                calls.append("retry")

            return retried_work

        new_record = restarted.retry(original.id, resolve=resolve)
        assert new_record is not None
        assert new_record.id != original.id
        assert new_record.title == "Pull da imagem bad/image"

        await asyncio.sleep(0.05)
        assert calls == ["run", "retry"]
        assert len(restarted.list_tasks()) == 2
        assert restarted.list_tasks()[0].status == "completed"

    asyncio.run(_run())


def test_retry_failed_task_without_action_spec_is_not_retryable(tmp_path):
    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    svc._insert_task(
        TaskRecord(
            id="t-old",
            title="Falha antiga",
            status="failed",
            created_at="2026-12-16T12:00:00+00:00",
        )
    )

    tasks = svc.list_tasks()
    assert tasks[0].retryable is False
    assert svc.retry("t-old", resolve=lambda spec: lambda: None) is None
