import pytest
from fastapi.testclient import TestClient

from app.auth import require_auth
from app.main import app


@pytest.fixture
def auth_client():
    app.dependency_overrides[require_auth] = lambda: "admin"
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_tasks_page_requires_auth():
    client = TestClient(app)
    resp = client.get("/tasks", follow_redirects=False)
    assert resp.status_code in (302, 303, 401)


def test_tasks_page_renders(auth_client):
    resp = auth_client.get("/tasks")
    assert resp.status_code == 200
    assert "Tarefas" in resp.text


def test_tasks_list_partial_renders_tasks(auth_client, tmp_path):
    from app.services.task_service import TaskService

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    svc._insert_task(
        __import__("app.services.task_service", fromlist=["TaskRecord"]).TaskRecord(
            id="t1",
            title="Pull da imagem nginx:latest",
            status="running",
            created_at="2026-11-20T12:00:00+00:00",
        )
    )
    app.state.task_service = svc

    resp = auth_client.get("/tasks/list")
    assert resp.status_code == 200
    assert "Pull da imagem nginx:latest" in resp.text
    assert "Em andamento" in resp.text


def test_tasks_state_requires_auth():
    client = TestClient(app)
    resp = client.get("/tasks/state", follow_redirects=False)
    assert resp.status_code in (302, 303, 401)


def test_tasks_state_returns_json(auth_client, tmp_path):
    from app.services.task_service import TaskService, TaskRecord

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    svc._insert_task(
        TaskRecord(
            id="t1",
            title="Pull da imagem nginx:latest",
            status="running",
            created_at="2026-12-04T12:00:00+00:00",
        )
    )
    app.state.task_service = svc

    resp = auth_client.get("/tasks/state")
    assert resp.status_code == 200
    data = resp.json()
    assert data["tasks"][0]["id"] == "t1"
    assert data["tasks"][0]["title"] == "Pull da imagem nginx:latest"
    assert data["tasks"][0]["status"] == "running"


def test_panel_shell_renders_toast_container(auth_client):
    resp = auth_client.get("/tasks")
    assert resp.status_code == 200
    assert 'data-testid="task-toasts"' in resp.text
    assert "taskNotifications" in resp.text


def _retryable_failed_task(svc, task_id="t-old", title="Remover imagem quebrada"):
    from app.services.task_service import TaskRecord

    svc._insert_task(
        TaskRecord(
            id=task_id,
            title=title,
            status="failed",
            created_at="2026-12-16T12:00:00+00:00",
        )
    )
    svc._retryable[task_id] = (title, lambda: None)


def test_retry_failed_task_enqueues_new_task(auth_client, tmp_path):
    import json

    from app.auth import require_csrf
    from app.services.task_service import TaskService

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    _retryable_failed_task(svc)
    app.state.task_service = svc
    app.dependency_overrides[require_csrf] = lambda: None

    resp = auth_client.post("/tasks/t-old/retry")

    assert resp.status_code == 200
    assert "Tentar novamente" not in resp.text
    payload = json.loads(resp.headers["HX-Trigger"])
    assert payload["task-started"]["title"] == "Remover imagem quebrada"
    assert len(svc.list_tasks()) == 2


def test_retry_unknown_task_returns_current_list(auth_client, tmp_path):
    from app.auth import require_csrf
    from app.services.task_service import TaskService

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    app.state.task_service = svc
    app.dependency_overrides[require_csrf] = lambda: None

    resp = auth_client.post("/tasks/missing/retry")

    assert resp.status_code == 200
    assert "HX-Trigger" not in resp.headers


def test_retry_requires_csrf(auth_client, tmp_path):
    from app.services.task_service import TaskService

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    _retryable_failed_task(svc)
    app.state.task_service = svc

    resp = auth_client.post("/tasks/t-old/retry")

    assert resp.status_code == 403


def test_task_list_shows_retry_button_only_for_retryable_failed(auth_client, tmp_path):
    from app.services.task_service import TaskService, TaskRecord

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    _retryable_failed_task(svc, task_id="t-retry")
    svc._insert_task(
        TaskRecord(
            id="t-stale",
            title="Falha antiga",
            status="failed",
            created_at="2026-12-15T12:00:00+00:00",
        )
    )
    app.state.task_service = svc

    resp = auth_client.get("/tasks/list")

    assert resp.status_code == 200
    assert resp.text.count("Tentar novamente") == 1
    assert 'hx-post="/tasks/t-retry/retry"' in resp.text


def test_retry_persisted_failed_task_uses_docker_action(auth_client, tmp_path):
    import asyncio
    import json

    from app.auth import require_csrf
    from app.dependencies import get_docker_service
    from app.services.task_service import TaskService

    class _FailingDocker:
        def pull_image(self, ref):
            raise RuntimeError(f"falha ao baixar {ref}")

    async def _seed():
        svc = TaskService(tmp_path / "stackpilot.db")
        svc.init_db()
        spec = {"type": "image.pull", "params": {"ref": "bad/image"}}
        record = svc.enqueue(
            "Pull da imagem bad/image",
            lambda: _FailingDocker().pull_image("bad/image"),
            action=spec,
        )
        await asyncio.sleep(0.05)
        return svc, record

    svc, original = asyncio.run(_seed())

    restarted = TaskService(tmp_path / "stackpilot.db")
    restarted.init_db()
    app.state.task_service = restarted
    app.dependency_overrides[require_csrf] = lambda: None
    app.dependency_overrides[get_docker_service] = lambda: _FailingDocker()

    resp = auth_client.post(f"/tasks/{original.id}/retry")

    assert resp.status_code == 200
    payload = json.loads(resp.headers["HX-Trigger"])
    assert payload["task-started"]["title"] == "Pull da imagem bad/image"
    assert len(restarted.list_tasks()) == 2
