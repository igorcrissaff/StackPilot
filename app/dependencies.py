import logging
import os
from pathlib import Path
from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.auth import get_csrf_token
from app.config import get_settings
from app.services.audit_service import AuditService
from app.services.compose_service import ComposeService
from app.services.docker_service import DockerService, build_port_access_url
from app.services.dockerhub_service import DockerHubService
from app.services.hub_cache import HubCache
from app.services.metrics_collector import MetricsCollector
from app.services.metrics_history import MetricsHistoryRepository
from app.services.metrics_service import MetricsService
from app.services.metrics_settings import MetricsSettingsStore
from app.services.task_service import TaskService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.globals["csrf_token"] = get_csrf_token
templates.env.globals["port_access_url"] = build_port_access_url


def _resolve_db_path(configured: Path, fallback_name: str = "stackpilot.db") -> Path:
    parent = configured.parent
    if parent.is_dir() and os.access(parent, os.W_OK):
        return configured
    fallback = Path.cwd() / "data" / fallback_name
    fallback.parent.mkdir(parents=True, exist_ok=True)
    return fallback


def get_hub_cache() -> HubCache:
    return HubCache(_resolve_db_path(get_settings().hub_db_path))


def get_dockerhub_service() -> DockerHubService:
    settings = get_settings()
    return DockerHubService(
        cache=get_hub_cache(),
        ttl_seconds=settings.hub_cache_ttl_seconds,
        api_base=settings.hub_api_base,
        timeout=settings.hub_request_timeout_seconds,
    )


def get_docker_service() -> DockerService:
    return DockerService()


def get_metrics_service() -> MetricsService:
    return MetricsService()


def get_metrics_history() -> MetricsHistoryRepository:
    return MetricsHistoryRepository(
        _resolve_db_path(get_settings().metrics_db_path, "metrics.db")
    )


def get_metrics_settings() -> MetricsSettingsStore:
    return MetricsSettingsStore(
        _resolve_db_path(get_settings().metrics_db_path, "metrics.db")
    )


def get_metrics_collector(request: Request) -> MetricsCollector:
    collector = getattr(request.app.state, "metrics_collector", None)
    if collector is None:
        collector = MetricsCollector(
            get_metrics_service(),
            get_metrics_history(),
            get_metrics_settings(),
        )
        request.app.state.metrics_collector = collector
    return collector


def get_compose_service() -> ComposeService:
    settings = get_settings()
    return ComposeService(
        docker_service=get_docker_service(),
        stacks_dir=settings.stacks_dir,
        compose_up_timeout=settings.compose_up_timeout_seconds,
        default_network=settings.stackpilot_network,
        allow_privileged_compose=settings.allow_privileged_compose,
    )


def get_task_service(request: Request) -> TaskService:
    svc = getattr(request.app.state, "task_service", None)
    if svc is None:
        svc = TaskService(_resolve_db_path(get_settings().hub_db_path))
        svc.init_db()
        request.app.state.task_service = svc
    return svc


def get_user_service(request: Request) -> UserService:
    svc = getattr(request.app.state, "user_service", None)
    if svc is None:
        cfg = get_settings()
        svc = UserService(_resolve_db_path(cfg.hub_db_path))
        svc.ensure_admin(cfg.stackpilot_user, cfg.stackpilot_password)
        request.app.state.user_service = svc
    return svc


def get_audit_service(request: Request) -> AuditService:
    svc = getattr(request.app.state, "audit_service", None)
    if svc is None:
        svc = AuditService(_resolve_db_path(get_settings().hub_db_path))
        svc.init_db()
        request.app.state.audit_service = svc
    return svc
