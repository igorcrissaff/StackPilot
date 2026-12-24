import re
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.dependencies import get_docker_service
from app.main import app


def _client():
    c = TestClient(app)
    html = c.get("/login").text
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    c.post("/login", data={"username": "admin", "password": "admin", "csrf_token": m.group(1)})
    return c


def test_status_online_patches_source():
    mock = MagicMock()
    mock.is_available.return_value = True
    app.dependency_overrides[get_docker_service] = lambda: mock
    try:
        r = _client().get("/docker/status")
        assert r.status_code == 200
        assert 'id="docker-status-source"' in r.text
        assert 'hx-get="/docker/status"' in r.text
        assert "setDockerOnline(true)" in r.text
        assert '"online": true' in r.headers["hx-trigger"]
    finally:
        app.dependency_overrides.clear()


def test_status_settings_context_patches_card():
    mock = MagicMock()
    mock.is_available.return_value = False
    app.dependency_overrides[get_docker_service] = lambda: mock
    try:
        r = _client().get("/docker/status?context=settings")
        assert r.status_code == 200
        assert 'id="docker-settings"' in r.text
        assert "Docker parado" in r.text
    finally:
        app.dependency_overrides.clear()


def test_dashboard_exposes_docker_signal():
    mock = MagicMock()
    mock.is_available.return_value = True
    mock.list_containers.return_value = []
    mock.list_images.return_value = []
    app.dependency_overrides[get_docker_service] = lambda: mock
    try:
        r = _client().get("/")
        assert r.status_code == 200
        assert "panelShell(true)" in r.text
        assert "dockerOnline" in r.text
    finally:
        app.dependency_overrides.clear()


def test_panel_uses_reactive_status():
    mock = MagicMock()
    mock.is_available.return_value = False
    mock.list_containers.return_value = []
    mock.list_images.return_value = []
    app.dependency_overrides[get_docker_service] = lambda: mock
    try:
        r = _client().get("/")
        assert r.status_code == 200
        assert "docker-status-source" in r.text
        assert 'x-show="dockerOnline"' in r.text
        assert 'x-show="!dockerOnline"' in r.text
    finally:
        app.dependency_overrides.clear()


def test_docker_settings_card_polls_status():
    mock = MagicMock()
    mock.is_available.return_value = True
    app.dependency_overrides[get_docker_service] = lambda: mock
    try:
        r = _client().get("/settings")
        assert r.status_code == 200
        assert "/docker/status?context=settings" in r.text
        assert 'hx-post="/settings/docker/start"' in r.text
    finally:
        app.dependency_overrides.clear()
