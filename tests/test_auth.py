import re
from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from app.main import app, login_rate_limiter
from app.dependencies import get_docker_service


def _extract_csrf(html: str) -> str:
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert m, "csrf-token meta tag missing"
    return m.group(1)


def test_unauthenticated_redirects_to_login():
    client = TestClient(app)
    resp = client.get("/", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


def test_login_invalid_credentials():
    login_rate_limiter.clear()
    client = TestClient(app)
    token = _extract_csrf(client.get("/login").text)
    resp = client.post(
        "/login",
        data={"username": "admin", "password": "wrong", "csrf_token": token},
    )
    assert resp.status_code == 401
    login_rate_limiter.clear()


def test_login_valid_credentials_and_logout():
    login_rate_limiter.clear()
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    mock_docker.list_images.return_value = []

    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        client = TestClient(app)
        token = _extract_csrf(client.get("/login").text)
        resp = client.post(
            "/login",
            data={"username": "admin", "password": "admin", "csrf_token": token},
            follow_redirects=False,
        )
        assert resp.status_code == 303
        assert resp.headers["location"] == "/"

        resp_dash = client.get("/")
        assert resp_dash.status_code == 200
        assert "Peer" in resp_dash.text

        dash_token = _extract_csrf(resp_dash.text)
        resp_logout = client.post(
            "/logout",
            data={"csrf_token": dash_token},
            follow_redirects=False,
        )
        assert resp_logout.status_code == 303
        assert resp_logout.headers["location"] == "/login"
    finally:
        app.dependency_overrides.clear()
