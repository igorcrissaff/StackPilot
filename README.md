# Peer

[![CI](https://github.com/igorcrissaff/StackPilot/actions/workflows/ci.yml/badge.svg)](https://github.com/igorcrissaff/StackPilot/actions/workflows/ci.yml)

Painel de controle leve para servidores domésticos (homelab) em Python, com foco em gerenciar containers, stacks e imagens Docker.

## Objetivos

- **Interface inspirada no Portainer**: layout moderno com sidebar de navegação escura, cards métricos de visão geral (containers running/stopped, stacks ativas, imagens locais), badges de status com pulso luminoso, barra de ações rápidas e filtro de pesquisa instantâneo.
- **Gerenciar containers Docker** localmente via socket (`/var/run/docker.sock`): listar, iniciar, parar, reiniciar, remover e ver logs.
- **Gerenciar imagens Docker**: listar imagens locais, buscar no Docker Hub, baixar/atualizar tags e remover imagens (com confirmação), com cache local em SQLite para reduzir chamadas à API do Docker Hub.
- **Buscar imagens no Docker Hub e criar stacks pelo painel**: pesquisa de imagens, escolha de tag e criação em modo **Simples** (formulário com imagem, portas, volumes, variáveis de ambiente e restart) ou **Avançado** (editor `compose.yaml`), com implantação (`docker compose up -d`) direto da interface.
- **Página Docker estilo Docker Desktop** em `/docker`, com abas "Images" (imagens locais, imagens já usadas em stacks e busca no Hub) e "Containers".
- **Editar Docker Compose de cada container (estilo Dockge)**: visualizar e editar o arquivo `compose.yaml`/`docker-compose.yml` e variáveis `.env` nos modos Simples e Avançado, com validação de sintaxe YAML, geração automática a partir de containers existentes, preservação de chaves avançadas e ação de salvar e implantar (`docker compose up -d`).
- **Métricas do Host & Histórico**: monitoramento de CPU, memória RAM e disco em tempo real com gráficos históricos persistidos em SQLite e retenção configurável.
- **Tarefas em Segundo Plano**: página dedicada para acompanhar operações longas (downloads de imagens, deploys de stacks) sem travar a navegação, com polling automático.
- **Configurações**: página de ajustes (intervalo de métricas, retenção de histórico, etc.).
- **Tudo em Python**, sem Node.js/npm para o frontend, usando FastAPI + Jinja2 + HTMX + Alpine.js + Tailwind + Chart.js (servidos localmente para operar em rede local sem internet).
- **Baixo consumo de recursos**, ideal para Raspberry Pi e mini PCs.
- **Autenticação simples** de único administrador via sessão cookie assinada.

## Arquitetura

```
app/
├── auth.py                   # Verificação de credenciais e decorator de autenticação
├── config.py                 # Configuração via variáveis de ambiente (pydantic-settings)
├── dependencies.py           # Injeção de dependências (services)
├── main.py                   # FastAPI app, rotas de login/logout/dashboard
├── routers/
│   ├── containers.py         # Rotas HTMX para containers, logs e edição de compose
│   ├── docker.py             # Página /docker (abas Images/Containers), busca no Hub, tags, criação de stacks
│   ├── metrics.py            # Métricas do host (CPU/RAM/disco), gráficos, histórico
│   ├── settings.py           # Configurações do painel
│   └── tasks.py              # Tarefas em segundo plano (downloads, deploys)
├── services/
│   ├── compose_form.py        # Formulário Compose não-destrutivo e transição Simples/Avançado
│   ├── compose_service.py    # Gerenciamento, validação e deploy de compose/stacks (Dockge-style)
│   ├── docker_service.py     # Wrapper do docker-py com tratamento de erros
│   ├── dockerhub_service.py  # Cliente da API do Docker Hub (busca e tags)
│   ├── hub_cache.py          # Cache SQLite de buscas/tags e imagens já usadas
│   ├── metrics_service.py    # Coleta e agregação de métricas do host (psutil)
│   ├── metrics_history.py    # Persistência e consulta de histórico de métricas (SQLite)
│   ├── metrics_settings.py   # Configurações de métricas (intervalo, retenção)
│   └── task_service.py       # Gerenciamento de tarefas assíncronas em background
├── static/
│   ├── css/app.css
│   ├── js/alpine-components.js, alpine.min.js, app.js, chart.min.js, htmx.min.js, metrics_chart.js, tailwind*
│   └── img/ (peer-*.png, peer-icon.png)
└── templates/
    ├── base.html, dashboard.html, docker.html, login.html, panel_base.html, settings.html, tasks.html
    └── partials/
        ├── container_compose.html, container_list.html, container_logs.html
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

Acesse `http://localhost:8000` e faça login com as credenciais de `.env`. O cache do Docker Hub e a lista de imagens usadas ficam em `./data/stackpilot.db` (volume montado em `/opt/stackpilot`).

### Rodando nativamente em WSL2

Veja [docs/deploy-wsl.md](docs/deploy-wsl.md) para rodar o StackPilot como processo nativo numa distro WSL2, com acesso direto ao Docker Engine.

## Documentação

A documentação completa está em `docs/`:

- [README.md](README.md) — visão geral do projeto
- [TECNOLOGIAS.md](TECNOLOGIAS.md) — tecnologias e versões
- [DECISOES-TECNICAS.md](DECISOES-TECNICAS.md) — decisões técnicas e trade-offs
- [PLANOS-FUTUROS.md](PLANOS-FUTUROS.md) — roadmap candidato (short / medium / long term)
- [superpowers/specs/](docs/superpowers/specs/) — specs de implementação
- [deploy-wsl.md](deploy-wsl.md) — deploy nativo WSL2
- [PADRAO-VISUAL-INTERFACES.md](PADRAO-VISUAL-INTERFACES.md) — padrão visual

Seu painel público: [index.html](docs/pages/index.html)

## Configuração

Variáveis de ambiente (via `.env`):

| Variável              | Padrão        | Descrição                            |
|-----------------------|---------------|--------------------------------------|
| `STACKPILOT_USER`     | `admin`       | Usuário do painel                    |
| `STACKPILOT_PASSWORD` | `admin`       | Senha do painel                      |
| `SECRET_KEY`          | change-me     | Chave secreta para sessões           |
| `STACKS_DIR`          | /opt/stacks   | Diretório base de stacks Compose     |
| `HUB_DB_PATH`         | /opt/stackpilot/stackpilot.db | Caminho do SQLite de cache do Docker Hub (fallback `./data/stackpilot.db`) |
| `METRICS_DB_PATH`     | /opt/stackpilot/metrics.db  | Caminho do SQLite de histórico de métricas do host (fallback `./data/metrics.db`) |
| `HUB_CACHE_TTL_SECONDS` | `86400`     | Validade do cache de buscas/tags do Docker Hub |
| `COMPOSE_UP_TIMEOUT_SECONDS` | `600`  | Timeout do `docker compose up -d` ao criar stack |
| `STACKPILOT_NETWORK`  | `stackpilot_net` | Rede externa anexada ao compose inicial |

## Testes

```bash
pytest
```
