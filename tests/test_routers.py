import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml
from fastapi.testclient import TestClient

from app.dependencies import (
    get_compose_service,
    get_docker_service,
    get_hub_cache,
    get_task_service,
)
from app.main import app
from app.services.compose_service import ComposeInfo
from app.services.docker_service import ContainerInfo, DockerUnavailableError
from app.services.task_service import TaskRecord


def _extract_csrf(html: str) -> str:
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert m
    return m.group(1)


def _authed_client():
    client = TestClient(app)
    login_token = _extract_csrf(client.get("/login").text)
    client.post(
        "/login",
        data={"username": "admin", "password": "admin", "csrf_token": login_token},
    )
    settings_resp = client.get("/settings")
    client.headers["X-CSRF-Token"] = _extract_csrf(settings_resp.text)
    return client


class _StubTaskService:
    def __init__(self):
        self.calls = []
        self.fns = []

    def enqueue(self, title, fn):
        self.calls.append(title)
        self.fns.append(fn)
        return TaskRecord(
            id="t-start",
            title=title,
            status="running",
            created_at="2026-12-05T12:00:00+00:00",
        )



def test_peer_favicon_is_served():
    resp = TestClient(app).get("/static/img/peer-favicon.png")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/png")


def test_legacy_svg_favicon_removed():
    resp = TestClient(app).get("/static/favicon.svg")
    assert resp.status_code == 404


def test_favicon_ico_is_served():
    resp = TestClient(app).get("/favicon.ico")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/")


def test_metrics_chart_asset_served():
    r = TestClient(app).get("/static/js/metrics_chart.js")
    assert r.status_code == 200
    assert "Chart" in r.text


def test_offline_static_assets_served():
    client = TestClient(app)
    for path in (
        "/static/js/tailwind.js",
        "/static/js/chart.min.js",
        "/static/js/htmx.min.js",
        "/static/js/alpine.min.js",
        "/static/js/alpine-components.js",
        "/static/js/app.js",
        "/static/css/app.css",
    ):
        r = client.get(path)
        assert r.status_code == 200


def test_dashboard_renders_containers_and_images_metric():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = [
        ContainerInfo(id="1234567890ab", short_id="1234567890ab", name="jellyfin", image="jellyfin/jellyfin:latest", status="running")
    ]
    mock_docker.list_images.return_value = []

    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/")
        assert resp.status_code == 200
        assert "Compose Stacks" in resp.text
        assert "Imagens" in resp.text
        assert 'id="containers-section"' not in resp.text
        assert "jellyfin" not in resp.text
        assert "Traefik Routes" not in resp.text
        assert 'href="/settings"' in resp.text
        assert 'href="/docker"' in resp.text
        assert 'href="/static/img/peer-favicon.png"' in resp.text
    finally:
        app.dependency_overrides.clear()


def test_container_action_enqueues_task_and_emits_header():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post("/containers/abc123/restart")
        assert resp.status_code == 200
        assert stub.calls == ["Reiniciar container abc123"]
        payload = json.loads(resp.headers["HX-Trigger"])
        assert payload["task-started"] == {
            "id": "t-start",
            "title": "Reiniciar container abc123",
            "status": "running",
        }
        stub.fns[0]()
        mock_docker.container_action.assert_called_once_with("abc123", "restart")
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "action,label",
    [
        ("start", "Iniciar"),
        ("stop", "Parar"),
        ("restart", "Reiniciar"),
        ("remove", "Remover"),
    ],
)
def test_container_action_titles(action, label):
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post(f"/containers/abcdef1234567890/{action}")
        assert resp.status_code == 200
        assert stub.calls == [f"{label} container abcdef123456"]
    finally:
        app.dependency_overrides.clear()


def test_container_action_invalid_does_not_enqueue():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post("/containers/abc123/fly")
        assert resp.status_code == 200
        assert stub.calls == []
        assert "Ação não suportada" in resp.text
        mock_docker.container_action.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_container_action_docker_unavailable_still_enqueues():
    mock_docker = MagicMock()
    mock_docker.list_containers.side_effect = DockerUnavailableError("daemon offline")
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post("/containers/abc123/start")
        assert resp.status_code == 200
        assert stub.calls == ["Iniciar container abc123"]
        assert "daemon offline" in resp.text
        assert "HX-Trigger" in resp.headers
    finally:
        app.dependency_overrides.clear()


def test_container_logs_returns_output():
    mock_docker = MagicMock()
    mock_docker.get_logs.return_value = "Server started"
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers/abc123/logs")
        assert resp.status_code == 200
        assert "Server started" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_get_container_compose():
    mock_compose = MagicMock()
    mock_compose.get_compose_info.return_value = ComposeInfo(
        container_id="c_123",
        container_name="my_web",
        stack_name="webstack",
        service_name="web",
        file_path=Path("/opt/stacks/webstack/compose.yaml"),
        compose_content="services:\n  web:\n    image: nginx:alpine\n",
        env_content="PORT=80\n",
        is_generated=False,
        exists_on_disk=True,
    )

    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        client = _authed_client()
        resp = client.get("/containers/c_123/compose")
        assert resp.status_code == 200
        assert "webstack" in resp.text
        assert "image: nginx:alpine" in resp.text
        assert "PORT=80" in resp.text
        assert "Salvar" in resp.text
        assert "Salvar &amp; Aplicar" in resp.text or "Salvar & Aplicar" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_save_container_compose():
    mock_compose = MagicMock()
    mock_compose.save_compose_file.return_value = Path("/opt/stacks/webstack/compose.yaml")
    mock_compose.get_compose_info.return_value = ComposeInfo(
        container_id="c_123",
        container_name="my_web",
        stack_name="webstack",
        service_name="web",
        file_path=Path("/opt/stacks/webstack/compose.yaml"),
        compose_content="services:\n  web:\n    image: nginx:alpine\n",
        env_content=None,
        is_generated=False,
        exists_on_disk=True,
    )

    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        client = _authed_client()
        resp = client.post(
            "/containers/c_123/compose",
            data={
                "compose_content": "services:\n  web:\n    image: nginx:alpine\n",
                "env_content": "",
                "action": "save",
            },
        )
        assert resp.status_code == 200
        assert "Arquivo salvo com sucesso" in resp.text
        mock_compose.save_compose_file.assert_called_once()
    finally:
        app.dependency_overrides.clear()


def test_deploy_container_compose_enqueues_task():
    mock_compose = MagicMock()
    mock_compose.deploy_compose.return_value = (True, "Container webstack-web-1 Started")
    stub = _StubTaskService()
    content = "services:\n  web:\n    image: nginx:alpine\n"
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post(
            "/containers/c_123/compose",
            data={"compose_content": content, "env_content": "", "action": "deploy"},
        )
        assert resp.status_code == 200
        assert "Implantação iniciada em segundo plano." in resp.text
        assert "image: nginx:alpine" in resp.text
        assert stub.calls == ["Implantar stack do container c_123"]
        payload = json.loads(resp.headers["HX-Trigger"])
        assert payload["task-started"]["id"] == "t-start"
        mock_compose.deploy_compose.assert_not_called()
        stub.fns[0]()
        mock_compose.deploy_compose.assert_called_once()
    finally:
        app.dependency_overrides.clear()


def test_deploy_failure_raises_so_task_marks_failed():
    mock_compose = MagicMock()
    mock_compose.deploy_compose.return_value = (False, "compose up falhou")
    stub = _StubTaskService()
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post(
            "/containers/c_123/compose",
            data={
                "compose_content": "services:\n  web:\n    image: nginx:alpine\n",
                "env_content": "",
                "action": "deploy",
            },
        )
        assert resp.status_code == 200
        with pytest.raises(RuntimeError, match="compose up falhou"):
            stub.fns[0]()
    finally:
        app.dependency_overrides.clear()


def test_save_container_compose_invalid_yaml_returns_error():
    mock_compose = MagicMock()
    mock_compose.save_compose_file.side_effect = ValueError("Erro de sintaxe no YAML (linha 2)")
    mock_compose.get_compose_info.return_value = ComposeInfo(
        container_id="c_123",
        container_name="my_web",
        stack_name="webstack",
        service_name="web",
        file_path=Path("/opt/stacks/webstack/compose.yaml"),
        compose_content="bad: yaml: [",
        env_content=None,
        is_generated=False,
        exists_on_disk=True,
    )

    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        client = _authed_client()
        resp = client.post(
            "/containers/c_123/compose",
            data={
                "compose_content": "bad: yaml: [",
                "env_content": "",
                "action": "save",
            },
        )
        assert resp.status_code == 200
        assert "Erro de sintaxe no YAML" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_task_notifications_dispatch_finished_event():
    js = Path("app/static/js/alpine-components.js").read_text(encoding="utf-8")
    assert 'CustomEvent("task-finished"' in js
    assert "prev === undefined" in js


def test_lists_refresh_on_task_finished():
    mock_docker = MagicMock()
    mock_docker.list_images.return_value = []
    mock_docker.list_containers.return_value = []
    mock_cache = MagicMock()
    mock_cache.list_used_images.return_value = []
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_hub_cache] = lambda: mock_cache
    try:
        client = _authed_client()
        containers_page = client.get("/containers")
        assert containers_page.status_code == 200
        assert 'hx-trigger="task-finished from:window"' in containers_page.text
        assert 'hx-sync="this:replace"' in containers_page.text
        docker = client.get("/docker")
        assert docker.status_code == 200
        assert 'hx-get="/containers/list"' in docker.text
        assert docker.text.count('hx-trigger="task-finished from:window"') >= 2
    finally:
        app.dependency_overrides.clear()


def test_container_action_works_with_real_task_service(tmp_path):
    from app.services.task_service import TaskService

    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    svc = TaskService(tmp_path / "stackpilot.db")
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: svc
    try:
        resp = _authed_client().post("/containers/abc123/start")
        assert resp.status_code == 200
        tasks = svc.list_tasks()
        assert len(tasks) == 1
        assert tasks[0].title == "Iniciar container abc123"
    finally:
        app.dependency_overrides.clear()


def test_deploy_works_with_real_task_service(tmp_path):
    from app.services.task_service import TaskService

    mock_compose = MagicMock()
    mock_compose.deploy_compose.return_value = (True, "ok")
    svc = TaskService(tmp_path / "stackpilot.db")
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    app.dependency_overrides[get_task_service] = lambda: svc
    try:
        resp = _authed_client().post(
            "/containers/c_123/compose",
            data={
                "compose_content": "services:\n  web:\n    image: nginx:alpine\n",
                "env_content": "",
                "action": "deploy",
            },
        )
        assert resp.status_code == 200
        tasks = svc.list_tasks()
        assert len(tasks) == 1
        assert tasks[0].title == "Implantar stack do container c_123"
    finally:
        app.dependency_overrides.clear()


def test_containers_page_renders_list():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = [
        ContainerInfo(id="1234567890ab", short_id="1234567890ab", name="web", image="nginx:latest", status="running", stack="site")
    ]
    mock_docker.is_available.return_value = True
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers")
        assert resp.status_code == 200
        assert 'id="containers-section"' in resp.text
        assert 'hx-get="/containers/list"' in resp.text
        assert "web" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_containers_list_partial_has_no_page_shell():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = [
        ContainerInfo(id="1234567890ab", short_id="1234567890ab", name="web", image="nginx:latest", status="running")
    ]
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers/list")
        assert resp.status_code == 200
        assert "web" in resp.text
        assert "<aside" not in resp.text
    finally:
        app.dependency_overrides.clear()


def test_containers_page_handles_docker_unavailable():
    mock_docker = MagicMock()
    mock_docker.list_containers.side_effect = DockerUnavailableError("daemon offline")
    mock_docker.is_available.return_value = False
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers")
        assert resp.status_code == 200
        assert "<aside" in resp.text
        assert "daemon offline" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_containers_pages_require_auth():
    client = TestClient(app)
    for path in ("/containers", "/containers/list"):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 303
        assert resp.headers["location"] == "/login"


def test_get_container_compose_renders_yaml_editor_only():
    mock_compose = MagicMock()
    mock_compose.get_compose_info.return_value = ComposeInfo(
        container_id="c_123",
        container_name="my_web",
        stack_name="webstack",
        service_name="web",
        file_path=Path("/opt/stacks/webstack/compose.yaml"),
        compose_content="services:\n  web:\n    image: nginx:alpine\n",
        env_content="PORT=80\n",
        is_generated=False,
        exists_on_disk=True,
    )
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        resp = _authed_client().get("/containers/c_123/compose")
        assert resp.status_code == 200
        assert "YAML" in resp.text and ".env" in resp.text
        assert "Simples" not in resp.text
        assert 'name="compose_content"' in resp.text
        assert "image: nginx:alpine" in resp.text
        assert "PORT=80" in resp.text
    finally:
        app.dependency_overrides.clear()
