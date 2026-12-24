# Retry de tarefas com falha — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Permitir "Tentar novamente" em tarefas com falha da sessão atual, reenfileirando a mesma ação como nova tarefa.

**Architecture:** `TaskService` mantém um registry em memória `task_id → (title, callable)`; limpa ao concluir, mantém ao falhar. `retry(task_id)` reenfileira a ação como novo registro. Um endpoint POST devolve o parcial da lista com botão condicionado a `TaskRecord.retryable`.

**Tech Stack:** FastAPI, Jinja2, HTMX, SQLite, pytest.

**Spec:** `docs/superpowers/specs/2026-12-16-task-retry-design.md`

## Global Constraints

- Retry apenas em memória (não persistir ação); falhas de execuções anteriores não são retryable.
- Retry cria nova tarefa; a original permanece `failed` e deixa de ser retryable.
- Rota POST exige `require_auth` e `require_csrf`; deve ser `async def` (enqueue usa `asyncio.create_task`).
- Não oferecer retry para `running`/`completed`.
- Rodar testes com `pytest` na raiz do projeto.

## Review Focus

- `retry()` de id desconhecido ou de tarefa concluída retorna `None` e não cria tarefa.
- Falha mantém a tarefa no registry; sucesso o remove (sem vazar memória).
- POST sem token CSRF é rejeitado (403) e POST autenticado reenfileira uma nova tarefa.
- Botão "Tentar novamente" aparece somente em `failed` com `retryable=True`.
- A resposta do retry devolve o parcial `task_list.html` (não a página inteira) e o header `task-started`.

---

### Task 1: Registry de retry no `TaskService`

**Files:**
- Modify: `app/services/task_service.py` (TaskRecord; `__init__`; `enqueue`; `list_tasks`; novo `retry`)
- Test: `tests/test_task_service.py`

**Interfaces:**
- Consumes: `TaskRecord`, `enqueue`.
- Produces: `TaskRecord.retryable: bool = False`; `TaskService.retry(task_id: str) -> TaskRecord | None`.

- [ ] **Step 1: Write the failing tests** (append em `tests/test_task_service.py`)

```python
def test_retry_failed_task_enqueues_new_task(tmp_path):
    async def _run():
        svc = TaskService(tmp_path / "stackpilot.db")
        svc.init_db()

        def failing_work():
            raise RuntimeError("boom")

        original = svc.enqueue("Remover imagem quebrada", failing_work)
        await asyncio.sleep(0.05)

        tasks = svc.list_tasks()
        assert tasks[0].status == "failed"
        assert tasks[0].retryable is True

        new_record = svc.retry(original.id)
        assert new_record is not None
        assert new_record.id != original.id
        assert new_record.title == "Remover imagem quebrada"
        assert new_record.status == "running"

        await asyncio.sleep(0.05)
        assert len(svc.list_tasks()) == 2

    asyncio.run(_run())


def test_completed_task_is_not_retryable(tmp_path):
    async def _run():
        svc = TaskService(tmp_path / "stackpilot.db")
        svc.init_db()

        record = svc.enqueue("Pull da imagem nginx:latest", lambda: "ok")
        await asyncio.sleep(0.05)

        tasks = svc.list_tasks()
        assert tasks[0].status == "completed"
        assert tasks[0].retryable is False
        assert svc.retry(record.id) is None

    asyncio.run(_run())


def test_retry_unknown_task_returns_none(tmp_path):
    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    assert svc.retry("missing") is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest tests/test_task_service.py -q`
Expected: FAIL (`TaskRecord` sem `retryable`; `TaskService` sem `retry`).

- [ ] **Step 3: Implementar em `app/services/task_service.py`**

Adicionar campo ao dataclass:

```python
@dataclass
class TaskRecord:
    id: str
    title: str
    status: str
    created_at: str
    finished_at: str | None = None
    retryable: bool = False
```

No `__init__`, criar o registry:

```python
        self._retryable: dict[str, tuple[str, Callable[[], Any]]] = {}
```

Em `enqueue`, registrar a ação logo após inserir o registro:

```python
        self._retryable[record.id] = (title, fn)
```

No `_runner`, remover o vínculo no sucesso (antes ou depois de `_update_status`, tanto faz):

```python
                self._retryable.pop(record.id, None)
                self._update_status(record.id, "completed")
```

Adicionar método:

```python
    def retry(self, task_id: str) -> TaskRecord | None:
        entry = self._retryable.pop(task_id, None)
        if entry is None:
            return None
        title, fn = entry
        return self.enqueue(title, fn)
```

Em `list_tasks`, preencher `retryable` ao montar cada `TaskRecord`:

```python
                retryable=row["id"] in self._retryable,
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest tests/test_task_service.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/services/task_service.py tests/test_task_service.py
git commit -m "feat: add in-session retry registry to TaskService"
```

---

### Task 2: Endpoint POST `/tasks/{id}/retry` e botão na lista

**Files:**
- Modify: `app/routers/tasks.py` (imports; rota de retry)
- Modify: `app/templates/partials/task_list.html` (botão condicional)
- Test: `tests/test_tasks_router.py`

**Interfaces:**
- Consumes: `TaskService.retry`, `TaskRecord.retryable`, `task_started_headers`, `require_csrf`, `require_auth`.
- Produces: `POST /tasks/{task_id}/retry` → `partials/task_list.html` (contexto `tasks`), `HX-Trigger: task-started` quando reenfileira.

- [ ] **Step 1: Write the failing tests** (append em `tests/test_tasks_router.py`)

```python
def _retryable_failed_task(svc, task_id="t-old", title="Remover imagem quebrada"):
    from app.services.task_service import TaskRecord

    svc._insert_task(
        TaskRecord(
            id=task_id,
            title=title,
            status="failed",
            created_at="2026-12-16T12:00:00+00:00",
        )
    )
    svc._retryable[task_id] = (title, lambda: None)


def test_retry_failed_task_enqueues_new_task(auth_client, tmp_path):
    import json

    from app.auth import require_csrf
    from app.services.task_service import TaskService

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    _retryable_failed_task(svc)
    app.state.task_service = svc
    app.dependency_overrides[require_csrf] = lambda: None

    resp = auth_client.post("/tasks/t-old/retry")

    assert resp.status_code == 200
    assert "Tentar novamente" not in resp.text
    payload = json.loads(resp.headers["HX-Trigger"])
    assert payload["task-started"]["title"] == "Remover imagem quebrada"
    assert len(svc.list_tasks()) == 2


def test_retry_unknown_task_returns_current_list(auth_client, tmp_path):
    from app.auth import require_csrf
    from app.services.task_service import TaskService

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    app.state.task_service = svc
    app.dependency_overrides[require_csrf] = lambda: None

    resp = auth_client.post("/tasks/missing/retry")

    assert resp.status_code == 200
    assert "HX-Trigger" not in resp.headers


def test_retry_requires_csrf(auth_client, tmp_path):
    from app.services.task_service import TaskService

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    _retryable_failed_task(svc)
    app.state.task_service = svc

    resp = auth_client.post("/tasks/t-old/retry")

    assert resp.status_code == 403


def test_task_list_shows_retry_button_only_for_retryable_failed(auth_client, tmp_path):
    from app.services.task_service import TaskService, TaskRecord

    svc = TaskService(tmp_path / "stackpilot.db")
    svc.init_db()
    _retryable_failed_task(svc, task_id="t-retry")
    svc._insert_task(
        TaskRecord(
            id="t-stale",
            title="Falha antiga",
            status="failed",
            created_at="2026-12-15T12:00:00+00:00",
        )
    )
    app.state.task_service = svc

    resp = auth_client.get("/tasks/list")

    assert resp.status_code == 200
    assert resp.text.count("Tentar novamente") == 1
    assert 'hx-post="/tasks/t-retry/retry"' in resp.text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest tests/test_tasks_router.py -q`
Expected: FAIL (rota inexistente → 405/404; sem botão no parcial).

- [ ] **Step 3: Implementar a rota em `app/routers/tasks.py`**

Imports:

```python
from app.auth import require_auth, require_csrf
from app.services.task_service import TaskService, task_started_headers
```

Adicionar rota (após `tasks_list_partial`, antes de `_task_to_dict`):

```python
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
):
    record = task_svc.retry(task_id)
    tasks = task_svc.list_tasks()
    headers = task_started_headers(record) if record is not None else None
    return templates.TemplateResponse(
        request,
        "partials/task_list.html",
        {"tasks": tasks},
        headers=headers,
    )
```

- [ ] **Step 4: Implementar o botão em `app/templates/partials/task_list.html`**

Envolver o selo de status e o botão num container; para `failed` retryable, renderizar o botão:

```html
        <div class="flex items-center gap-2">
            {% if task.status == "running" %}
            <span class="seal seal-info">Em andamento</span>
            {% elif task.status == "completed" %}
            <span class="seal seal-success">Concluída</span>
            {% else %}
            <span class="seal seal-destructive">Falhou</span>
            {% if task.retryable %}
            <button type="button"
                    hx-post="/tasks/{{ task.id }}/retry"
                    hx-target="#task-list-container"
                    hx-swap="innerHTML"
                    class="btn btn-outline btn-sm">Tentar novamente</button>
            {% endif %}
            {% endif %}
        </div>
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest tests/test_tasks_router.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add app/routers/tasks.py app/templates/partials/task_list.html tests/test_tasks_router.py
git commit -m "feat: add retry action for failed tasks"
```

---

### Task 3: Verificação da suíte completa

**Files:**
- Test: `tests/`

- [ ] **Step 1: Rodar a suíte completa**

Run: `.venv\Scripts\python.exe -m pytest -q`
Expected: todos os testes passam.

- [ ] **Step 2: Commit (se houver ajuste residual)**

```bash
git add -A
git commit -m "test: verify task retry integration"
```
