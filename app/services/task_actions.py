from typing import Any, Callable


def make_action_spec(kind: str, **params: Any) -> dict[str, Any]:
    return {"type": kind, "params": params}


def build_image_pull(docker_svc: Any, ref: str) -> Callable[[], Any]:
    return lambda: docker_svc.pull_image(ref)


def build_image_remove(docker_svc: Any, ref: str, force: bool = False) -> Callable[[], Any]:
    return lambda: docker_svc.remove_image(ref, force=bool(force))


def build_container_action(docker_svc: Any, container_id: str, action: str) -> Callable[[], Any]:
    return lambda: docker_svc.container_action(container_id, action)


def build_bulk_action(docker_svc: Any, ids: list[str], action: str) -> Callable[[], Any]:
    ids_tuple = tuple(ids)

    def _run_bulk() -> str:
        failures = []
        for cid in ids_tuple:
            try:
                docker_svc.container_action(cid, action)
            except Exception as exc:
                failures.append(f"{cid[:12]}: {exc}")
        if failures:
            raise RuntimeError("Falhas na ação em lote: " + "; ".join(failures))
        return f"{len(ids_tuple)} container(s) processado(s)."

    return _run_bulk


def build_compose_deploy(
    compose_svc: Any,
    container_id: str,
    compose_content: str,
    env_content: str | None = None,
) -> Callable[[], Any]:
    def _deploy() -> str:
        ok, msg = compose_svc.deploy_compose(
            container_id=container_id,
            compose_content=compose_content,
            env_content=env_content,
        )
        if not ok:
            raise RuntimeError(msg)
        return msg

    return _deploy


def resolve_task_action(spec: Any, docker_svc: Any, compose_svc: Any) -> Callable[[], Any] | None:
    if not isinstance(spec, dict):
        return None
    kind = spec.get("type")
    params = spec.get("params") or {}
    if not isinstance(params, dict):
        return None
    try:
        if kind == "image.pull":
            return build_image_pull(docker_svc, params["ref"])
        if kind == "image.remove":
            return build_image_remove(docker_svc, params["ref"], params.get("force", False))
        if kind == "container.action":
            return build_container_action(docker_svc, params["container_id"], params["action"])
        if kind == "container.bulk":
            return build_bulk_action(docker_svc, list(params["ids"]), params["action"])
        if kind == "compose.deploy":
            return build_compose_deploy(
                compose_svc,
                params["container_id"],
                params["compose_content"],
                params.get("env_content"),
            )
    except (KeyError, TypeError, ValueError):
        return None
    return None
