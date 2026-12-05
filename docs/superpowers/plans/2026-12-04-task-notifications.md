# Notificações de Tarefas (toasts flutuantes) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Exibir toasts flutuantes no canto do painel quando uma tarefa em segundo plano inicia e quando termina (sucesso/falha), usando Alpine.js e o visual atual.

**Architecture:** As respostas de `pull`/`remove` de imagem passam a carregar um header `HX-Trigger` com o evento `task-started`; um componente Alpine global escuta esse evento para o toast de início e faz polling de um novo endpoint JSON `GET /tasks/state` para detectar `running → completed/failed` e emitir o toast final. O container de toasts vive no shell `panel_base.html`.

**Tech Stack:** Python 3.14, FastAPI, Jinja2, HTMX, Alpine.js (bundled), Tailwind + `app.css`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-task-notifications-design.md`

## Global Constraints

- `requires-python = ">=3.14"`; não adicionar dependências novas.
- Idioma de toda cópia (títulos/mensagens) em pt-BR, consistente com o painel.
- Reutilizar o visual existente: card branco `rounded-xl border border-border bg-white shadow-card`, paleta de `app.css` (`--success`, `--destructive`, `--blue`, `--ink`, `--muted`).
- Não alterar o comportamento atual da página `/tasks`.
- Toasts fixos no canto inferior direito, acima da sidebar (`z-[60]`), largura máx. ~360px.
- Polling de ~2500ms; o primeiro poll apenas semeia o estado (sem replay de tarefas antigas).

## Review Focus

- Tarefa que termina rapidíssimo (antes do 2º poll): deve gerar toast de sucesso/falha, não só de início. (coberto por verificação manual no Task 3)
- Duplicação entre `task-started` (evento) e poller: um início não pode gerar dois toasts. (verificação manual no Task 3)
- Recarregar/navegar com tarefa em andamento: sem replay de tarefas antigas; conclusão posterior ainda notifica. (verificação manual no Task 3)
- Muitas tarefas rápidas em sequência: toasts empilham sem colidir chave. (verificação manual no Task 3)
- Endpoint `/tasks/state` sem autenticação não pode vazar dados. (teste no Task 1)

---

### Task 1: Endpoint JSON `GET /tasks/state`

**Files:**
- Modify: `app/routers/tasks.py`
- Test: `tests/test_tasks_router.py`

**Interfaces:**
- Consumes: `TaskService.list_tasks(limit=50) -> list[TaskRecord]`; `TaskRecord` tem `id, title, status, created_at, finished_at`.
- Produces: `GET /tasks/state` → `200` JSON `{"tasks": [{"id", "title", "status", "created_at", "finished_at"}, ...]}`; exige `require_auth`.

- [ ] **Step 1: Write the failing tests** (append ao fim de `tests/test_tasks_router.py`)

```python
def test_tasks_state_requires_auth():
    client = TestClient(app)
    resp = client.get("/tasks/state", follow_redirects=False)
    assert resp.status_code in (302, 303, 401)


def test_tasks_state_returns_json(auth_client, tmp_path):
    from app.services.task_service import TaskService, TaskRecord

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    svc._insert_task(
        TaskRecord(
            id="t1",
            title="Pull da imagem nginx:latest",
            status="running",
            created_at="2026-12-04T12:00:00+00:00",
        )
    )
    app.state.task_service = svc

    resp = auth_client.get("/tasks/state")
    assert resp.status_code == 200
    data = resp.json()
    assert data["tasks"][0]["id"] == "t1"
    assert data["tasks"][0]["title"] == "Pull da imagem nginx:latest"
    assert data["tasks"][0]["status"] == "running"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_tasks_router.py -k tasks_state -v`
Expected: FAIL — 404 (rota inexistente).

- [ ] **Step 3: Implement the endpoint in `app/routers/tasks.py`**

Adicionar `JSONResponse` ao import de respostas:
```python
from fastapi.responses import HTMLResponse, JSONResponse
```
Adicionar rota após `tasks_page`:
```python
def _task_to_dict(task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "status": task.status,
        "created_at": task.created_at,
        "finished_at": task.finished_at,
    }


@router.get("/state")
def tasks_state(
    user: str = Depends(require_auth),
    task_svc: TaskService = Depends(get_task_service),
):
    return JSONResponse({"tasks": [_task_to_dict(t) for t in task_svc.list_tasks()]})
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_tasks_router.py -k tasks_state -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add app/routers/tasks.py tests/test_tasks_router.py
git commit -m "feat: expose tasks state as JSON for notifications"
```

---

### Task 2: Header `HX-Trigger` (`task-started`) em pull/remove de imagem

**Files:**
- Modify: `app/routers/docker.py` (`_render_images`, `remove_image`, `pull_image`)
- Test: `tests/test_docker_router.py`

**Interfaces:**
- Consumes: `TaskService.enqueue(title, fn) -> TaskRecord` (id, title, status).
- Produces: nas respostas de `POST /docker/images/pull` e `POST /docker/images/remove`, header `HX-Trigger` com `{"task-started": {"id": str, "title": str, "status": "running"}}`.

- [ ] **Step 1: Write the failing test** (append em `tests/test_docker_router.py`)

```python
import json

from app.dependencies import get_task_service
from app.services.task_service import TaskRecord


class _StubTaskService:
    def enqueue(self, title, fn):
        return TaskRecord(
            id="t-start",
            title=title,
            status="running",
            created_at="2026-12-04T12:00:00+00:00",
        )


def test_pull_image_emits_task_started_header():
    mock_docker = MagicMock()
    _image_override(mock_docker)
    app.dependency_overrides[get_task_service] = lambda: _StubTaskService()
    try:
        r = _client().post("/docker/images/pull", data={"image": "nginx:alpine"})
        assert r.status_code == 200
        payload = json.loads(r.headers["HX-Trigger"])
        assert payload["task-started"]["id"] == "t-start"
        assert payload["task-started"]["status"] == "running"
        assert "nginx:alpine" in payload["task-started"]["title"]
    finally:
        app.dependency_overrides.clear()


def test_remove_image_emits_task_started_header():
    mock_docker = MagicMock()
    _image_override(mock_docker)
    app.dependency_overrides[get_task_service] = lambda: _StubTaskService()
    try:
        r = _client().post("/docker/images/remove", data={"image": "nginx:alpine"})
        assert r.status_code == 200
        payload = json.loads(r.headers["HX-Trigger"])
        assert payload["task-started"]["id"] == "t-start"
        assert "nginx:alpine" in payload["task-started"]["title"]
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_docker_router.py -k task_started_header -v`
Expected: FAIL — `KeyError: 'HX-Trigger'`.

- [ ] **Step 3: Implement the header in `app/routers/docker.py`**

`_render_images` ganha parâmetro opcional `headers` repassado ao `TemplateResponse`:
```python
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
        { ... mesmos campos ... },
        headers=headers,
    )
```
Em `remove_image` e `pull_image`, capturar o record e montar o header:
```python
    record = task_svc.enqueue(...)
    message = ...
    headers = {
        "HX-Trigger": json.dumps(
            {"task-started": {"id": record.id, "title": record.title, "status": record.status}}
        )
    }
    return _render_images(request, docker_svc, hub_cache, message=message, error=None, headers=headers)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_docker_router.py -k task_started_header -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add app/routers/docker.py tests/test_docker_router.py
git commit -m "feat: emit task-started HX-Trigger on image actions"
```

---

### Task 3: Componente Alpine, container de toasts e estilos

**Files:**
- Modify: `app/static/js/alpine-components.js`
- Modify: `app/templates/panel_base.html`
- Modify: `app/static/css/app.css`
- Modify: `app/templates/base.html` (bump de versão dos assets)
- Test: `tests/test_tasks_router.py` (assert de markup no shell)

**Interfaces:**
- Consumes: `GET /tasks/state` (Task 1), evento `task-started` (Task 2).
- Produces: componente Alpine `taskNotifications()`; container com `data-testid="task-toasts"`; classes CSS `.toast`, `.toast-info`, `.toast-success`, `.toast-error`.

- [ ] **Step 1: Write the failing test** (append em `tests/test_tasks_router.py`)

```python
def test_panel_shell_renders_toast_container(auth_client):
    resp = auth_client.get("/tasks")
    assert resp.status_code == 200
    assert 'data-testid="task-toasts"' in resp.text
    assert "taskNotifications" in resp.text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_tasks_router.py -k toast_container -v`
Expected: FAIL — marcador ausente.

- [ ] **Step 3: Implement the Alpine component in `app/static/js/alpine-components.js`**

Dentro do listener `alpine:init`, adicionar:
```js
Alpine.data("taskNotifications", function () {
    return {
        toasts: [],
        seen: {},
        initialized: false,
        seq: 0,
        timer: null,

        init() {
            this.poll();
            this.timer = setInterval(() => this.poll(), 2500);
        },

        destroy() {
            if (this.timer) {
                clearInterval(this.timer);
                this.timer = null;
            }
        },

        onTaskStarted(detail) {
            if (!detail || !detail.id) {
                return;
            }
            this.seen[detail.id] = detail.status || "running";
            this.push("info", detail.title || "Tarefa iniciada", "Executando em segundo plano…");
        },

        push(type, title, message) {
            const key = ++this.seq;
            this.toasts.push({ key, type, title, message });
            if (type !== "error") {
                setTimeout(() => this.dismiss(key), 5000);
            }
        },

        dismiss(key) {
            this.toasts = this.toasts.filter((t) => t.key !== key);
        },

        async poll() {
            try {
                const res = await fetch("/tasks/state", { headers: { Accept: "application/json" } });
                if (!res.ok) {
                    return;
                }
                const data = await res.json();
                const tasks = data.tasks || [];
                if (!this.initialized) {
                    tasks.forEach((t) => { this.seen[t.id] = t.status; });
                    this.initialized = true;
                    return;
                }
                tasks.forEach((t) => {
                    const prev = this.seen[t.id];
                    if (prev === undefined) {
                        if (t.status === "running") {
                            this.push("info", t.title, "Executando em segundo plano…");
                        }
                    } else if (prev === "running" && t.status === "completed") {
                        this.push("success", t.title, "Concluída com sucesso.");
                    } else if (prev === "running" && t.status === "failed") {
                        this.push("error", t.title, "A tarefa falhou.");
                    }
                    this.seen[t.id] = t.status;
                });
            } catch (err) {
                /* polling silencioso */
            }
        },
    };
});
```

- [ ] **Step 4: Add the toast container to `app/templates/panel_base.html`**

Antes do `</div>` final do root (após a área de conteúdo), inserir:
```html
    <div x-data="taskNotifications()"
         @task-started.window="onTaskStarted($event.detail)"
         data-testid="task-toasts"
         aria-live="polite"
         class="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(92vw,360px)] flex-col gap-3">
        <template x-for="toast in toasts" :key="toast.key">
            <div class="toast pointer-events-auto"
                 :class="{
                     'toast-info': toast.type === 'info',
                     'toast-success': toast.type === 'success',
                     'toast-error': toast.type === 'error'
                 }"
                 x-transition>
                <div class="toast-icon">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"/>
                    </svg>
                </div>
                <div class="min-w-0 flex-1">
                    <p class="toast-title" x-text="toast.title"></p>
                    <p class="toast-message" x-text="toast.message"></p>
                </div>
                <button type="button" class="toast-close" @click="dismiss(toast.key)" aria-label="Fechar notificação">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/>
                    </svg>
                </button>
            </div>
        </template>
    </div>
```

- [ ] **Step 5: Add toast styles to `app/static/css/app.css`**

Adicionar ao fim do arquivo:
```css
/* ---------------- Toasts (notificações de tarefas) ---------------- */
.toast {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    padding: 12px 14px;
    background: #ffffff;
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: 0 10px 34px rgba(17, 22, 55, .14);
}

.toast-info { border-left: 3px solid var(--blue); }
.toast-success { border-left: 3px solid var(--success); }
.toast-error { border-left: 3px solid var(--destructive); }

.toast-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border-radius: 8px;
    flex-shrink: 0;
}

.toast-info .toast-icon { background: rgba(30, 90, 174, .10); color: var(--blue); }
.toast-success .toast-icon { background: rgba(31, 169, 129, .12); color: var(--success); }
.toast-error .toast-icon { background: rgba(229, 72, 77, .12); color: var(--destructive); }

.toast-title { font-size: 13px; font-weight: 700; color: var(--ink); }
.toast-message { font-size: 12px; color: var(--muted); margin-top: 2px; }

.toast-close {
    flex-shrink: 0;
    color: var(--muted);
    transition: color .15s ease;
}

.toast-close:hover { color: var(--ink); }
```

- [ ] **Step 6: Bump asset versions in `app/templates/base.html`**

Trocar `app.css?v=4` → `app.css?v=5` e `alpine-components.js?v=1` → `alpine-components.js?v=2`.

- [ ] **Step 7: Run test to verify it passes**

Run: `pytest tests/test_tasks_router.py -k toast_container -v`
Expected: PASS.

- [ ] **Step 8: Full suite + manual verification**

Run: `pytest -v`
Expected: todos passam.

Manual (subir app e abrir `/docker`):
- Iniciar um "Baixar / Atualizar" → toast de início imediato; ao concluir → toast de sucesso.
- Remover imagem inexistente/forçada para gerar falha → toast de falha persistente até fechar.
- Recarregar a página → nenhuma tarefa antiga é re-notificada.
- Dois pulls rápidos → dois toasts, sem duplicar o mesmo início.

- [ ] **Step 9: Commit**

```bash
git add app/static/js/alpine-components.js app/templates/panel_base.html app/static/css/app.css app/templates/base.html tests/test_tasks_router.py
git commit -m "feat: add floating task notifications with Alpine.js"
```
