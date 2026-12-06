# Peer — Decisões Técnicas & Trade-offs

Este documento registra as decisões arquiteturais principais do **Peer**, o contexto em que foram tomadas e os trade-offs assumidos.

---

## 1. Python 3.14+ como runtime único

**Decisão:** Todo o backend roda em Python 3.14+, sem qualquer outro runtime de servidor.

**Por quê:** Simplicidade operacional — um único ecossistema para instalar, manter e auditar. Ideal para homelab/Raspberry Pi onde recursos são limitados.

**Trade-off:** Python não é a linguagem mais rápida para I/O massivo, mas o perfil de uso (painel local, poucos usuários) torna isso irrelevante.

---

## 2. FastAPI + Jinja2 + HTMX — sem build de frontend

**Decisão:** Interface renderizada no servidor (Jinja2) com interatividade via HTMX + Alpine.js. **Zero Node.js/npm no runtime ou build.**

**Por quê:**
- Elimina toolchain de frontend (npm, vite, webpack) — um ponto a menos para quebrar e atualizar.
- Consumo de memória drasticamente menor (sem bundle JS pesado, sem SSR de framework).
- Curva de manutenção baixa: quem sabe Python consegue dar manutenção no projeto inteiro.

**Trade-off:** A interatividade é mais limitada que uma SPA React/Vue (não há roteamento client-side complexo, estado global rico, etc.). Para o escopo do Peer (CRUD de containers, métricas, tarefas), HTMX + Alpine cobrem 100% dos casos.

---

## 3. SQLite para cache e histórico

**Decisão:** Buscas/tags do Docker Hub e histórico de métricas persistidos em arquivos SQLite locais (`stackpilot.db`, `metrics.db`).

**Por quê:**
- Zero-config: sem servidor de banco separado.
- Arquivo único, fácil de backup, portátil entre instâncias.
- Suficiente para o volume de dados (centenas de registros de métricas por dia, cache de tags).

**Trade-off:** SQLite não escala para multi-escrita concorrente intensa, mas o Peer é single-admin e single-node — não há cenário de concorrência problemática.

---

## 4. Autenticação single-admin via cookie assinado

**Decisão:** Login único (usuário/senha do `.env`), sessão mantida por cookie assinado com `itsdangerous`.

**Por quê:**
- Escopo do projeto é homelab pessoal / pequeno time — RBAC completo seria overengineering.
- Cookie assinado é stateless, sem necessidade de tabela de sessões.

**Trade-off:** Não há multi-usuário, permissões granulares ou auditoria por usuário. Se o projeto crescer para times maiores, será necessário repensar (ver `PLANOS-FUTUROS.md`).

---

## 5. Tarefas em segundo plano com polling

**Decisão:** Operações longas (pull de imagem, deploy de compose, ações de container) são enfileiradas no `TaskService` (background thread) e o frontend acompanha via polling a cada ~2500 ms, com toasts Alpine e auto-refresh das listas.

**Por quê:**
- Evita travar a navegação durante downloads/deploys.
- Feedback visual imediato (toast de início) e final (sucesso/falha).
- Polling simples é suficiente para o volume e latência esperados em rede local.

**Trade-off:** Polling tem latência de até ~2.5s para refletir o estado final. WebSockets/SSE seriam mais "real-time", mas adicionam complexidade desnecessária para o caso de uso.

---

## 6. Status do Docker via Datastar polling

**Decisão:** O status do daemon (online/offline) é exposto por `GET /docker/status` e atualizado no painel via polling a cada 5s (Datastar `data-on-interval`).

**Por quê:** Detecção reativa sem refresh manual; selos na sidebar/topbar/dashboard refletem o estado real.

**Trade-off:** Mesma latência de polling; em Windows/Docker Desktop, a conexão usa `npipe://` (não `tcp://localhost:2375`) para funcionar corretamente.

---

## 7. Foco em Docker local — sem multi-nó / Traefik (anti-goals)

**Decisão:** O Peer gerencia **apenas o Docker local** (socket do host). Não há orquestração multi-servidor, SSH remoto ou integração Traefik no escopo atual.

**Por quê:** Escopo enxuto, foco em resolver bem o caso homelab. Traefik foi removido do foco (ver spec `2026-11-19-remove-traefik-focus-docker-design.md`).

**Trade-off:** Não atende cenários de cluster ou reverse proxy gerenciado. Pode ser revisitado no roadmap (ver `PLANOS-FUTUROS.md`).

---

## 8. Deploy via Docker Compose ou WSL2 nativo

**Decisão:** Duas formas de rodar: container Docker (recomendado) ou processo nativo WSL2 com systemd.

**Por quê:** Flexibilidade para usuários que preferem não containerizar o painel, mantendo acesso direto ao Docker Engine do Windows.

**Trade-off:** Manter dois modos de deploy aumenta a superfície de suporte, mas o guia WSL2 cobre os passos necessários.

---

### English summary

1. **Python 3.14+ single runtime** — one ecosystem, low maintenance, ideal for homelab.
2. **FastAPI + Jinja2 + HTMX, no frontend build** — zero Node.js, low memory, full Python maintainability.
3. **SQLite for cache & metrics history** — zero-config, single file, sufficient for single-node.
4. **Single-admin auth via signed cookie** — no RBAC, stateless, fits homelab scope.
5. **Background tasks with polling (~2.5s)** — non-blocking UX, toasts, auto-refresh; polling is enough for LAN.
6. **Docker status via Datastar polling (5s)** — reactive badges; `npipe://` on Windows.
7. **Local Docker only (no multi-node / Traefik)** — lean scope, anti-goals documented.
8. **Deploy via Docker Compose or WSL2 native** — flexibility with documented trade-offs.