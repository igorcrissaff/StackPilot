import json

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.auth import require_auth, require_csrf
from app.config import get_settings
from app.dependencies import (
    get_docker_service,
    get_metrics_settings,
    templates,
)
from app.services.docker_service import DockerService
from app.services.metrics_settings import (
    DEFAULT_REFRESH_SECONDS,
    MAX_REFRESH_SECONDS,
    MIN_REFRESH_SECONDS,
    MetricsSettingsStore,
)

router = APIRouter(tags=["settings"], dependencies=[Depends(require_csrf)])


def _current_interval(store: MetricsSettingsStore) -> int:
    try:
        return store.get_refresh_interval()
    except Exception:
        return DEFAULT_REFRESH_SECONDS


@router.get("/settings", response_class=HTMLResponse)
def settings_page(
    request: Request,
    user: str = Depends(require_auth),
    store: MetricsSettingsStore = Depends(get_metrics_settings),
    docker_svc: DockerService = Depends(get_docker_service),
):
    docker_online = docker_svc.is_available()
    return templates.TemplateResponse(
        request,
        "settings.html",
        {
            "user": user,
            "interval": _current_interval(store),
            "message": None,
            "error": None,
            "docker_online": docker_online,
            "docker_message": None,
            "docker_error": None,
        },
    )


@router.post("/settings/docker/start", response_class=HTMLResponse)
def start_docker_from_settings(
    request: Request,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
):
    settings = get_settings()
    custom_cmd = getattr(settings, "docker_start_command", "")
    allow_arbitrary = getattr(settings, "allow_custom_docker_start_command", False)
    success, msg = docker_svc.start_daemon(custom_cmd=custom_cmd, allow_arbitrary_cmd=allow_arbitrary)
    docker_online = docker_svc.is_available()
    return templates.TemplateResponse(
        request,
        "partials/docker_settings.html",
        {
            "docker_online": docker_online,
            "docker_message": msg if success else None,
            "docker_error": None if success else msg,
        },
        headers={
            "HX-Trigger": json.dumps({"docker-status": {"online": docker_online}})
        },
    )


@router.post("/settings/metrics", response_class=HTMLResponse)
def update_metrics_settings(
    request: Request,
    interval: str = Form(...),
    user: str = Depends(require_auth),
    store: MetricsSettingsStore = Depends(get_metrics_settings),
):
    message = None
    error = None
    try:
        seconds = int(interval)
        store.set_refresh_interval(seconds)
        message = "Intervalo salvo."
    except (TypeError, ValueError):
        error = (
            f"O intervalo deve ser um número inteiro entre "
            f"{MIN_REFRESH_SECONDS} e {MAX_REFRESH_SECONDS} segundos."
        )

    if request.headers.get("HX-Request") == "true":
        return templates.TemplateResponse(
            request,
            "partials/metrics_settings.html",
            {"interval": _current_interval(store), "message": message, "error": error},
        )
    return RedirectResponse("/settings", status_code=303)
