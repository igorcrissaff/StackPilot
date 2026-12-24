import logging
import re

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from app.auth import require_auth, require_csrf
from app.dependencies import (
    get_audit_service,
    get_compose_service,
    get_docker_service,
    get_task_service,
    templates,
)
from app.services.audit_service import AuditService
from app.services.compose_service import ComposeService
from app.services.docker_service import (
    ContainerNotFoundError,
    DockerService,
    DockerUnavailableError,
)
from app.services.task_service import TaskService, enqueue_with_author, task_started_headers

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/containers",
    tags=["containers"],
    dependencies=[Depends(require_csrf)],
)

_CONTAINER_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
_CONTAINER_ACTION_LABELS = {
    "start": "Iniciar",
    "stop": "Parar",
    "restart": "Reiniciar",
    "pause": "Pausar",
    "unpause": "Retomar",
    "remove": "Remover",
}
_BULK_ACTIONS = {"start", "stop", "restart", "remove"}
_ALLOWED_LOG_TAILS = (100, 250, 500, 1000)


def _format_bytes(value: int) -> str:
    size = float(max(0, value))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024.0 or unit == "TiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TiB"


def _container_summary(containers: list) -> dict:
    running = sum(1 for c in containers if c.status == "running")
    stopped = sum(1 for c in containers if c.status in ("exited", "dead", "created"))
    paused = sum(1 for c in containers if c.status == "paused")
    other = max(0, len(containers) - running - stopped - paused)
    stacks = sorted({c.stack for c in containers if getattr(c, "stack", None)})
    return {
        "total": len(containers),
        "running": running,
        "stopped": stopped,
        "paused": paused,
        "other": other,
        "stacks": stacks,
    }


def _validate_container_id(container_id: str) -> str:
    if not _CONTAINER_ID_RE.match(container_id):
        raise HTTPException(status_code=400, detail="ID de container inválido.")
    return container_id


@router.get("", response_class=HTMLResponse)
def containers_page(
    request: Request,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
):
    error = None
    containers = []
    try:
        containers = docker_svc.list_containers()
    except DockerUnavailableError as exc:
        error = str(exc)
    docker_online = bool(docker_svc.is_available())
    summary = _container_summary(containers)
    return templates.TemplateResponse(
        request,
        "containers.html",
        {
            "user": user,
            "containers": containers,
            "summary": summary,
            "error": error,
            "docker_online": docker_online,
            "stacks_count": len(summary["stacks"]),
        },
    )


@router.get("/list", response_class=HTMLResponse)
def list_containers(
    request: Request,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
):
    error = None
    containers = []
    try:
        containers = docker_svc.list_containers()
    except DockerUnavailableError as exc:
        error = str(exc)
    return templates.TemplateResponse(
        request,
        "partials/container_list.html",
        {
            "containers": containers,
            "summary": _container_summary(containers),
            "error": error,
        },
    )


@router.post("/bulk", response_class=HTMLResponse)
async def bulk_container_action(
    request: Request,
    action: str = Form(...),
    container_ids: list[str] = Form(default=[]),
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
    task_svc: TaskService = Depends(get_task_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    error = None
    message = None
    response_headers = None
    valid_ids: list[str] = []
    seen: set[str] = set()
    for raw_id in container_ids:
        cid = raw_id.strip()
        if not cid or cid in seen:
            continue
        if not _CONTAINER_ID_RE.match(cid):
            error = "Um ou mais IDs de container selecionados são inválidos."
            valid_ids = []
            break
        seen.add(cid)
        valid_ids.append(cid)

    if not error:
        if action not in _BULK_ACTIONS:
            error = f"Ação em lote não suportada: {action}"
        elif not valid_ids:
            error = "Selecione ao menos um container para executar a ação em lote."
        else:
            label = _CONTAINER_ACTION_LABELS[action]

            def _run_bulk(ids=tuple(valid_ids), act=action) -> str:
                failures = []
                for cid in ids:
                    try:
                        docker_svc.container_action(cid, act)
                    except Exception as exc:
                        failures.append(f"{cid[:12]}: {exc}")
                if failures:
                    raise RuntimeError("Falhas na ação em lote: " + "; ".join(failures))
                return f"{len(ids)} container(s) processado(s)."

            record = enqueue_with_author(
                task_svc,
                f"{label} {len(valid_ids)} container(s)",
                _run_bulk,
                author=user,
            )
            audit_svc.record(
                category="activity",
                action=f"container.bulk.{action}",
                actor=user,
                target=", ".join(cid[:12] for cid in valid_ids),
                status="success",
                ip_address=request.client.host if request.client and request.client.host else "",
                details=f"{label} {len(valid_ids)} container(s) em lote",
            )
            message = f"Ação '{label}' iniciada para {len(valid_ids)} container(s)."
            response_headers = task_started_headers(record)

    containers = []
    try:
        containers = await run_in_threadpool(docker_svc.list_containers)
    except (ContainerNotFoundError, DockerUnavailableError, ValueError) as exc:
        if not error:
            error = str(exc)

    return templates.TemplateResponse(
        request,
        "partials/container_list.html",
        {
            "containers": containers,
            "summary": _container_summary(containers),
            "error": error,
            "message": message,
        },
        headers=response_headers,
    )


@router.get("/{container_id}/compose", response_class=HTMLResponse)
def get_container_compose(
    request: Request,
    container_id: str,
    user: str = Depends(require_auth),
    compose_svc: ComposeService = Depends(get_compose_service),
):
    cid = _validate_container_id(container_id)
    error = None
    info = None
    try:
        info = compose_svc.get_compose_info(cid)
    except (ContainerNotFoundError, DockerUnavailableError, ValueError) as exc:
        error = str(exc)
    except Exception:
        logger.exception("Erro inesperado ao carregar compose do container %s", cid)
        error = "Erro interno ao carregar configuração Compose do container."

    return _render_editor(
        request,
        container_id=cid,
        info=info,
        compose_content=info.compose_content if info else "",
        env_content=info.env_content if info else None,
        error=error,
    )


def _render_editor(
    request: Request,
    *,
    container_id: str,
    info,
    compose_content: str,
    env_content: str | None,
    success: str | None = None,
    output: str | None = None,
    error: str | None = None,
    headers: dict | None = None,
):
    return templates.TemplateResponse(
        request,
        "partials/container_compose.html",
        {
            "container_id": container_id,
            "info": info,
            "compose_content": compose_content,
            "env_content": env_content,
            "success": success,
            "output": output,
            "error": error,
        },
        headers=headers,
    )


@router.post("/{container_id}/compose", response_class=HTMLResponse)
async def save_or_deploy_container_compose(
    request: Request,
    container_id: str,
    compose_content: str = Form(...),
    env_content: str | None = Form(None),
    action: str = Form("save"),
    user: str = Depends(require_auth),
    compose_svc: ComposeService = Depends(get_compose_service),
    task_svc: TaskService = Depends(get_task_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    cid = _validate_container_id(container_id)
    error = None
    success = None
    info = None

    if action == "deploy":

        def _deploy() -> str:
            ok, msg = compose_svc.deploy_compose(
                container_id=cid,
                compose_content=compose_content,
                env_content=env_content,
            )
            if not ok:
                raise RuntimeError(msg)
            return msg

        record = enqueue_with_author(
            task_svc,
            f"Implantar stack do container {cid[:12]}",
            _deploy,
            author=user,
        )
        audit_svc.record(
            category="activity",
            action="compose.deploy",
            actor=user,
            target=cid[:12],
            status="success",
            ip_address=request.client.host if request.client and request.client.host else "",
            details="Implantação de stack iniciada em segundo plano",
        )
        return _render_editor(
            request,
            container_id=cid,
            info=None,
            compose_content=compose_content,
            env_content=env_content,
            success="Implantação iniciada em segundo plano.",
            headers=task_started_headers(record),
        )

    try:
        saved_path = await run_in_threadpool(
            compose_svc.save_compose_file,
            container_id=cid,
            compose_content=compose_content,
            env_content=env_content,
        )
        success = f"Arquivo salvo com sucesso em '{saved_path.name}'!"
        audit_svc.record(
            category="activity",
            action="compose.save",
            actor=user,
            target=cid[:12],
            status="success",
            ip_address=request.client.host if request.client and request.client.host else "",
            details=f"Arquivo salvo: {saved_path.name}",
        )
    except ValueError as exc:
        error = str(exc)
    except Exception:
        logger.exception("Erro ao salvar compose do container %s", cid)
        error = "Erro interno ao salvar arquivo Compose."

    try:
        info = await run_in_threadpool(compose_svc.get_compose_info, cid)
        if error and info is not None:
            info.compose_content = compose_content
            info.env_content = env_content
    except Exception:
        pass

    yaml_content = info.compose_content if info is not None else compose_content
    render_env = (
        info.env_content
        if info is not None and info.env_content is not None
        else env_content
    )

    return _render_editor(
        request,
        container_id=cid,
        info=info,
        compose_content=yaml_content,
        env_content=render_env,
        success=success,
        output=None,
        error=error,
    )


@router.post("/{container_id}/{action}", response_class=HTMLResponse)
async def container_action(
    request: Request,
    container_id: str,
    action: str,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
    task_svc: TaskService = Depends(get_task_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    cid = _validate_container_id(container_id)
    error = None
    response_headers = None
    if action not in _CONTAINER_ACTION_LABELS:
        error = f"Ação não suportada: {action}"
    else:
        label = _CONTAINER_ACTION_LABELS[action]
        record = enqueue_with_author(
            task_svc,
            f"{label} container {cid[:12]}",
            lambda: docker_svc.container_action(cid, action),
            author=user,
        )
        audit_svc.record(
            category="activity",
            action=f"container.{action}",
            actor=user,
            target=cid[:12],
            status="success",
            ip_address=request.client.host if request.client and request.client.host else "",
            details=f"{label} container {cid[:12]}",
        )
        response_headers = task_started_headers(record)

    containers = []
    try:
        containers = await run_in_threadpool(docker_svc.list_containers)
    except (ContainerNotFoundError, DockerUnavailableError, ValueError) as exc:
        if not error:
            error = str(exc)

    return templates.TemplateResponse(
        request,
        "partials/container_list.html",
        {
            "containers": containers,
            "summary": _container_summary(containers),
            "error": error,
        },
        headers=response_headers,
    )


@router.get("/{container_id}/inspect", response_class=HTMLResponse)
def container_inspect(
    request: Request,
    container_id: str,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
):
    cid = _validate_container_id(container_id)
    error = None
    details = None
    try:
        details = docker_svc.get_container_details(cid)
    except (ContainerNotFoundError, DockerUnavailableError) as exc:
        error = str(exc)
    return templates.TemplateResponse(
        request,
        "partials/container_inspect.html",
        {
            "container_id": cid,
            "details": details,
            "error": error,
        },
    )


@router.get("/{container_id}/stats", response_class=HTMLResponse)
def container_stats(
    request: Request,
    container_id: str,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
):
    cid = _validate_container_id(container_id)
    error = None
    stats = None
    formatted = None
    try:
        stats = docker_svc.get_container_stats(cid)
        formatted = {
            "cpu_percent": f"{stats.cpu_percent:.2f}%",
            "cpu_width": f"{min(100.0, max(0.0, stats.cpu_percent)):.1f}%",
            "memory_usage": _format_bytes(stats.memory_usage),
            "memory_limit": _format_bytes(stats.memory_limit) if stats.memory_limit else "Sem limite",
            "memory_percent": f"{stats.memory_percent:.1f}%",
            "memory_width": f"{min(100.0, max(0.0, stats.memory_percent)):.1f}%",
            "network_rx": _format_bytes(stats.network_rx),
            "network_tx": _format_bytes(stats.network_tx),
            "block_read": _format_bytes(stats.block_read),
            "block_write": _format_bytes(stats.block_write),
            "pids": stats.pids,
        }
    except (ContainerNotFoundError, DockerUnavailableError) as exc:
        error = str(exc)
    return templates.TemplateResponse(
        request,
        "partials/container_stats.html",
        {
            "container_id": cid,
            "stats": stats,
            "formatted": formatted,
            "error": error,
        },
    )


@router.get("/{container_id}/logs", response_class=HTMLResponse)
def container_logs(
    request: Request,
    container_id: str,
    tail: int = 100,
    timestamps: bool = False,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
):
    cid = _validate_container_id(container_id)
    safe_tail = max(1, min(2000, int(tail)))
    error = None
    logs = ""
    try:
        if timestamps:
            logs = docker_svc.get_logs(cid, tail=safe_tail, timestamps=True)
        else:
            logs = docker_svc.get_logs(cid, tail=safe_tail)
    except (ContainerNotFoundError, DockerUnavailableError) as exc:
        error = str(exc)
    line_count = len(logs.splitlines()) if logs else 0
    return templates.TemplateResponse(
        request,
        "partials/container_logs.html",
        {
            "container_id": cid,
            "logs": logs,
            "error": error,
            "tail": safe_tail,
            "tail_options": _ALLOWED_LOG_TAILS,
            "timestamps": timestamps,
            "line_count": line_count,
        },
    )
