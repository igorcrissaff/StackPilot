# Peer

[![CI](https://github.com/igorcrissaff/StackPilot/actions/workflows/ci.yml/badge.svg)](https://github.com/igorcrissaff/StackPilot/actions/workflows/ci.yml)

Painel de controle leve para servidores domésticos (homelab) em Python, com foco em gerenciar containers, stacks e imagens Docker.

## Objetivos

- **Interface inspirada no Portainer**: layout moderno com sidebar de navegação escura, cards métricos de visão geral (containers running/stopped, stacks ativas, imagens locais), badges de status com pulso luminoso, barra de ações rápidas e filtro de pesquisa instantâneo.
- **Gerenciar containers Docker** localmente via socket (`/var/run/docker.sock`): listar, iniciar, parar, reiniciar, pausar/retomar, remover (individualmente ou em lote), ver logs (com filtro de linhas e timestamps), inspecionar detalhes, acompanhar estatísticas em tempo real e abrir portas publicadas como links clicáveis.
- **Gerenciar imagens Docker**: listar imagens locais, buscar no Docker Hub, baixar/atualizar tags e remover imagens (com confirmação), com cache local em SQLite para reduzir chamadas à API do Docker Hub.
- **Buscar imagens no Docker Hub e criar stacks pelo painel**: pesquisa de imagens, escolha de tag e criação em modo **Simples** (formulário com imagem, portas, volumes, variáveis de ambiente e restart) ou **Avançado** (editor `compose.yaml`), com implantação (`docker compose up -d`) direto da interface.
- **Página Docker estilo Docker Desktop** em `/docker`, com abas "Images" (imagens locais, imagens já usadas em stacks e busca no Hub) e "Containers".
- **Editar Docker Compose de cada container (estilo Dockge)**: visualizar e editar o arquivo `compose.yaml`/`docker-compose.yml` e variáveis `.env` nos modos Simples e Avançado, com validação de sintaxe YAML e de segurança, geração automática a partir de containers existentes, preservação de chaves avançadas e ação de salvar e implantar (`docker compose up -d`).
- **Métricas do Host & Histórico**: monitoramento de CPU, memória RAM, swap, disco e load em tempo real com gráficos históricos persistidos em SQLite, retenção configurável e exportação CSV.
- **Tarefas em Segundo Plano**: página dedicada para acompanhar operações longas (downloads de imagens, deploys de stacks, ações em lote) sem travar a navegação, com polling automático e reexecução de tarefas falhas.
- **Segurança e multiusuário**: perfis `admin`, `operator` e `viewer`, gerenciamento de usuários (admin), senhas com hash PBKDF2-SHA256, proteção CSRF, rate limiting no login, headers de segurança/CSP e página de auditoria de acessos e atividades.
- **Configurações**: página de ajustes (intervalo de métricas, inicialização do daemon Docker, etc.).
- **Tudo em Python**, sem Node.js/npm para o frontend, usando FastAPI + Jinja2 + HTMX + Alpine.js + Tailwind + Chart.js (servidos localmente para operar em rede local sem internet).
- **Baixo consumo de recursos**, ideal para Raspberry Pi e mini PCs.

## Arquitetura

```
app/
├── auth.py                   # Sessão, credenciais, CSRF, rate limit de login, hash PBKDF2 e guardas de perfil
├── config.py                 # Configuração via variáveis de ambiente (pydantic-settings)
├── dependencies.py           # Injeção de dependências (services e templates)
├── main.py                   # FastAPI app, middleware de segurança, login/logout e dashboard
├── routers/
│   ├── containers.py         # Containers: ações em lote/individuais, inspect, stats, logs e edição de compose
│   ├── docker.py             # Página /docker (abas Images/Containers), status do daemon, Hub, tags, criação de stacks
│   ├── metrics.py            # Métricas do host (CPU/RAM/disco), gráficos, histórico e exportação CSV
│   ├── security.py           # Gerenciamento de usuários e log de auditoria
│   ├── settings.py           # Configurações do painel e inicialização do Docker
│   └── tasks.py              # Tarefas em segundo plano (listagem, retry e estado JSON)
├── services/
│   ├── audit_service.py      # Registro e consulta de logs de auditoria (SQLite)
│   ├── compose_form.py       # Formulário Compose não-destrutivo e transição Simples/Avançado
│   ├── compose_service.py    # Gerenciamento, validação de segurança e deploy de compose/stacks (Dockge-style)
│   ├── docker_service.py     # Wrapper do docker-py (containers, imagens, inspect, stats, logs, portas)
│   ├── dockerhub_service.py  # Cliente da API do Docker Hub (busca e tags)
│   ├── hub_cache.py          # Cache SQLite de buscas/tags e imagens já usadas
│   ├── metrics_collector.py  # Coleta periódica em background e séries agregadas para gráficos
│   ├── metrics_history.py    # Persistência e consulta de histórico de métricas (SQLite)
│   ├── metrics_service.py    # Coleta de métricas do host (psutil)
│   ├── metrics_settings.py   # Configurações de métricas (intervalo de atualização)
│   ├── task_service.py       # Tarefas assíncronas em background, persistência e retry
│   └── user_service.py       # Usuários, perfis e autenticação (SQLite)
├── static/
│   ├── css/app.css
│   ├── js/alpine-components.js, alpine.min.js, app.js, chart.min.js, htmx.min.js, metrics_chart.js, tailwind*
│   ├── img/ (peer-*.png, peer-icon.png)
│   └── favicon.ico
└── templates/
    ├── audit.html, base.html, containers.html, dashboard.html, docker.html, login.html,
    │   panel_base.html, settings.html, tasks.html, users.html
    └── partials/
        ├── audit_list.html, user_list.html
        ├── container_compose.html, container_inspect.html, container_list.html,
        │   container_logs.html, container_stats.html
        ├── create_compose.html, create_result.html
        ├── docker_settings.html, docker_status.html
        ├── hub_search.html, hub_tags.html, image_list.html
        ├── metrics_settings.html, system_charts.html, system_metrics.html
        └── task_list.html
```

## Instalação e Uso

### Requisitos
- Python 3.14+
- Docker e docker-compose (ou Docker Desktop)

### Desenvolvimento local

```bash
python -m venv .venv
source .venv/Scripts/activate
pip install -e ".[dev]"
pytest
```

### Rodando com Docker

```bash
cp .env.example .env
docker compose up -d
```

Acesse `http://localhost:8000` e faça login com as credenciais de `.env`. No primeiro início, `STACKPILOT_USER`/`STACKPILOT_PASSWORD` criam o usuário administrador inicial; depois disso, usuários são gerenciados na página `/users`. O banco `./data/stackpilot.db` (volume montado em `/opt/stackpilot`) guarda cache do Docker Hub, imagens usadas, usuários, auditoria e tarefas; o histórico de métricas fica em `./data/metrics.db`.

### Rodando nativamente em WSL2

Veja [docs/deploy-wsl.md](docs/deploy-wsl.md) para rodar o Peer como processo nativo numa distro WSL2, com acesso direto ao Docker Engine.

## Documentação

A documentação completa está em `docs/`:

- [README.md](README.md) — visão geral do projeto
- [TECNOLOGIAS.md](docs/TECNOLOGIAS.md) — tecnologias e versões
- [DECISOES-TECNICAS.md](docs/DECISOES-TECNICAS.md) — decisões técnicas e trade-offs
- [PLANOS-FUTUROS.md](docs/PLANOS-FUTUROS.md) — roadmap candidato (short / medium / long term)
- [deploy-wsl.md](docs/deploy-wsl.md) — deploy nativo WSL2
- [superpowers/specs/](docs/superpowers/specs/) — specs de implementação

Página pública do projeto: [docs/pages/index.html](docs/pages/index.html)

## Configuração

Variáveis de ambiente (via `.env`):

| Variável              | Padrão        | Descrição                            |
|-----------------------|---------------|--------------------------------------|
| `STACKPILOT_USER`     | `admin`       | Usuário administrador inicial (usado apenas quando a tabela de usuários está vazia) |
| `STACKPILOT_PASSWORD` | `admin`       | Senha do administrador inicial                 |
| `SECRET_KEY`          | change-me-in-production | Chave secreta para assinatura da sessão |
| `STACKS_DIR`          | /opt/stacks   | Diretório base de stacks Compose     |
| `HUB_DB_PATH`         | /opt/stackpilot/stackpilot.db | Caminho do SQLite de cache do Docker Hub, usuários, auditoria e tarefas (fallback `./data/stackpilot.db`) |
| `METRICS_DB_PATH`     | /opt/stackpilot/metrics.db  | Caminho do SQLite de histórico de métricas do host (fallback `./data/metrics.db`) |
| `HUB_CACHE_TTL_SECONDS` | `86400`     | Validade do cache de buscas/tags do Docker Hub |
| `HUB_API_BASE`        | `https://hub.docker.com` | Base da API do Docker Hub       |
| `HUB_REQUEST_TIMEOUT_SECONDS` | `10.0` | Timeout das chamadas ao Docker Hub |
| `COMPOSE_UP_TIMEOUT_SECONDS` | `600`  | Timeout do `docker compose up -d` ao criar stack |
| `STACKPILOT_NETWORK`  | `stackpilot_net` | Rede externa anexada ao compose inicial |
| `DOCKER_HOST`         | (vazio)       | URI do Docker Engine (vazio = detecção automática; aceita `npipe://` no Windows) |
| `DOCKER_START_COMMAND` | (vazio)      | Comando usado pelo botão "Iniciar Docker" nas configurações |
| `ALLOW_CUSTOM_DOCKER_START_COMMAND` | `false` | Permite comando arbitrário em `DOCKER_START_COMMAND` |
| `ALLOW_PRIVILEGED_COMPOSE` | `false`  | Libera `privileged`, namespaces host e capabilities perigosas em compose |
| `SESSION_HTTPS_ONLY`  | `false`       | Marca o cookie de sessão como `Secure` (use atrás de HTTPS) |
| `SESSION_MAX_AGE_SECONDS` | `28800`   | Validade da sessão em segundos (8 horas) |
| `LOGIN_MAX_ATTEMPTS`  | `5`           | Tentativas de login com falha antes do bloqueio por IP |
| `LOGIN_WINDOW_SECONDS` | `60`         | Janela deslizante (segundos) do rate limiting de login |

> Em produção, defina `SECRET_KEY` forte e altere `STACKPILOT_PASSWORD`. O app emite avisos no log se os valores padrão continuarem em uso.

## Testes

```bash
pytest
```
