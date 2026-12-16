from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from app.auth import require_auth
from app.dependencies import (
    get_compose_service,
    get_docker_service,
    get_task_service,
    templates,
)
from app.services.compose_service import ComposeService
from app.services.docker_service import (
    ContainerNotFoundError,
    DockerService,
    DockerUnavailableError,
)
from app.services.task_service import TaskService, task_started_headers

router = APIRouter(prefix="/containers", tags=["containers"])

_CONTAINER_ACTION_LABELS = {
    "start": "Iniciar",
    "stop": "Parar",
    "restart": "Reiniciar",
    "remove": "Remover",
}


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
    stacks_count = len({c.stack for c in containers if getattr(c, "stack", None)})
    return templates.TemplateResponse(
        request,
        "containers.html",
        {
            "user": user,
            "containers": containers,
            "error": error,
            "docker_online": docker_online,
            "stacks_count": stacks_count,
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
        {"containers": containers, "error": error},
    )


@router.get("/{container_id}/compose", response_class=HTMLResponse)
def get_container_compose(
    request: Request,
    container_id: str,
    user: str = Depends(require_auth),
    compose_svc: ComposeService = Depends(get_compose_service),
):
    error = None
    info = None
    try:
        info = compose_svc.get_compose_info(container_id)
    except (ContainerNotFoundError, DockerUnavailableError, Exception) as exc:
        error = str(exc)

    return templates.TemplateResponse(
        request,
        "partials/container_compose.html",
        {
            "container_id": container_id,
            "info": info,
            "error": error,
            "success": None,
            "output": None,
        },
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
):
    error = None
    success = None
    output = None
    info = None

    if action == "deploy":
        def _deploy() -> str:
            ok, msg = compose_svc.deploy_compose(
                container_id=container_id,
                compose_content=compose_content,
                env_content=env_content,
            )
            if not ok:
                raise RuntimeError(msg)
            return msg

        record = task_svc.enqueue(
            f"Implantar stack do container {container_id[:12]}",
            _deploy,
        )
        return templates.TemplateResponse(
            request,
            "partials/container_compose.html",
            {
                "container_id": container_id,
                "info": None,
                "error": None,
                "success": "Implantação iniciada em segundo plano.",
                "output": None,
                "compose_content": compose_content,
                "env_content": env_content,
            },
            headers=task_started_headers(record),
        )

    try:
        saved_path = await run_in_threadpool(
            compose_svc.save_compose_file,
            container_id=container_id,
            compose_content=compose_content,
            env_content=env_content,
        )
        success = f"Arquivo salvo com sucesso em '{saved_path.name}'!"
    except ValueError as exc:
        error = str(exc)
    except Exception as exc:
        error = f"Erro ao salvar arquivo: {exc}"

    try:
        info = await run_in_threadpool(compose_svc.get_compose_info, container_id)
        if error:
            info.compose_content = compose_content
            info.env_content = env_content
    except Exception:
        pass

    return templates.TemplateResponse(
        request,
        "partials/container_compose.html",
        {
            "container_id": container_id,
            "info": info,
            "error": error,
            "success": success,
            "output": output,
        },
    )


@router.post("/{container_id}/{action}", response_class=HTMLResponse)
async def container_action(
    request: Request,
    container_id: str,
    action: str,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
    task_svc: TaskService = Depends(get_task_service),
):
    error = None
    response_headers = None
    if action not in _CONTAINER_ACTION_LABELS:
        error = f"Ação não suportada: {action}"
    else:
        label = _CONTAINER_ACTION_LABELS[action]
        record = task_svc.enqueue(
            f"{label} container {container_id[:12]}",
            lambda: docker_svc.container_action(container_id, action),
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
        {"containers": containers, "error": error},
        headers=response_headers,
    )


@router.get("/{container_id}/logs", response_class=HTMLResponse)
def container_logs(
    request: Request,
    container_id: str,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
):
    error = None
    logs = ""
    try:
        logs = docker_svc.get_logs(container_id)
    except (ContainerNotFoundError, DockerUnavailableError) as exc:
        error = str(exc)
    return templates.TemplateResponse(
        request,
        "partials/container_logs.html",
        {"container_id": container_id, "logs": logs, "error": error},
    )
