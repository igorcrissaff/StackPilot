from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse

from app.auth import require_admin, require_auth, require_csrf
from app.dependencies import (
    get_audit_service,
    get_docker_service,
    get_user_service,
    templates,
)
from app.services.audit_service import AuditService
from app.services.docker_service import DockerService
from app.services.user_service import ALLOWED_ROLES, UserError, UserService

router = APIRouter(tags=["security"], dependencies=[Depends(require_csrf)])


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@router.get("/users", response_class=HTMLResponse)
def users_page(
    request: Request,
    user: str = Depends(require_admin),
    user_svc: UserService = Depends(get_user_service),
    docker_svc: DockerService = Depends(get_docker_service),
):
    users = user_svc.list_users()
    return templates.TemplateResponse(
        request,
        "users.html",
        {
            "user": user,
            "users": users,
            "roles": ALLOWED_ROLES,
            "docker_online": bool(docker_svc.is_available()),
        },
    )


@router.get("/users/list", response_class=HTMLResponse)
def users_list_partial(
    request: Request,
    user: str = Depends(require_admin),
    user_svc: UserService = Depends(get_user_service),
):
    return templates.TemplateResponse(
        request,
        "partials/user_list.html",
        {"user": user, "users": user_svc.list_users()},
    )


@router.post("/users", response_class=HTMLResponse)
def create_user(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form("operator"),
    user: str = Depends(require_admin),
    user_svc: UserService = Depends(get_user_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    error = None
    message = None
    ip = _client_ip(request)
    try:
        created = user_svc.create_user(
            username=username,
            password=password,
            role=role,
            created_by=user,
        )
        message = f"Usuário '{created.username}' registrado com perfil '{created.role}'."
        audit_svc.record(
            category="security",
            action="user.create",
            actor=user,
            target=created.username,
            status="success",
            ip_address=ip,
            details=f"Perfil atribuído: {created.role}",
        )
    except UserError as exc:
        error = str(exc)
        audit_svc.record(
            category="security",
            action="user.create",
            actor=user,
            target=username.strip(),
            status="failed",
            ip_address=ip,
            details=error,
        )

    return templates.TemplateResponse(
        request,
        "partials/user_list.html",
        {
            "user": user,
            "users": user_svc.list_users(),
            "message": message,
            "error": error,
        },
    )


@router.post("/users/{user_id}/toggle", response_class=HTMLResponse)
def toggle_user(
    request: Request,
    user_id: int,
    user: str = Depends(require_admin),
    user_svc: UserService = Depends(get_user_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    error = None
    message = None
    ip = _client_ip(request)
    try:
        updated = user_svc.toggle_active(user_id, actor=user)
        state_label = "ativado" if updated.is_active else "desativado"
        message = f"Usuário '{updated.username}' {state_label}."
        audit_svc.record(
            category="security",
            action="user.toggle_active",
            actor=user,
            target=updated.username,
            status="success",
            ip_address=ip,
            details=f"Conta {state_label}",
        )
    except UserError as exc:
        error = str(exc)
        audit_svc.record(
            category="security",
            action="user.toggle_active",
            actor=user,
            target=f"id:{user_id}",
            status="failed",
            ip_address=ip,
            details=error,
        )

    return templates.TemplateResponse(
        request,
        "partials/user_list.html",
        {
            "user": user,
            "users": user_svc.list_users(),
            "message": message,
            "error": error,
        },
    )


@router.post("/users/{user_id}/password", response_class=HTMLResponse)
def reset_user_password(
    request: Request,
    user_id: int,
    new_password: str = Form(...),
    user: str = Depends(require_admin),
    user_svc: UserService = Depends(get_user_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    error = None
    message = None
    ip = _client_ip(request)
    try:
        updated = user_svc.reset_password(user_id, new_password)
        message = f"Senha do usuário '{updated.username}' atualizada."
        audit_svc.record(
            category="security",
            action="user.password_reset",
            actor=user,
            target=updated.username,
            status="success",
            ip_address=ip,
            details="Senha redefinida pelo administrador",
        )
    except UserError as exc:
        error = str(exc)
        audit_svc.record(
            category="security",
            action="user.password_reset",
            actor=user,
            target=f"id:{user_id}",
            status="failed",
            ip_address=ip,
            details=error,
        )

    return templates.TemplateResponse(
        request,
        "partials/user_list.html",
        {
            "user": user,
            "users": user_svc.list_users(),
            "message": message,
            "error": error,
        },
    )


@router.get("/audit", response_class=HTMLResponse)
def audit_page(
    request: Request,
    category: str = "",
    q: str = "",
    user: str = Depends(require_auth),
    audit_svc: AuditService = Depends(get_audit_service),
    docker_svc: DockerService = Depends(get_docker_service),
):
    cat = category.strip().lower()
    entries = audit_svc.list_logs(category=cat or None, query=q.strip() or None, limit=100)
    counts = audit_svc.summary()
    return templates.TemplateResponse(
        request,
        "audit.html",
        {
            "user": user,
            "entries": entries,
            "counts": counts,
            "selected_category": cat,
            "query": q,
            "docker_online": bool(docker_svc.is_available()),
        },
    )


@router.get("/audit/list", response_class=HTMLResponse)
def audit_list_partial(
    request: Request,
    category: str = "",
    q: str = "",
    user: str = Depends(require_auth),
    audit_svc: AuditService = Depends(get_audit_service),
):
    cat = category.strip().lower()
    entries = audit_svc.list_logs(category=cat or None, query=q.strip() or None, limit=100)
    counts = audit_svc.summary()
    return templates.TemplateResponse(
        request,
        "partials/audit_list.html",
        {
            "entries": entries,
            "counts": counts,
            "selected_category": cat,
            "query": q,
        },
    )
