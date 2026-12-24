import json
import re

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse

from app.auth import require_auth, require_csrf
from app.dependencies import (
    get_audit_service,
    get_compose_service,
    get_docker_service,
    get_dockerhub_service,
    get_hub_cache,
    get_task_service,
    templates,
)
from app.services.audit_service import AuditService
from app.services.compose_service import ComposeService
from app.services.docker_service import (
    DockerService,
    DockerUnavailableError,
    ImageInUseError,
    ImageNotFoundError,
    ImagePullError,
)
from app.services.dockerhub_service import (
    DockerHubService,
    HubUnavailableError,
    InvalidImageReferenceError,
)
from app.services.hub_cache import HubCache
from app.services.task_actions import build_image_pull, build_image_remove, make_action_spec
from app.services.task_service import TaskService, enqueue_with_author, task_started_headers

router = APIRouter(tags=["docker"], dependencies=[Depends(require_csrf)])

_IMAGE_REF_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._/@:-]{0,255}$")


def _load_images(docker_svc: DockerService, hub_cache: HubCache):
    images = []
    used_images = []
    images_error = None
    try:
        images = docker_svc.list_images()
    except DockerUnavailableError as exc:
        images_error = str(exc)
    try:
        used_images = hub_cache.list_used_images()
    except Exception as exc:
        if not images_error:
            images_error = f"Não foi possível ler o cache local: {exc}"
    return images, used_images, images_error


@router.get("/docker/status", response_class=HTMLResponse)
def docker_status(
    request: Request,
    context: str = "",
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
):
    docker_online = bool(docker_svc.is_available())
    hx_headers = {
        "HX-Trigger": json.dumps({"docker-status": {"online": docker_online}})
    }
    if context == "settings":
        return templates.TemplateResponse(
            request,
            "partials/docker_settings.html",
            {
                "docker_online": docker_online,
                "docker_message": None,
                "docker_error": None,
            },
            headers=hx_headers,
        )
    return templates.TemplateResponse(
        request,
        "partials/docker_status.html",
        {"docker_online": docker_online},
        headers=hx_headers,
    )


@router.get("/docker", response_class=HTMLResponse)
def docker_page(
    request: Request,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
    hub_cache: HubCache = Depends(get_hub_cache),
):
    images, used_images, images_error = _load_images(docker_svc, hub_cache)
    containers = []
    containers_error = None
    try:
        containers = docker_svc.list_containers()
    except DockerUnavailableError as exc:
        containers_error = str(exc)
    docker_online = bool(docker_svc.is_available())
    return templates.TemplateResponse(
        request,
        "docker.html",
        {
            "user": user,
            "images": images,
            "used_images": used_images,
            "images_error": images_error,
            "containers": containers,
            "containers_error": containers_error,
            "docker_online": docker_online,
        },
    )


@router.get("/docker/images", response_class=HTMLResponse)
def docker_images(
    request: Request,
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
    hub_cache: HubCache = Depends(get_hub_cache),
):
    images, used_images, images_error = _load_images(docker_svc, hub_cache)
    return templates.TemplateResponse(
        request,
        "partials/image_list.html",
        {
            "images": images,
            "used_images": used_images,
            "images_error": images_error,
        },
    )


def _render_images(
    request: Request,
    docker_svc: DockerService,
    hub_cache: HubCache,
    message: str | None = None,
    error: str | None = None,
    headers: dict | None = None,
) -> HTMLResponse:
    images, used_images, images_error = _load_images(docker_svc, hub_cache)
    return templates.TemplateResponse(
        request,
        "partials/image_list.html",
        {
            "images": images,
            "used_images": used_images,
            "images_error": images_error,
            "message": message,
            "error": error,
        },
        headers=headers,
    )


@router.post("/docker/images/remove", response_class=HTMLResponse)
async def remove_image(
    request: Request,
    image: str = Form(...),
    force: bool = Form(False),
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
    hub_cache: HubCache = Depends(get_hub_cache),
    task_svc: TaskService = Depends(get_task_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    ref = image.strip()
    if not _IMAGE_REF_RE.match(ref):
        return _render_images(request, docker_svc, hub_cache, error="Referência de imagem inválida.")
    record = enqueue_with_author(
        task_svc,
        f"Remover imagem {ref}",
        build_image_remove(docker_svc, ref, force),
        author=user,
        action=make_action_spec("image.remove", ref=ref, force=force),
    )
    audit_svc.record(
        category="activity",
        action="image.remove",
        actor=user,
        target=ref,
        status="success",
        ip_address=request.client.host if request.client and request.client.host else "",
        details=f"Remoção de imagem {'forçada' if force else 'padrão'}",
    )
    message = f"Remoção da imagem {ref} iniciada em segundo plano."
    return _render_images(
        request,
        docker_svc,
        hub_cache,
        message=message,
        error=None,
        headers=task_started_headers(record),
    )


@router.post("/docker/images/pull", response_class=HTMLResponse)
async def pull_image(
    request: Request,
    image: str = Form(...),
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
    hub_cache: HubCache = Depends(get_hub_cache),
    task_svc: TaskService = Depends(get_task_service),
    audit_svc: AuditService = Depends(get_audit_service),
):
    ref = image.strip()
    if not _IMAGE_REF_RE.match(ref):
        return _render_images(request, docker_svc, hub_cache, error="Referência de imagem inválida.")
    record = enqueue_with_author(
        task_svc,
        f"Pull da imagem {ref}",
        build_image_pull(docker_svc, ref),
        author=user,
        action=make_action_spec("image.pull", ref=ref),
    )
    audit_svc.record(
        category="activity",
        action="image.pull",
        actor=user,
        target=ref,
        status="success",
        ip_address=request.client.host if request.client and request.client.host else "",
        details="Pull de imagem iniciado em segundo plano",
    )
    message = f"Pull da imagem {ref} iniciado em segundo plano."
    return _render_images(
        request,
        docker_svc,
        hub_cache,
        message=message,
        error=None,
        headers=task_started_headers(record),
    )


@router.get("/hub/search", response_class=HTMLResponse)
def hub_search(
    request: Request,
    q: str = "",
    user: str = Depends(require_auth),
    hub_svc: DockerHubService = Depends(get_dockerhub_service),
):
    query = q.strip()
    results = None
    error = None
    if query:
        try:
            results = hub_svc.search_images(query)
        except HubUnavailableError as exc:
            error = str(exc)
    return templates.TemplateResponse(
        request,
        "partials/hub_search.html",
        {"query": query, "results": results, "error": error},
    )


@router.get("/hub/tags", response_class=HTMLResponse)
def hub_tags(
    request: Request,
    repo: str = "",
    user: str = Depends(require_auth),
    hub_svc: DockerHubService = Depends(get_dockerhub_service),
):
    repo_name = repo.strip()
    result = None
    error = None
    if repo_name:
        try:
            result = hub_svc.list_tags(repo_name)
        except (HubUnavailableError, InvalidImageReferenceError) as exc:
            error = str(exc)
    return templates.TemplateResponse(
        request,
        "partials/hub_tags.html",
        {"repo": repo_name, "result": result, "error": error},
    )


@router.get("/docker/compose", response_class=HTMLResponse)
def compose_editor(
    request: Request,
    image: str = "",
    user: str = Depends(require_auth),
    compose_svc: ComposeService = Depends(get_compose_service),
):
    image_ref = image.strip()
    stack_name = ""
    compose_content = ""
    error = None
    if image_ref:
        compose_content = compose_svc.generate_starter_compose(image_ref)
        stack_name = compose_svc.derive_service_name(image_ref)
    else:
        error = "Informe uma imagem para gerar o Compose."
    return _render_create_editor(
        request,
        compose_content=compose_content,
        env_content=None,
        stack_name=stack_name,
        image=image_ref,
        error=error,
    )


def _render_create_editor(
    request: Request,
    *,
    compose_content: str,
    env_content: str | None,
    stack_name: str,
    image: str,
    error: str | None,
):
    return templates.TemplateResponse(
        request,
        "partials/create_compose.html",
        {
            "image": image,
            "stack_name": stack_name,
            "compose_content": compose_content,
            "env_content": env_content,
            "error": error,
        },
    )


@router.post("/docker/create", response_class=HTMLResponse)
def create_stack(
    request: Request,
    stack_name: str = Form(...),
    image: str = Form(""),
    compose_content: str = Form(...),
    env_content: str | None = Form(None),
    user: str = Depends(require_auth),
    compose_svc: ComposeService = Depends(get_compose_service),
    hub_cache: HubCache = Depends(get_hub_cache),
    audit_svc: AuditService = Depends(get_audit_service),
):
    ok, message = compose_svc.create_stack(stack_name, compose_content, env_content)
    ip = request.client.host if request.client and request.client.host else ""
    audit_svc.record(
        category="activity",
        action="stack.create",
        actor=user,
        target=stack_name,
        status="success" if ok else "failed",
        ip_address=ip,
        details=f"Imagem: {image or 'YAML customizado'}",
    )
    if ok:
        for used in compose_svc.extract_images(compose_content):
            hub_cache.record_used_image(used, stack_name)
        return templates.TemplateResponse(
            request,
            "partials/create_result.html",
            {"message": message, "stack_name": stack_name},
        )
    return _render_create_editor(
        request,
        compose_content=compose_content,
        env_content=env_content,
        stack_name=stack_name,
        image=image,
        error=message,
    )
