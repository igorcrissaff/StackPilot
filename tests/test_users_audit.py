import re
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.dependencies import (
    get_audit_service,
    get_docker_service,
    get_task_service,
    get_user_service,
)
from app.main import app, login_rate_limiter
from app.services.audit_service import AuditService
from app.services.task_service import TaskService
from app.services.user_service import UserError, UserService


def _extract_csrf(html: str) -> str:
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert m
    return m.group(1)


def _login_client(username: str = "admin", password: str = "admin") -> TestClient:
    login_rate_limiter.clear()
    client = TestClient(app)
    token = _extract_csrf(client.get("/login").text)
    resp = client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": token},
    )
    assert resp.status_code == 200
    settings_resp = client.get("/settings")
    client.headers["X-CSRF-Token"] = _extract_csrf(settings_resp.text)
    return client


def test_user_service_create_auth_toggle_reset(tmp_path):
    svc = UserService(tmp_path / "panel.db")
    assert svc.ensure_admin("admin", "admin123") is True
    assert svc.ensure_admin("other", "other123") is False

    created = svc.create_user("maria", "SenhaForte99!", role="operator", created_by="admin")
    assert created.username == "maria"
    assert created.role == "operator"
    assert created.created_by == "admin"

    auth_ok = svc.authenticate("maria", "SenhaForte99!")
    assert auth_ok is not None
    assert auth_ok.last_login_at is not None
    assert svc.authenticate("maria", "errada") is None

    # Não pode duplicar
    with pytest.raises(UserError):
        svc.create_user("maria", "OutraSenha99!", role="viewer")

    # Não pode desativar a si próprio nem último admin
    admin_user = svc.get_by_username("admin")
    with pytest.raises(UserError):
        svc.toggle_active(admin_user.id, actor="admin")

    # Desativa maria -> não consegue mais autenticar
    toggled = svc.toggle_active(created.id, actor="admin")
    assert toggled.is_active is False
    assert svc.authenticate("maria", "SenhaForte99!") is None

    # Reset de senha
    svc.reset_password(created.id, "NovaSenha123!")
    svc.toggle_active(created.id, actor="admin")
    assert svc.authenticate("maria", "NovaSenha123!") is not None


def test_user_service_rejects_short_password_and_bad_username(tmp_path):
    svc = UserService(tmp_path / "panel.db")
    with pytest.raises(UserError):
        svc.create_user("ab", "SenhaForte99!")
    with pytest.raises(UserError):
        svc.create_user("joao", "12345")


def test_audit_service_records_and_filters(tmp_path):
    svc = AuditService(tmp_path / "panel.db")
    svc.record(category="access", action="login.success", actor="admin", ip_address="127.0.0.1")
    svc.record(category="activity", action="container.start", actor="maria", target="nginx", details="Iniciado")
    svc.record(category="security", action="user.create", actor="admin", target="maria")

    counts = svc.summary()
    assert counts["total"] == 3
    assert counts["access"] == 1
    assert counts["activity"] == 1
    assert counts["security"] == 1

    only_security = svc.list_logs(category="security")
    assert len(only_security) == 1
    assert only_security[0].action == "user.create"

    by_query = svc.list_logs(query="nginx")
    assert len(by_query) == 1
    assert by_query[0].actor == "maria"


def test_task_service_tracks_author(tmp_path):
    import asyncio

    svc = TaskService(tmp_path / "panel.db")
    svc.init_db()

    async def _run():
        record = svc.enqueue("Reiniciar web", lambda: None, author="maria")
        assert record.author == "maria"
        await asyncio.sleep(0.05)

    asyncio.run(_run())
    listed = svc.list_tasks()
    assert len(listed) == 1
    assert listed[0].author == "maria"


def test_users_and_audit_routes_end_to_end(tmp_path):
    db_path = tmp_path / "panel.db"
    user_svc = UserService(db_path)
    user_svc.ensure_admin("admin", "admin")
    audit_svc = AuditService(db_path)
    task_svc = TaskService(db_path)
    mock_docker = MagicMock()
    mock_docker.is_available.return_value = True
    mock_docker.list_containers.return_value = []

    app.dependency_overrides[get_user_service] = lambda: user_svc
    app.dependency_overrides[get_audit_service] = lambda: audit_svc
    app.dependency_overrides[get_task_service] = lambda: task_svc
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        client = _login_client("admin", "admin")

        # Cria usuário pelo painel
        r_create = client.post(
            "/users",
            data={"username": "carlos", "password": "Password123!", "role": "operator"},
        )
        assert r_create.status_code == 200
        assert "carlos" in r_create.text

        # Dispara ação de container -> grava autor e auditoria
        r_action = client.post("/containers/abc123/restart")
        assert r_action.status_code == 200
        tasks = task_svc.list_tasks()
        assert len(tasks) == 1
        assert tasks[0].author == "admin"

        # Consulta página de auditoria
        r_audit = client.get("/audit")
        assert r_audit.status_code == 200
        assert "login.success" in r_audit.text
        assert "user.create" in r_audit.text
        assert "container.restart" in r_audit.text

        # Novo usuário consegue logar e não acessa /users (403)
        carlos_client = _login_client("carlos", "Password123!")
        r_forbidden = carlos_client.get("/users")
        assert r_forbidden.status_code == 403
        assert carlos_client.get("/audit").status_code == 200
    finally:
        app.dependency_overrides.clear()
        login_rate_limiter.clear()
