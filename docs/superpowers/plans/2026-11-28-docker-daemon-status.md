# Docker Daemon Status + Start Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Permitir iniciar o daemon do Docker em Configurações e mostrar, ao vivo no painel, se o daemon está ativo.

**Architecture:** O status é lido por `DockerService.is_available()` e exposto por um endpoint `GET /docker/status` que devolve um fragmento Datastar com o sinal `dockerOnline`. Um nó oculto em `panel_base.html` faz polling a cada 5s e os selos do painel reagem a `$dockerOnline`. O card de Configurações faz seu próprio polling e contém o botão de iniciar, que chama `DockerService.start_daemon()`.

**Tech Stack:** FastAPI, Jinja2, Datastar, docker-py, pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-docker-daemon-status-design.md`

## Global Constraints

- Sem novas dependências.
- Manter o padrão Datastar + Jinja já usado (`data-on:click`, `data-show`, `data-signals`, `data-on-interval__duration.Xs`, `datastar_headers`).
- `docker_host` passa a aceitar vazio; vazio significa "usar `docker.from_env()`".
- Status exibido deve refletir o daemon real, nunca texto fixo.
- Rotas síncronas longas: `start_daemon` não deve bloquear mais que ~20s e deve retornar mensagem de "iniciando" quando o daemon ainda não subiu.

## Review Focus

- Daemon offline no carregamento da página: painel deve mostrar "Docker parado" e não lançar exceção.
- Windows/Docker Desktop: conexão via `npipe` (não `tcp://localhost:2375`).
- Docker Desktop lento para subir: iniciar deve reportar sucesso/"iniciando", não falha falsa.
- Polling do card de Configurações pode sobrescrever a mensagem do botão em até 5s (aceitável).
- Selos em páginas diferentes (topbar, sidebar, dashboard) devem refletir o mesmo sinal.

---

### Task 1: Detecção de host e disponibilidade

**Files:**
- Modify: `app/config.py:21`
- Modify: `app/services/docker_service.py:56-65` e `:174-181`
- Create: `tests/test_docker_service.py`

**Interfaces:**
- Consumes: nada.
- Produces: `DockerService.is_available() -> bool` (já existe), `DockerService._get_client()` usa `docker.from_env()` quando `settings.docker_host == ""`.

- [ ] **Step 1: Write the failing tests**

```python
from types import SimpleNamespace
from unittest.mock import MagicMock

from docker.errors import DockerException

import app.services.docker_service as mod


def test_get_client_uses_from_env_when_host_empty(monkeypatch):
    sentinel = MagicMock()
    monkeypatch.setattr(mod.docker, "from_env", lambda: sentinel)
    monkeypatch.setattr("app.config.get_settings", lambda: SimpleNamespace(docker_host=""))
    svc = mod.DockerService()
    assert svc._get_client() is sentinel


def test_get_client_uses_base_url_when_host_set(monkeypatch):
    sentinel = MagicMock()
    captured = {}
    def fake_client(base_url):
        captured["base_url"] = base_url
        return sentinel
    monkeypatch.setattr(mod.docker, "DockerClient", fake_client)
    monkeypatch.setattr(
        "app.config.get_settings",
        lambda: SimpleNamespace(docker_host="unix:///var/run/docker.sock"),
    )
    svc = mod.DockerService()
    assert svc._get_client() is sentinel
    assert captured["base_url"] == "unix:///var/run/docker.sock"


def test_is_available_false_on_error():
    fake = MagicMock()
    fake.ping.side_effect = DockerException("down")
    assert mod.DockerService(client=fake).is_available() is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_docker_service.py -v`
Expected: FAIL (from_env não é usado / host fixo `tcp://localhost:2375`).

- [ ] **Step 3: Implement**

Em `app/config.py`, trocar a linha do host para:

```python
docker_host: str = ""
```

Em `DockerService._get_client` (app/services/docker_service.py), usar:

```python
def _get_client(self) -> docker.DockerClient:
    if self._client is not None:
        return self._client
    try:
        from app.config import get_settings
        settings = get_settings()
        if settings.docker_host:
            self._client = docker.DockerClient(base_url=settings.docker_host)
        else:
            self._client = docker.from_env()
        return self._client
    except DockerException as exc:
        raise DockerUnavailableError(f"Docker daemon unavailable: {exc}") from exc
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_docker_service.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/config.py app/services/docker_service.py tests/test_docker_service.py
git commit -m "feat: detect docker host with from_env fallback"
```

---

### Task 2: Endpoint de status ao vivo

**Files:**
- Create: `app/templates/partials/docker_status.html`
- Modify: `app/routers/docker.py` (adicionar rota)
- Create: `tests/test_docker_status.py`

**Interfaces:**
- Consumes: `DockerService.is_available() -> bool`; `datastar_headers(selector: str, mode: str = "outer")`.
- Produces: `GET /docker/status` → renderiza `partials/docker_status.html` (painel) ou `partials/docker_settings.html` (quando `context=settings`). O fragmento do painel contém `id="docker-status-source"`, `data-on-interval__duration.5s="@get('/docker/status')"` e `data-signals` com `dockerOnline`.

- [ ] **Step 1: Write the failing tests**

```python
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.dependencies import get_docker_service
from app.main import app


def _client():
    c = TestClient(app)
    c.post("/login", data={"username": "admin", "password": "admin"})
    return c


def test_status_online_patches_source():
    mock = MagicMock()
    mock.is_available.return_value = True
    app.dependency_overrides[get_docker_service] = lambda: mock
    try:
        r = _client().get("/docker/status")
        assert r.status_code == 200
        assert r.headers["datastar-selector"] == "#docker-status-source"
        assert "dockerOnline" in r.text
        assert "true" in r.text
    finally:
        app.dependency_overrides.clear()


def test_status_settings_context_patches_card():
    mock = MagicMock()
    mock.is_available.return_value = False
    app.dependency_overrides[get_docker_service] = lambda: mock
    try:
        r = _client().get("/docker/status?context=settings")
        assert r.status_code == 200
        assert r.headers["datastar-selector"] == "#docker-settings"
        assert "Docker parado" in r.text
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_docker_status.py -v`
Expected: FAIL (404 para `/docker/status`).

- [ ] **Step 3: Implement**

Criar `app/templates/partials/docker_status.html`:

```html
<div id="docker-status-source"
     data-on-interval__duration.5s="@get('/docker/status')"
     data-signals='{{ {"dockerOnline": docker_online|default(false)}|tojson }}'></div>
```

Em `app/routers/docker.py`, adicionar import de `Query` se necessário e a rota:

```python
@router.get("/docker/status", response_class=HTMLResponse)
def docker_status(
    request: Request,
    context: str = "",
    user: str = Depends(require_auth),
    docker_svc: DockerService = Depends(get_docker_service),
):
    docker_online = bool(docker_svc.is_available())
    if context == "settings":
        return templates.TemplateResponse(
            request,
            "partials/docker_settings.html",
            {"docker_online": docker_online, "docker_message": None, "docker_error": None},
            headers=datastar_headers("#docker-settings"),
        )
    return templates.TemplateResponse(
        request,
        "partials/docker_status.html",
        {"docker_online": docker_online},
        headers=datastar_headers("#docker-status-source"),
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_docker_status.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/routers/docker.py app/templates/partials/docker_status.html tests/test_docker_status.py
git commit -m "feat: add live docker status endpoint"
```

---

### Task 3: Passar `docker_online` para todas as páginas do painel

**Files:**
- Modify: `app/main.py:99-158` (dashboard)
- Modify: `app/routers/docker.py:49-74` (docker_page)
- Modify: `app/routers/tasks.py` (tasks_page + dependência)
- Modify: `app/routers/settings.py:30-49` (já passa; manter)

**Interfaces:**
- Consumes: `DockerService.is_available() -> bool`.
- Produces: contexto Jinja com `docker_online: bool` em `dashboard.html`, `docker.html`, `tasks.html`, `settings.html`.

- [ ] **Step 1: Write the failing test**

Adicionar em `tests/test_docker_status.py`:

```python
def test_dashboard_exposes_docker_signal():
    mock = MagicMock()
    mock.is_available.return_value = True
    mock.list_containers.return_value = []
    mock.list_images.return_value = []
    app.dependency_overrides[get_docker_service] = lambda: mock
    try:
        r = _client().get("/")
        assert r.status_code == 200
        assert "dockerOnline" in r.text
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_docker_status.py::test_dashboard_exposes_docker_signal -v`
Expected: FAIL (`dockerOnline` ausente).

- [ ] **Step 3: Implement**

Em `app/main.py` (dashboard), após os blocos de containers/imagens, adicionar `docker_online = bool(docker_svc.is_available())` e incluir `"docker_online": docker_online` no contexto do `TemplateResponse`.

Em `app/routers/docker.py` (`docker_page`), adicionar `docker_online = bool(docker_svc.is_available())` e incluir no contexto.

Em `app/routers/tasks.py`, adicionar dependência:
```python
docker_svc: DockerService = Depends(get_docker_service),
```
importar `get_docker_service` e `DockerService`, calcular `docker_online = bool(docker_svc.is_available())` e incluir no contexto.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_docker_status.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/main.py app/routers/docker.py app/routers/tasks.py app/routers/settings.py
git commit -m "feat: pass docker status to panel pages"
```

---

### Task 4: Selos reativos no painel

**Files:**
- Modify: `app/templates/panel_base.html:2-4` (div raiz), `:112-115` (rodapé sidebar), `:167-171` (topbar)
- Modify: `app/templates/dashboard.html:51-62` (KPI Endpoint)
- Test: `tests/test_docker_status.py`

**Interfaces:**
- Consumes: sinal `$dockerOnline` definido por `partials/docker_status.html`.
- Produces: marcadores com `data-show="$dockerOnline"` / `data-show="!$dockerOnline"`; nenhum texto fixo "Conectado ao Docker"/"Docker online" permanente.

- [ ] **Step 1: Write the failing test**

```python
def test_panel_uses_reactive_status():
    mock = MagicMock()
    mock.is_available.return_value = False
    mock.list_containers.return_value = []
    mock.list_images.return_value = []
    app.dependency_overrides[get_docker_service] = lambda: mock
    try:
        r = _client().get("/")
        assert r.status_code == 200
        assert "docker-status-source" in r.text
        assert "$dockerOnline" in r.text
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_docker_status.py::test_panel_uses_reactive_status -v`
Expected: FAIL (`docker-status-source` ausente).

- [ ] **Step 3: Implement**

Em `panel_base.html`, incluir no início do bloco `content` (antes do `flex h-screen`):

```html
{% include "partials/docker_status.html" %}
```

No rodapé da sidebar, substituir o bloco fixo por:

```html
<div class="flex items-center gap-2 text-[11px]">
    <span class="status-dot bg-teal" data-show="$dockerOnline"></span>
    <span class="status-dot bg-destructive" data-show="!$dockerOnline"></span>
    <span class="text-side-ink" data-show="$dockerOnline">Conectado ao Docker</span>
    <span class="text-side-ink" data-show="!$dockerOnline">Docker parado</span>
</div>
```

Na topbar, substituir o selo fixo por:

```html
<span class="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold" data-show="$dockerOnline">
    <span class="status-dot bg-teal"></span>
    Docker online
</span>
<span class="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[rgba(229,72,77,.12)] text-destructive" data-show="!$dockerOnline">
    <span class="status-dot bg-destructive"></span>
    Docker parado
</span>
```

Em `dashboard.html` (KPI Endpoint), substituir `<div class="mt-2"><span class="seal seal-success">Conectado</span></div>` por:

```html
<div class="mt-2">
    <span class="seal seal-success" data-show="$dockerOnline">Conectado</span>
    <span class="seal seal-destructive" data-show="!$dockerOnline">Docker parado</span>
</div>
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_docker_status.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/templates/panel_base.html app/templates/dashboard.html tests/test_docker_status.py
git commit -m "feat: show live docker status across panel"
```

---

### Task 5: Polling e robustez do card de Configurações / iniciar daemon

**Files:**
- Modify: `app/templates/partials/docker_settings.html:1`
- Modify: `app/services/docker_service.py:183-239` (`start_daemon`)
- Test: `tests/test_docker_service.py`

**Interfaces:**
- Consumes: `DockerService.is_available() -> bool`.
- Produces: `start_daemon(custom_cmd: str | None = None) -> tuple[bool, str]` continua com a mesma assinatura; retorna sucesso + mensagem "iniciando" quando o comando foi disparado mas o daemon ainda não respondeu.

- [ ] **Step 1: Write the failing tests**

Adicionar em `tests/test_docker_service.py`:

```python
def test_start_daemon_already_running():
    fake = MagicMock()
    fake.ping.return_value = True
    ok, msg = mod.DockerService(client=fake).start_daemon()
    assert ok is True
    assert "já está em execução" in msg
```

- [ ] **Step 2: Run test to verify it fails (se ainda não passa) e então implementa**

Run: `python -m pytest tests/test_docker_service.py::test_start_daemon_already_running -v`
Expected: PASS já no estado atual; serve de guarda de regressão.

- [ ] **Step 3: Implement**

Em `docker_settings.html`, adicionar ao `<div id="docker-settings" ...>`:

```html
data-on-interval__duration.5s="@get('/docker/status?context=settings')"
```

Em `start_daemon`:
- Reordenar o Windows para tentar o Docker Desktop antes de `Start-Service docker`:
```python
docker_desktop = r"C:\Program Files\Docker\Docker\Docker Desktop.exe"
if os.path.exists(docker_desktop):
    commands_to_try.append([docker_desktop])
commands_to_try.append(["powershell", "-NoProfile", "-Command", "Start-Service docker -ErrorAction SilentlyContinue"])
commands_to_try.append(["net", "start", "docker"])
```
- Guardar se algum comando retornou `0` (`launched = True`).
- Substituir o loop de espera (8×0.5s) por espera limitada com saída antecipada:
```python
launched = False
# ... dentro do loop de comandos, ao retornar 0: launched = True; break

self._client = None
for _ in range(40):
    time.sleep(0.5)
    if self.is_available():
        return True, "Daemon do Docker iniciado com sucesso!"

if launched:
    return True, "Comando de inicialização disparado. O Docker pode levar alguns segundos para ficar pronto."

detail = " | ".join(errors) if errors else "Nenhum comando de inicialização suportado foi encontrado no host."
return False, (
    f"Não foi possível iniciar o Docker automaticamente ({detail}). "
    "No Linux/WSL, execute 'sudo systemctl start docker' no host ou configure permissão sudo sem senha para o usuário."
)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_docker_service.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add app/services/docker_service.py app/templates/partials/docker_settings.html tests/test_docker_service.py
git commit -m "feat: poll docker settings and harden daemon start"
```

---

### Task 6: Verificação final

**Files:** nenhum novo.

- [ ] **Step 1: Rodar a suíte completa**

Run: `python -m pytest -v`
Expected: PASS em todos os testes (incluindo os antigos de `tests/test_routers.py`).

- [ ] **Step 2: Conferir que não sobrou status fixo**

Run: `python -m pytest tests/test_docker_status.py tests/test_docker_service.py -v`
Expected: PASS.

- [ ] **Step 3: Commit (se houver ajustes)**

```bash
git add -A
git commit -m "test: verify docker status feature"
```
