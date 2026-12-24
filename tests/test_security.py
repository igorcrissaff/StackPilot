import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password, verify_credentials
from app.dependencies import get_docker_service, get_hub_cache
from app.main import app, login_rate_limiter
from app.services.compose_service import ComposeService
from app.services.docker_service import DockerService
from app.services.hub_cache import HubCache


def _extract_csrf(html: str) -> str:
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert m
    return m.group(1)


def _authed_client() -> TestClient:
    login_rate_limiter.clear()
    c = TestClient(app)
    token = _extract_csrf(c.get("/login").text)
    resp = c.post(
        "/login",
        data={"username": "admin", "password": "admin", "csrf_token": token},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    settings_page = c.get("/settings")
    c.headers["X-CSRF-Token"] = _extract_csrf(settings_page.text)
    return c


def test_toast_harness_removed():
    resp = TestClient(app).get("/static/_toast_harness.html")
    assert resp.status_code == 404


def test_security_headers_present():
    resp = TestClient(app).get("/login")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "same-origin"
    assert "frame-ancestors 'none'" in resp.headers["content-security-policy"]
    assert "default-src 'self'" in resp.headers["content-security-policy"]


def test_csrf_rejects_missing_token_on_login_and_actions():
    client = TestClient(app)
    resp_login = client.post("/login", data={"username": "admin", "password": "admin"})
    assert resp_login.status_code == 403

    authed = _authed_client()
    del authed.headers["X-CSRF-Token"]
    resp_action = authed.post("/containers/abc123/restart")
    assert resp_action.status_code == 403


def test_csrf_rejects_cross_origin_request():
    authed = _authed_client()
    resp = authed.post(
        "/containers/abc123/restart",
        headers={"Origin": "https://evil.example"},
    )
    assert resp.status_code == 403


def test_login_rate_limiter_blocks_after_max_attempts():
    login_rate_limiter.clear()
    client = TestClient(app)
    token = _extract_csrf(client.get("/login").text)
    for _ in range(5):
        r = client.post(
            "/login",
            data={"username": "admin", "password": "wrong", "csrf_token": token},
        )
        assert r.status_code == 401

    blocked = client.post(
        "/login",
        data={"username": "admin", "password": "admin", "csrf_token": token},
    )
    assert blocked.status_code == 429
    login_rate_limiter.clear()


def test_pbkdf2_password_hashing_and_verification():
    hashed = hash_password("S3cur3!Pass")
    assert hashed.startswith("pbkdf2_sha256$")
    assert verify_credentials("admin", "S3cur3!Pass", "admin", hashed) is True
    assert verify_credentials("admin", "wrong", "admin", hashed) is False


def test_compose_ignores_external_label_paths_and_sanitizes_stack_name(tmp_path):
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    secret_file = outside_dir / "compose.yaml"
    secret_file.write_text("services:\n  secret:\n    image: alpine\n", encoding="utf-8")

    stacks_dir = tmp_path / "stacks"
    stacks_dir.mkdir()

    container = MagicMock()
    container.id = "c1"
    container.name = "evil"
    container.image.tags = ["nginx:alpine"]
    container.labels = {
        "com.docker.compose.project": "../../outside",
        "com.docker.compose.service": "web",
        "com.docker.compose.project.config_files": str(secret_file),
        "com.docker.compose.project.working_dir": str(outside_dir),
    }
    container.attrs = {"Config": {"Image": "nginx:alpine"}, "HostConfig": {}, "NetworkSettings": {}}

    docker_svc = MagicMock(spec=DockerService)
    docker_svc.get_container.return_value = container
    svc = ComposeService(docker_service=docker_svc, stacks_dir=stacks_dir)

    info = svc.get_compose_info("c1")
    assert info.exists_on_disk is False
    assert stacks_dir.resolve() in info.file_path.resolve().parents


def test_compose_save_rejects_path_outside_stacks_dir(tmp_path):
    stacks_dir = tmp_path / "stacks"
    stacks_dir.mkdir()
    outside_target = tmp_path / "evil" / "compose.yaml"

    svc = ComposeService(docker_service=MagicMock(), stacks_dir=stacks_dir)
    with pytest.raises(ValueError, match="fora do diretório permitido"):
        svc.save_compose_file(
            "c1",
            compose_content="services:\n  web:\n    image: nginx:alpine\n",
            custom_path=outside_target,
        )
    assert not outside_target.exists()


@pytest.mark.parametrize(
    "compose_yaml",
    [
        "services:\n  app:\n    image: alpine\n    privileged: true\n",
        "services:\n  app:\n    image: alpine\n    pid: host\n",
        "services:\n  app:\n    image: alpine\n    cap_add:\n      - ALL\n",
        "services:\n  app:\n    image: alpine\n    volumes:\n      - /var/run/docker.sock:/var/run/docker.sock\n",
        "services:\n  app:\n    image: alpine\n    volumes:\n      - /etc/passwd:/host_passwd\n",
    ],
)
def test_compose_blocks_dangerous_directives(tmp_path, compose_yaml):
    svc = ComposeService(docker_service=MagicMock(), stacks_dir=tmp_path)
    valid, err, _ = svc.validate_compose_yaml(compose_yaml)
    assert valid is False
    assert err is not None


def test_hub_cache_rejects_unlisted_table(tmp_path):
    cache = HubCache(tmp_path / "hub.db")
    with pytest.raises(ValueError, match="Unsupported cache table"):
        cache._get_cached("users", "id", "1", 60)


def test_docker_start_daemon_rejects_arbitrary_command(monkeypatch):
    from types import SimpleNamespace
    import app.services.docker_service as mod

    svc = DockerService(client=MagicMock())
    monkeypatch.setattr(svc, "is_available", lambda: False)
    monkeypatch.setattr(mod.os.path, "exists", lambda _p: False)
    monkeypatch.setattr(mod.time, "sleep", lambda *_: None)

    ran_cmds = []

    def fake_run(cmd, **kwargs):
        ran_cmds.append(cmd)
        return SimpleNamespace(returncode=1, stdout="", stderr="denied")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)

    ok, msg = svc.start_daemon(custom_cmd="rm -rf /tmp/test", allow_arbitrary_cmd=False)
    assert ok is False
    assert "rejeitado pela política de segurança" in msg
    assert not any("rm" in c for c in ran_cmds)


def test_container_id_validation_rejects_invalid_characters():
    authed = _authed_client()
    resp = authed.get("/containers/bad;id/logs")
    assert resp.status_code == 400


def test_image_list_uses_dataset_attribute_not_inline_js():
    mock_docker = MagicMock()
    img = MagicMock()
    img.id = "sha256:abc"
    img.short_id = "abc"
    img.tags = ["repo/app:v1"]
    img.size = 10
    img.created = "2026-01-01"
    from app.services.docker_service import ImageInfo

    mock_docker.list_images.return_value = [
        ImageInfo(id="sha256:abc", short_id="abc", tags=["repo/app:v1"], size=10, created="2026-01-01")
    ]
    mock_cache = MagicMock()
    mock_cache.list_used_images.return_value = []
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_hub_cache] = lambda: mock_cache
    try:
        r = _authed_client().get("/docker/images")
        assert r.status_code == 200
        assert 'data-image-ref="repo/app:v1"' in r.text
        assert "ask('repo/app:v1')" not in r.text
    finally:
        app.dependency_overrides.clear()
