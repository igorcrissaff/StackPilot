from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse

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
from app.services.docker_service import DockerService
from app.services.task_actions import resolve_task_action
from app.services.task_service import TaskService, task_started_headers

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_class=HTMLResponse)
def tasks_page(
    request: Request,
    user: str = Depends(require_auth),
    task_svc: TaskService = Depends(get_task_service),
    docker_svc: DockerService = Depends(get_docker_service),
):
    tasks = task_svc.list_tasks()
    return templates.TemplateResponse(
        request,
        "tasks.html",
        {"user": user, "tasks": tasks, "docker_online": bool(docker_svc.is_available())},
    )


@router.get("/list", response_class=HTMLResponse)
def tasks_list_partial(
    request: Request,
    user: str = Depends(require_auth),
    task_svc: TaskService = Depends(get_task_service),
):
    tasks = task_svc.list_tasks()
    return templates.TemplateResponse(
        request,
        "partials/task_list.html",
        {"tasks": tasks},
    )


@router.post(
    "/{task_id}/retry",
    response_class=HTMLResponse,
    dependencies=[Depends(require_csrf)],
)
async def retry_task(
    request: Request,
    task_id: str,
    user: str = Depends(require_auth),
    task_svc: TaskService = Depends(get_task_service),
    docker_svc: DockerService = Depends(get_docker_service),
    compose_svc: ComposeService = Depends(get_compose_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    resolve = lambda spec: resolve_task_action(spec, docker_svc, compose_svc)
    try:
        record = task_svc.retry(task_id, author=user, resolve=resolve)
    except TypeError:
        try:
            record = task_svc.retry(task_id, author=user)
        except TypeError:
            record = task_svc.retry(task_id)
    if record is not None:
        ip = request.client.host if request.client and request.client.host else ""
        audit_svc.record(
            category="activity",
            action="task.retry",
            actor=user,
            target=record.title,
            status="success",
            ip_address=ip,
            details=f"Reexecução da tarefa {task_id}",
        )
    tasks = task_svc.list_tasks()
    headers = task_started_headers(record) if record is not None else None
    return templates.TemplateResponse(
        request,
        "partials/task_list.html",
        {"tasks": tasks},
        headers=headers,
    )


def _task_to_dict(task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "status": task.status,
        "created_at": task.created_at,
        "finished_at": task.finished_at,
        "author": getattr(task, "author", "system"),
    }


@router.get("/state")
def tasks_state(
    user: str = Depends(require_auth),
    task_svc: TaskService = Depends(get_task_service),
):
    return JSONResponse({"tasks": [_task_to_dict(t) for t in task_svc.list_tasks()]})
