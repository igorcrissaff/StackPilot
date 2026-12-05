# Ações de Container Assíncronas com Notificações — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tornar as ações de container (`start`, `stop`, `restart`, `remove`) e o deploy de Compose assíncronos, com toast de início/fim e auto-refresh das listas ao concluir.

**Architecture:** Reaproveita `TaskService`, o header `HX-Trigger: task-started` e o poller Alpine de toasts já existentes. As rotas enfileiram a ação e respondem na hora; o poller detecta a transição `running → completed/failed`, mostra o toast final e emite um evento `task-finished` que dispara o recarregamento HTMX das listas.

**Tech Stack:** Python 3.14, FastAPI, Jinja2, HTMX, Alpine.js (bundled), pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-async-container-actions-design.md`

## Global Constraints

- `requires-python = ">=3.14"`; não adicionar dependências novas.
- Toda cópia (títulos/mensagens) em pt-BR, consistente com o painel.
- Reutilizar `TaskService`, o header `HX-Trigger` e o poller de ~2500 ms existentes.
- Não alterar o comportamento da página `/tasks` nem de `pull`/`remove` de imagem.
- Não alterar os cards de KPI do dashboard.
- Salvar arquivo de Compose (`action=save`) continua síncrono.
- **Não commitar sem autorização explícita do usuário** (política global). Os passos de commit abaixo são opcionais: só execute se o parceiro humano autorizar.

## Review Focus

- **Falha de deploy** (`deploy_compose` retorna `(False, msg)`) não pode marcar a tarefa como `completed`; deve virar exceção para `TaskService` marcar `failed`. (teste no Task 3)
- **Ação inválida** de container não pode enfileirar tarefa nenhuma. (teste no Task 2)
- **Docker indisponível** ao montar a lista logo após enfileirar: a ação ainda é enfileirada, o header `task-started` sai e a lista renderiza `error`. (teste no Task 2)
- **Tarefa rápida** que conclui antes do próximo poll (ou cujo `task-started` se perdeu): tarefa vista pela primeira vez já como `completed/failed` deve gerar toast final + `task-finished`. (teste estático do JS no Task 4 + verificação manual)
- **Conclusões concorrentes** não podem causar swaps fora de ordem nas listas. (markup `hx-sync` no Task 4)

---

### Task 1: Helper compartilhado `task_started_headers`

**Files:**
- Modify: `app/services/task_service.py`
- Modify: `app/routers/docker.py:152-163`
- Test: `tests/test_task_service.py`

**Interfaces:**
- Consumes: `TaskRecord` (`id`, `title`, `status`).
- Produces: `task_started_headers(record: TaskRecord) -> dict[str, str]`, retornando `{"HX-Trigger": json.dumps({"task-started": {"id": ..., "title": ..., "status": ...}})}`.

- [ ] **Step 1: Write the failing test** (append ao fim de `tests/test_task_service.py`)

```python
import json

from app.services.task_service import TaskRecord, task_started_headers


def test_task_started_headers_builds_hx_trigger():
    record = TaskRecord(
        id="t1",
        title="Pull da imagem nginx:latest",
        status="running",
        created_at="2026-12-05T12:00:00+00:00",
    )
    headers = task_started_headers(record)
    payload = json.loads(headers["HX-Trigger"])
    assert payload == {
        "task-started": {
            "id": "t1",
            "title": "Pull da imagem nginx:latest",
            "status": "running",
        }
    }
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv\Scripts\python.exe -m pytest tests/test_task_service.py -k task_started_headers -v`
Expected: FAIL — `ImportError: cannot import name 'task_started_headers'`.

- [ ] **Step 3: Implement the helper in `app/services/task_service.py`**

Adicionar `import json` no topo e, após o `dataclass TaskRecord`:

```python
def task_started_headers(record: TaskRecord) -> dict[str, str]:
    return {
        "HX-Trigger": json.dumps(
            {
                "task-started": {
                    "id": record.id,
                    "title": record.title,
                    "status": record.status,
                }
            }
        )
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv\Scripts\python.exe -m pytest tests/test_task_service.py -k task_started_headers -v`
Expected: PASS.

- [ ] **Step 5: Replace the local helper in `app/routers/docker.py`**

Importar `from app.services.task_service import TaskService, task_started_headers`, substituir `_task_started_headers(record)` por `task_started_headers(record)` nas duas rotas e remover a função local `_task_started_headers` (`app/routers/docker.py:152`).

- [ ] **Step 6: Run Docker router tests**

Run: `.venv\Scripts\python.exe -m pytest tests/test_docker_router.py -q`
Expected: PASS (todos).

- [ ] **Step 7: Commit (opcional — só com autorização)**

```bash
git add app/services/task_service.py app/routers/docker.py tests/test_task_service.py
git commit -m "refactor: share task-started HX-Trigger helper"
```

---

### Task 2: Ações de container assíncronas

**Files:**
- Modify: `app/routers/containers.py:126-145`
- Modify: `tests/test_routers.py` (substituir `test_container_action_and_logs`)

**Interfaces:**
- Consumes: `get_task_service`, `TaskService.enqueue(title, fn)`, `task_started_headers(record)` (Task 1).
- Produces: `POST /containers/{container_id}/{action}` enfileira `docker_svc.container_action(container_id, action)` para `action ∈ {start, stop, restart, remove}`, responde `200` com a lista atual e header `HX-Trigger: task-started`; ação inválida não enfileira e renderiza `error`.

- [ ] **Step 1: Write the failing tests**

No topo de `tests/test_routers.py`, adicionar imports:

```python
import json

import pytest

from app.dependencies import get_task_service
from app.services.docker_service import DockerUnavailableError
from app.services.task_service import TaskRecord
```

Adicionar o stub após `_authed_client()`:

```python
class _StubTaskService:
    def __init__(self):
        self.calls = []
        self.fns = []

    def enqueue(self, title, fn):
        self.calls.append(title)
        self.fns.append(fn)
        return TaskRecord(
            id="t-start",
            title=title,
            status="running",
            created_at="2026-12-05T12:00:00+00:00",
        )
```

Substituir `test_container_action_and_logs` por estes testes:

```python
def test_container_action_enqueues_task_and_emits_header():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post("/containers/abc123/restart")
        assert resp.status_code == 200
        assert stub.calls == ["Reiniciar container abc123"]
        payload = json.loads(resp.headers["HX-Trigger"])
        assert payload["task-started"] == {
            "id": "t-start",
            "title": "Reiniciar container abc123",
            "status": "running",
        }
        stub.fns[0]()
        mock_docker.container_action.assert_called_once_with("abc123", "restart")
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "action,label",
    [
        ("start", "Iniciar"),
        ("stop", "Parar"),
        ("restart", "Reiniciar"),
        ("remove", "Remover"),
    ],
)
def test_container_action_titles(action, label):
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post(f"/containers/abcdef1234567890/{action}")
        assert resp.status_code == 200
        assert stub.calls == [f"{label} container abcdef123456"]
    finally:
        app.dependency_overrides.clear()


def test_container_action_invalid_does_not_enqueue():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post("/containers/abc123/fly")
        assert resp.status_code == 200
        assert stub.calls == []
        assert "Ação não suportada" in resp.text
        mock_docker.container_action.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_container_action_docker_unavailable_still_enqueues():
    mock_docker = MagicMock()
    mock_docker.list_containers.side_effect = DockerUnavailableError("daemon offline")
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post("/containers/abc123/start")
        assert resp.status_code == 200
        assert stub.calls == ["Iniciar container abc123"]
        assert "daemon offline" in resp.text
        assert "HX-Trigger" in resp.headers
    finally:
        app.dependency_overrides.clear()


def test_container_logs_returns_output():
    mock_docker = MagicMock()
    mock_docker.get_logs.return_value = "Server started"
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers/abc123/logs")
        assert resp.status_code == 200
        assert "Server started" in resp.text
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest tests/test_routers.py -k "container_action or container_logs" -v`
Expected: FAIL — ação ainda executa sincronamente (stub sem chamadas / header ausente).

- [ ] **Step 3: Implement in `app/routers/containers.py`**

Imports: adicionar `get_task_service` ao bloco de `app.dependencies`, importar `TaskService` de `app.services.task_service` e `task_started_headers`.

Adicionar módulo-level:

```python
_CONTAINER_ACTION_LABELS = {
    "start": "Iniciar",
    "stop": "Parar",
    "restart": "Reiniciar",
    "remove": "Remover",
}
```

Substituir `container_action` por (mantendo a assinatura de dependências e adicionando `task_svc`):

```python
@router.post("/{container_id}/{action}", response_class=HTMLResponse)
def container_action(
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
        containers = docker_svc.list_containers()
    except (ContainerNotFoundError, DockerUnavailableError, ValueError) as exc:
        if not error:
            error = str(exc)

    return templates.TemplateResponse(
        request,
        "partials/container_list.html",
        {"containers": containers, "error": error},
        headers=response_headers,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest tests/test_routers.py -k "container_action or container_logs" -v`
Expected: PASS (6 passed).

- [ ] **Step 5: Run the router suite**

Run: `.venv\Scripts\python.exe -m pytest tests/test_routers.py -q`
Expected: PASS (exceto `test_favicon_is_served`, falha pré-existente e não relacionada).

- [ ] **Step 6: Commit (opcional — só com autorização)**

```bash
git add app/routers/containers.py tests/test_routers.py
git commit -m "feat: run container actions as background tasks"
```

---

### Task 3: Deploy de Compose assíncrono

**Files:**
- Modify: `app/routers/containers.py:66-123` (ramo `action == "deploy"`)
- Modify: `app/templates/partials/container_compose.html:62,89,99`
- Modify: `tests/test_routers.py` (substituir `test_deploy_container_compose`)

**Interfaces:**
- Consumes: `ComposeService.deploy_compose(container_id, compose_content, env_content) -> tuple[bool, str]`, `TaskService.enqueue`, `task_started_headers`.
- Produces: no ramo `deploy`, enfileira título `Implantar stack do container {id_curto}` e responde `200` com `success = "Implantação iniciada em segundo plano."`, o conteúdo enviado no editor e header `HX-Trigger: task-started`. O ramo `save` não muda.

- [ ] **Step 1: Write the failing tests** (substituir `test_deploy_container_compose`)

```python
def test_deploy_container_compose_enqueues_task():
    mock_compose = MagicMock()
    mock_compose.deploy_compose.return_value = (True, "Container webstack-web-1 Started")
    stub = _StubTaskService()
    content = "services:\n  web:\n    image: nginx:alpine\n"
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post(
            "/containers/c_123/compose",
            data={"compose_content": content, "env_content": "", "action": "deploy"},
        )
        assert resp.status_code == 200
        assert "Implantação iniciada em segundo plano." in resp.text
        assert "image: nginx:alpine" in resp.text
        assert stub.calls == ["Implantar stack do container c_123"]
        payload = json.loads(resp.headers["HX-Trigger"])
        assert payload["task-started"]["id"] == "t-start"
        mock_compose.deploy_compose.assert_not_called()
        stub.fns[0]()
        mock_compose.deploy_compose.assert_called_once()
    finally:
        app.dependency_overrides.clear()


def test_deploy_failure_raises_so_task_marks_failed():
    mock_compose = MagicMock()
    mock_compose.deploy_compose.return_value = (False, "compose up falhou")
    stub = _StubTaskService()
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post(
            "/containers/c_123/compose",
            data={
                "compose_content": "services:\n  web:\n    image: nginx:alpine\n",
                "env_content": "",
                "action": "deploy",
            },
        )
        assert resp.status_code == 200
        with pytest.raises(RuntimeError, match="compose up falhou"):
            stub.fns[0]()
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest tests/test_routers.py -k "deploy_container_compose or deploy_failure" -v`
Expected: FAIL — deploy ainda executa sincronamente; `stub.calls` vazio.

- [ ] **Step 3: Implement the async deploy branch in `app/routers/containers.py`**

No ramo `if action == "deploy":`, substituir por:

```python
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
```

Adicionar `task_svc: TaskService = Depends(get_task_service)` à assinatura de `save_or_deploy_container_compose`.

- [ ] **Step 4: Update `app/templates/partials/container_compose.html`**

O editor deve renderizar também quando `info` é `None` (deploy assíncrono), usando o conteúdo enviado:

- Linha 62: `{% if info %}` → `{% if info or compose_content is defined %}` (guard do `<form>`).
- Linha 89: `{{ info.compose_content }}` → `{{ info.compose_content if info else compose_content }}`.
- Linha 99: `{{ info.env_content or '' }}` → `{{ (info.env_content if info else env_content) or '' }}`.

Os guards dos cabeçalhos/badges (`{% if info %}` nas linhas 12, 17, 26) permanecem como estão.

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest tests/test_routers.py -k "deploy_container_compose or deploy_failure or save_container_compose or get_container_compose" -v`
Expected: PASS.

- [ ] **Step 6: Commit (opcional — só com autorização)**

```bash
git add app/routers/containers.py app/templates/partials/container_compose.html tests/test_routers.py
git commit -m "feat: deploy docker compose as a background task"
```

---

### Task 4: Evento `task-finished`, auto-refresh das listas e bump de asset

**Files:**
- Modify: `app/static/js/alpine-components.js:150-184`
- Modify: `app/templates/dashboard.html:128`
- Modify: `app/templates/docker.html:23,31`
- Modify: `app/templates/base.html:15`
- Modify: `tests/test_routers.py`

**Interfaces:**
- Consumes: `GET /tasks/state` (já existente), `GET /containers`, `GET /docker/images`.
- Produces: evento de janela `task-finished` (`detail: {id, status}`); wrappers `#container-list`/`#image-list` com `hx-trigger="task-finished from:window"` e `hx-sync="this:replace"`.

- [ ] **Step 1: Write the failing tests** (append em `tests/test_routers.py`)

```python
def test_task_notifications_dispatch_finished_event():
    js = Path("app/static/js/alpine-components.js").read_text(encoding="utf-8")
    assert 'CustomEvent("task-finished"' in js
    assert "prev === undefined" in js


def test_lists_refresh_on_task_finished():
    mock_docker = MagicMock()
    mock_docker.list_images.return_value = []
    mock_docker.list_containers.return_value = []
    mock_cache = MagicMock()
    mock_cache.list_used_images.return_value = []
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_hub_cache] = lambda: mock_cache
    try:
        client = _authed_client()
        dashboard = client.get("/")
        assert dashboard.status_code == 200
        assert 'hx-trigger="task-finished from:window"' in dashboard.text
        docker = client.get("/docker")
        assert docker.status_code == 200
        assert docker.text.count('hx-trigger="task-finished from:window"') >= 2
        assert 'hx-sync="this:replace"' in dashboard.text
        assert 'hx-sync="this:replace"' in docker.text
    finally:
        app.dependency_overrides.clear()
```

Adicionar `get_hub_cache` ao import de `app.dependencies` no teste.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest tests/test_routers.py -k "task_notifications or lists_refresh" -v`
Expected: FAIL — string `task-finished` ausente no JS e nos templates.

- [ ] **Step 3: Emit `task-finished` from the poller in `app/static/js/alpine-components.js`**

Substituir o `tasks.forEach(...)` dentro de `poll()` por:

```js
                        tasks.forEach((t) => {
                            var prev = this.seen[t.id];
                            if (prev === undefined) {
                                if (t.status === "running") {
                                    if (!this.started[t.id]) {
                                        this.started[t.id] = true;
                                        this.push("info", t.title, "Executando em segundo plano…");
                                    }
                                } else if (t.status === "completed" || t.status === "failed") {
                                    if (t.status === "completed") {
                                        this.push("success", t.title, "Concluída com sucesso.");
                                    } else {
                                        this.push("error", t.title, "A tarefa falhou.");
                                    }
                                    this.notifyFinished(t);
                                }
                            } else if (prev === "running" && t.status === "completed") {
                                this.push("success", t.title, "Concluída com sucesso.");
                                this.notifyFinished(t);
                            } else if (prev === "running" && t.status === "failed") {
                                this.push("error", t.title, "A tarefa falhou.");
                                this.notifyFinished(t);
                            }
                            this.seen[t.id] = t.status;
                        });
```

Adicionar o método, após `dismiss(key)`:

```js
                notifyFinished(task) {
                    window.dispatchEvent(
                        new CustomEvent("task-finished", {
                            detail: { id: task.id, status: task.status },
                        })
                    );
                },
```

- [ ] **Step 4: Add auto-refresh attributes to `app/templates/dashboard.html`**

No `<div id="container-list">` (linha 128), acrescentar:

```html
        <div id="container-list"
             hx-get="/containers"
             hx-trigger="task-finished from:window"
             hx-target="#container-list"
             hx-swap="innerHTML"
             hx-sync="this:replace">
```

- [ ] **Step 5: Add auto-refresh attributes to `app/templates/docker.html`**

No `<div id="image-list">` (linha 23):

```html
            <div id="image-list"
                 hx-get="/docker/images"
                 hx-trigger="task-finished from:window"
                 hx-target="#image-list"
                 hx-swap="innerHTML"
                 hx-sync="this:replace">
```

No `<div id="container-list">` (linha 31):

```html
                <div id="container-list"
                     hx-get="/containers"
                     hx-trigger="task-finished from:window"
                     hx-target="#container-list"
                     hx-swap="innerHTML"
                     hx-sync="this:replace">
```

- [ ] **Step 6: Bump the asset version in `app/templates/base.html`**

Trocar `alpine-components.js?v=2` → `alpine-components.js?v=3` (linha 15).

- [ ] **Step 7: Run tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest tests/test_routers.py -k "task_notifications or lists_refresh" -v`
Expected: PASS (2 passed).

- [ ] **Step 8: Syntax-check the JS and run the full suite**

Run: `node --check app/static/js/alpine-components.js`
Expected: exit 0 (sem saída).

Run: `.venv\Scripts\python.exe -m pytest -q`
Expected: PASS, exceto `test_favicon_is_served` (falha pré-existente e não relacionada).

- [ ] **Step 9: Manual verification** (subir a app)

- Iniciar/parar/reiniciar/remover container → toast de início imediato, toast de fim, lista atualiza sozinha.
- Deploy de Compose → mesmo ciclo; o editor mantém o conteúdo enviado.
- Ação inválida/falha forçada → sem tarefa (inválida) ou toast de falha (falha real).
- Duas ações rápidas → dois toasts, sem duplicar início; listas convergem para o estado final.

- [ ] **Step 10: Commit (opcional — só com autorização)**

```bash
git add app/static/js/alpine-components.js app/templates/dashboard.html app/templates/docker.html app/templates/base.html tests/test_routers.py
git commit -m "feat: auto-refresh lists and notify when container tasks finish"
```
