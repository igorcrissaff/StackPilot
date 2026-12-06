# Peer — Tecnologias & Versões

## Backend (Python)

| Tecnologia | Versão | Papel |
|---|---|---|
| **Python** | 3.14+ | Runtime principal |
| **FastAPI** | ≥0.115.0 | Framework web assíncrono, rotas, injeção de dependências |
| **Uvicorn** | ≥0.30.0 | Servidor ASGI (produção e dev) |
| **Jinja2** | ≥3.1.4 | Templates server-side (HTML + partials HTMX) |
| **Pydantic Settings** | ≥2.5.0 | Configuração via variáveis de ambiente tipadas |
| **ItsDangerous** | ≥2.2.0 | Sessão cookie assinada (auth single-admin) |
| **docker-py** | ≥7.1.0 | Cliente Python do Docker Engine (socket / compose) |
| **psutil** | ≥5.9.0 | Métricas do host (CPU, RAM, disco) |
| **httpx** | ≥0.27.0 | Cliente HTTP assíncrono (Docker Hub API) |
| **PyYAML** | ≥6.0.2 | Parse/validação de `compose.yaml` e `.env` |
| **sqlite3** (stdlib) | — | Cache de buscas/tags do Docker Hub + histórico de métricas |

## Frontend (servido estaticamente, sem build Node.js)

| Tecnologia | Versão | Papel |
|---|---|---|
| **HTMX** | 2.x (bundled) | Interatividade declarativa (partials, polling, triggers) |
| **Alpine.js** | 3.x (bundled) | Estado reativo leve (toasts, toggles, charts) |
| **Tailwind CSS** | 3.x (via `tailwind.js` local) | Utility-first CSS, dark-mode ready, sem build step |
| **Chart.js** | 4.x (bundled) | Gráficos de métricas (linha/área) no dashboard |
| **Plus Jakarta Sans / Sora / JetBrains Mono** | Google Fonts | Tipografia da landing e do painel |

## Infra & Deploy

| Item | Detalhe |
|---|---|
| **Docker Engine** | Socket local `/var/run/docker.sock` (Linux/WSL) ou `npipe://` (Windows/Docker Desktop) |
| **Docker Compose** | `docker compose up -d` para deploy de stacks criadas no painel |
| **Dockerfile** | Multi-stage (build + runtime slim) |
| **docker-compose.yml** | Orquestra StackPilot + volumes (`/opt/stacks`, `/opt/stackpilot`, socket) |
| **WSL2 nativo** | Guia em `docs/deploy-wsl.md` (systemd, acesso ao Docker Engine do Windows) |
| **GitHub Actions** | CI (lint, type-check, pytest) — `.github/workflows/ci.yml` |

## Dependências de desenvolvimento

| Pacote | Versão | Uso |
|---|---|---|
| **pytest** | ≥8.3.0 | Testes unitários e de integração (routers, services) |
| **httpx** | ≥0.27.0 | TestClient do FastAPI |

---

### Resumo em inglês / English summary

| Technology | Version | Role |
|---|---|---|
| Python | 3.14+ | Main runtime |
| FastAPI | ≥0.115.0 | Async web framework, DI, routing |
| Uvicorn | ≥0.30.0 | ASGI server |
| Jinja2 | ≥3.1.4 | Server-side templates (HTML + HTMX partials) |
| Pydantic Settings | ≥2.5.0 | Env-based typed config |
| ItsDangerous | ≥2.2.0 | Signed session cookie (single-admin auth) |
| docker-py | ≥7.1.0 | Docker Engine client (socket + compose) |
| psutil | ≥5.9.0 | Host metrics (CPU, RAM, disk) |
| httpx | ≥0.27.0 | Async HTTP client (Docker Hub API) |
| PyYAML | ≥6.0.2 | Parse/validate `compose.yaml` & `.env` |
| sqlite3 (stdlib) | — | Local cache for Docker Hub searches/tags + metrics history |
| HTMX | 2.x (bundled) | Declarative interactivity (partials, polling, triggers) |
| Alpine.js | 3.x (bundled) | Lightweight reactive state (toasts, toggles, charts) |
| Tailwind CSS | 3.x (local) | Utility-first CSS, no build step |
| Chart.js | 4.x (bundled) | Metrics charts (line/area) on dashboard |
| Docker Engine | — | Local socket (`/var/run/docker.sock` / `npipe://`) |
| Docker Compose | — | Stack deployment (`docker compose up -d`) |
| pytest | ≥8.3.0 | Unit & integration tests |