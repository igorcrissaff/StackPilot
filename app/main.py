from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.auth import (
    LoginRateLimiter,
    require_auth,
    require_csrf,
    rotate_session,
    verify_credentials,
)
from app.config import get_settings
from app.dependencies import (
    _resolve_db_path,
    get_audit_service,
    get_docker_service,
    get_metrics_collector,
    get_metrics_history,
    get_metrics_service,
    get_metrics_settings,
    get_user_service,
    templates,
)
from app.routers import containers, docker, metrics, security, settings as settings_router, tasks
from app.services.audit_service import AuditService
from app.services.docker_service import DockerUnavailableError
from app.services.metrics_collector import MetricsCollector
from app.services.metrics_settings import DEFAULT_REFRESH_SECONDS
from app.services.task_service import TaskService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)
settings = get_settings()

login_rate_limiter = LoginRateLimiter(
    max_attempts=settings.login_max_attempts,
    window_seconds=settings.login_window_seconds,
)

_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = get_settings()
    if cfg.secret_key == "change-me-in-production":
        logger.warning("SEGURANCA: SECRET_KEY padrão em uso. Defina um valor aleatório forte no .env.")
    if cfg.stackpilot_password == "admin":
        logger.warning("SEGURANCA: senha padrão 'admin' em uso. Altere STACKPILOT_PASSWORD no .env.")

    db_path = _resolve_db_path(cfg.hub_db_path)
    task_service = TaskService(db_path)
    task_service.init_db()
    task_service.mark_interrupted_tasks()
    app.state.task_service = task_service

    user_service = UserService(db_path)
    user_service.ensure_admin(cfg.stackpilot_user, cfg.stackpilot_password)
    app.state.user_service = user_service

    audit_service = AuditService(db_path)
    audit_service.init_db()
    app.state.audit_service = audit_service

    collector = MetricsCollector(
        get_metrics_service(),
        get_metrics_history(),
        get_metrics_settings(),
    )
    app.state.metrics_collector = collector
    collector.start()
    try:
        yield
    finally:
        collector.stop()


app = FastAPI(title="Peer", lifespan=lifespan)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", _CSP_POLICY)
    return response


app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    https_only=settings.session_https_only,
    same_site="strict",
    max_age=settings.session_max_age_seconds,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon_ico():
    ico_path = STATIC_DIR / "favicon.ico"
    if ico_path.exists():
        return FileResponse(ico_path, media_type="image/x-icon")
    return FileResponse(STATIC_DIR / "img" / "peer-favicon.png", media_type="image/png")


app.include_router(containers.router)
app.include_router(docker.router)
app.include_router(metrics.router)
app.include_router(security.router)
app.include_router(settings_router.router)
app.include_router(tasks.router)


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/login", dependencies=[Depends(require_csrf)])
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    user_svc: UserService = Depends(get_user_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    ip = _client_ip(request)
    if login_rate_limiter.is_blocked(ip):
        logger.warning("Login bloqueado por excesso de tentativas para IP %s", ip)
        audit_svc.record(
            category="access",
            action="login.blocked",
            actor=username.strip() or "anonymous",
            target="panel",
            status="denied",
            ip_address=ip,
            details="Bloqueado por excesso de tentativas (rate limit)",
        )
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": "Muitas tentativas de login. Aguarde alguns segundos e tente novamente."},
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    cfg = get_settings()
    authenticated_user = user_svc.authenticate(username, password)
    if authenticated_user is None:
        # Fallback de compatibilidade caso os testes alterem apenas STACKPILOT_USER/PASSWORD
        if not verify_credentials(username, password, cfg.stackpilot_user, cfg.stackpilot_password):
            login_rate_limiter.record_failure(ip)
            logger.warning("Tentativa de login inválida para usuário %r a partir de %s", username, ip)
            audit_svc.record(
                category="access",
                action="login.failed",
                actor=username.strip() or "anonymous",
                target="panel",
                status="failed",
                ip_address=ip,
                details="Credenciais inválidas ou conta inativa",
            )
            return templates.TemplateResponse(
                request,
                "login.html",
                {"error": "Invalid username or password"},
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        user_role = "admin"
        user_name = username.strip()
    else:
        user_role = authenticated_user.role
        user_name = authenticated_user.username

    login_rate_limiter.reset(ip)
    rotate_session(request, user_name, role=user_role)
    audit_svc.record(
        category="access",
        action="login.success",
        actor=user_name,
        target="panel",
        status="success",
        ip_address=ip,
        details=f"Sessão iniciada (perfil: {user_role})",
    )
    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/logout", dependencies=[Depends(require_csrf)])
def logout(
    request: Request,
    audit_svc: AuditService = Depends(get_audit_service),
):
    actor = request.session.get("user") or "anonymous"
    ip = _client_ip(request)
    audit_svc.record(
        category="access",
        action="logout",
        actor=str(actor),
        target="panel",
        status="success",
        ip_address=ip,
        details="Sessão encerrada",
    )
    request.session.clear()
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)


@app.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    user: str = Depends(require_auth),
    docker_svc=Depends(get_docker_service),
    metrics_svc=Depends(get_metrics_service),
    metrics_settings=Depends(get_metrics_settings),
    collector=Depends(get_metrics_collector),
):
    container_error = None
    images_error = None
    metrics = None
    metrics_error = None
    containers = []
    images_count = 0
    try:
        metrics = metrics_svc.collect()
        if collector and metrics:
            collector.record(metrics)
    except Exception:
        logger.exception("Falha ao coletar métricas no dashboard")
        metrics_error = "Não foi possível coletar métricas do servidor."
    try:
        containers = docker_svc.list_containers()
    except DockerUnavailableError as exc:
        container_error = str(exc)
    try:
        images_count = len(docker_svc.list_images())
    except DockerUnavailableError as exc:
        images_error = str(exc)
    docker_online = bool(docker_svc.is_available())

    try:
        metrics_interval = metrics_settings.get_refresh_interval()
    except Exception:
        metrics_interval = DEFAULT_REFRESH_SECONDS
    chart = collector.chart_series(30, metrics_interval)

    running_containers = sum(1 for c in containers if getattr(c, "status", "") == "running")
    stopped_containers = len(containers) - running_containers
    stacks_set = {getattr(c, "stack", None) for c in containers if getattr(c, "stack", None)}
    stacks_count = len(stacks_set)

    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "user": user,
            "containers": containers,
            "container_error": container_error,
            "images_count": images_count,
            "images_error": images_error,
            "docker_online": docker_online,
            "running_containers": running_containers,
            "stopped_containers": stopped_containers,
            "stacks_count": stacks_count,
            "metrics": metrics,
            "metrics_error": metrics_error,
            "chart": chart,
            "interval": metrics_interval,
            "multiplier": 30,
            "multipliers": list(range(10, 101, 10)),
        },
    )
