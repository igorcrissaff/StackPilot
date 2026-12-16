# Página dedicada de Containers — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mover a tabela de containers do dashboard para uma página dedicada `/containers`, deixando o dashboard só com métricas.

**Architecture:** Rota GET `/containers` renderiza o novo template `containers.html` (estende `panel_base.html`) reaproveitando o parcial `partials/container_list.html`; o parcial muda para `GET /containers/list`. Dashboard perde apenas a seção da tabela; sidebar e aba Containers de `/docker` são redirecionadas para a nova rota.

**Tech Stack:** FastAPI, Jinja2, HTMX, Alpine.js, pytest.

**Spec:** `docs/superpowers/specs/2026-12-16-dedicated-containers-page-design.md`

## Global Constraints

- Não alterar endpoints de ação existentes: `/containers/{id}/start|stop|restart|remove|compose|logs`.
- Manter os cards-KPI, métricas do servidor e gráficos do dashboard intactos.
- `GET /containers` → página completa; `GET /containers/list` → parcial.
- Atualizar todo `hx-get="/containers"` para `hx-get="/containers/list"` onde o alvo é o parcial.
- Rodar testes com `pytest` a partir da raiz do projeto.

## Review Focus

- `GET /containers/list` não deve renderizar o shell da aplicação (sem `<aside>`), só a lista.
- `GET /containers` exige autenticação e não deve expor a tabela sem sessão válida.
- Docker indisponível em `GET /containers` deve renderizar a página com o alerta de erro, sem 500.
- A aba Containers de `/docker` deve continuar atualizando via `/containers/list`.
- O dashboard não deve mais conter `id="containers-section"`.

---

### Task 1: Página `/containers` e parcial `/containers/list`

**Files:**
- Modify: `app/routers/containers.py:45-61` (renomear GET parcial, adicionar GET página)
- Create: `app/templates/containers.html`
- Test: `tests/test_routers.py` (novos testes ao final do arquivo)

**Interfaces:**
- Consumes: `templates`, `get_docker_service`, `DockerUnavailableError`, `require_auth`; parcial `partials/container_list.html` (contrato existente: recebe `containers`, `error`).
- Produces: `GET /containers` → `containers.html` com contexto `user`, `containers`, `error`, `docker_online`, `stacks_count`; `GET /containers/list` → `partials/container_list.html` com `containers`, `error`.

- [ ] **Step 1: Write the failing tests** (append ao fim de `tests/test_routers.py`)

```python
def test_containers_page_renders_list():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = [
        ContainerInfo(id="1234567890ab", short_id="1234567890ab", name="web", image="nginx:latest", status="running", stack="site")
    ]
    mock_docker.is_available.return_value = True
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers")
        assert resp.status_code == 200
        assert 'id="containers-section"' in resp.text
        assert 'hx-get="/containers/list"' in resp.text
        assert "web" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_containers_list_partial_has_no_page_shell():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = [
        ContainerInfo(id="1234567890ab", short_id="1234567890ab", name="web", image="nginx:latest", status="running")
    ]
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers/list")
        assert resp.status_code == 200
        assert "web" in resp.text
        assert "<aside" not in resp.text
    finally:
        app.dependency_overrides.clear()


def test_containers_page_handles_docker_unavailable():
    mock_docker = MagicMock()
    mock_docker.list_containers.side_effect = DockerUnavailableError("daemon offline")
    mock_docker.is_available.return_value = False
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers")
        assert resp.status_code == 200
        assert "daemon offline" in resp.text
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_routers.py::test_containers_page_renders_list tests/test_routers.py::test_containers_list_partial_has_no_page_shell tests/test_routers.py::test_containers_page_handles_docker_unavailable -v`
Expected: FAIL (rota `/containers` ainda devolve o parcial; `/containers/list` e `containers.html` não existem).

- [ ] **Step 3: Implementar as rotas em `app/routers/containers.py`**

Trocar o decorator do handler existente `list_containers` de `@router.get("")` para `@router.get("/list")` (corpo inalterado). Adicionar, antes dele ou depois, a rota da página:

```python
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
```

- [ ] **Step 4: Criar `app/templates/containers.html`**

```html
{% extends "panel_base.html" %}
{% set active_page = 'containers' %}
{% set page_title = 'Containers' %}
{% set page_sub = 'Ciclo de vida, logs e arquivos Docker Compose' %}
{% block panel_content %}
<main class="w-full view-enter">
    <section id="containers-section" class="rounded-xl border border-border bg-white p-5 sm:p-6 shadow-card">
        <div class="flex flex-wrap items-center justify-between gap-3 mb-4 pb-3 border-b border-border">
            <div>
                <h2 class="text-[15.5px] font-bold text-ink">Instâncias Docker</h2>
                <p class="text-[12px] text-muted">Gerenciamento de ciclo de vida, logs e arquivos Docker Compose.</p>
            </div>
            <button type="button"
                    hx-get="/containers/list"
                    hx-target="#container-list"
                    hx-swap="innerHTML"
                    class="btn btn-outline btn-sm">
                <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" stroke-width="2">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/>
                </svg>
                Atualizar
            </button>
        </div>

        <div id="container-list"
             hx-get="/containers/list"
             hx-trigger="task-finished from:window"
             hx-target="#container-list"
             hx-swap="innerHTML"
             hx-sync="this:replace">
            {% include "partials/container_list.html" %}
        </div>

        <div id="container-compose" class="mt-4"></div>
        <div id="container-logs" class="mt-4"></div>
    </section>
</main>
{% endblock %}
```

Note: o parcial usa `error` e `containers`; o include herda essas variáveis do contexto da página.

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_routers.py::test_containers_page_renders_list tests/test_routers.py::test_containers_list_partial_has_no_page_shell tests/test_routers.py::test_containers_page_handles_docker_unavailable -v`
Expected: PASS (3 passed)

- [ ] **Step 6: Commit**

```bash
git add app/routers/containers.py app/templates/containers.html tests/test_routers.py
git commit -m "feat: add dedicated containers page and list partial endpoint"
```

---

### Task 2: Dashboard sem tabela, sidebar e `/docker` para a nova página

**Files:**
- Modify: `app/templates/dashboard.html:108-139` (remover seção Containers)
- Modify: `app/templates/panel_base.html:85,112` (links do sidebar)
- Modify: `app/templates/docker.html:37` (`hx-get` da lista)
- Test: `tests/test_routers.py:94-113,351-370` (ajustar expectativas)

**Interfaces:**
- Consumes: `GET /containers/list` de Task 1; parcial `container_list.html`.
- Produces: dashboard sem `#containers-section`; shell com item "Containers" ativo em `/containers`.

- [ ] **Step 1: Atualizar os testes existentes**

Em `test_dashboard_renders_containers_and_images_metric`, trocar a asserção do nome do container por ausência da tabela no dashboard e presença na nova página:

```python
        resp = _authed_client().get("/")
        assert resp.status_code == 200
        assert "Compose Stacks" in resp.text
        assert "Imagens" in resp.text
        assert 'id="containers-section"' not in resp.text
        assert "jellyfin" not in resp.text
```

Em `test_lists_refresh_on_task_finished`, apontar a verificação para `/containers` em vez do dashboard:

```python
        client = _authed_client()
        containers_page = client.get("/containers")
        assert containers_page.status_code == 200
        assert 'hx-trigger="task-finished from:window"' in containers_page.text
        assert 'hx-sync="this:replace"' in containers_page.text
        docker = client.get("/docker")
        assert docker.status_code == 200
        assert docker.text.count('hx-trigger="task-finished from:window"') >= 2
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_routers.py::test_dashboard_renders_containers_and_images_metric tests/test_routers.py::test_lists_refresh_on_task_finished -v`
Expected: FAIL (dashboard ainda contém a seção; `/docker` ainda usa `/containers`).

- [ ] **Step 3: Remover a seção do dashboard**

Em `app/templates/dashboard.html`, apagar o bloco `<!-- Containers -->` até `</section>` (linhas 108-139), mantendo `<main>` e os blocos `scripts`.

- [ ] **Step 4: Atualizar sidebar**

Em `app/templates/panel_base.html`:
- Link "Containers" (linha ~85): trocar `href="/#containers-section"` por `href="/containers"` e a classe para `nav-item {% if current_page == 'containers' %}active{% endif %}`.
- Link "Compose Stacks" (linha ~112): trocar `href="/#containers-section"` por `href="/containers"`.
- Manter os atributos `@click="closeMobileSidebar()"` exatamente como estão.

- [ ] **Step 5: Atualizar `hx-get` na aba Containers de `/docker`**

Em `app/templates/docker.html`, trocar `hx-get="/containers"` (linha ~37) por `hx-get="/containers/list"`.

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_routers.py::test_dashboard_renders_containers_and_images_metric tests/test_routers.py::test_lists_refresh_on_task_finished -v`
Expected: PASS (2 passed)

- [ ] **Step 7: Commit**

```bash
git add app/templates/dashboard.html app/templates/panel_base.html app/templates/docker.html tests/test_routers.py
git commit -m "feat: move container table off dashboard to dedicated page"
```

---

### Task 3: Verificação da suíte completa

**Files:**
- Test: toda a pasta `tests/`

- [ ] **Step 1: Rodar a suíte completa**

Run: `pytest -q`
Expected: todos os testes passam (0 failed).

- [ ] **Step 2: Confirmar ausência de referências obsoletas à seção no dashboard**

Run: `Select-String -Path app\templates\dashboard.html -Pattern "containers-section|hx-get=\"/containers\"` 
Expected: nenhum resultado.

- [ ] **Step 3: Commit (se houve ajuste residual)**

```bash
git add -A
git commit -m "test: verify dedicated containers page integration"
```
