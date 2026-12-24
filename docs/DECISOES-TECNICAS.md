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

**Decisão:** Buscas/tags do Docker Hub, usuários, auditoria, tarefas e histórico de métricas persistidos em arquivos SQLite locais (`stackpilot.db`, `metrics.db`).

**Por quê:**
- Zero-config: sem servidor de banco separado.
- Arquivo único, fácil de backup, portátil entre instâncias.
- Suficiente para o volume de dados (centenas de registros de métricas por dia, cache de tags).

**Trade-off:** SQLite não escala para multi-escrita concorrente intensa, mas o Peer é single-node e de baixo tráfego — não há cenário de concorrência problemática.

---

## 4. Autenticação multiusuário via cookie assinado

**Decisão:** Sessão mantida por cookie assinado (`SessionMiddleware`, `SameSite=strict`), com usuários em SQLite, perfis `admin`/`operator`/`viewer` e senhas com hash PBKDF2-HMAC-SHA256. No primeiro start, `STACKPILOT_USER`/`STACKPILOT_PASSWORD` criam o admin inicial; depois, usuários são criados/desativados/redefinidos em `/users` (exclusivo de admin).

**Por quê:**
- Permite separar administração de uso do dia a dia sem dependência de provedor externo de identidade.
- Cookie assinado continua stateless (sem tabela de sessões) e simples de operar em homelab.
- Hash com salt e iterações evita senhas em texto puro no banco.

**Trade-off:** Perfis `operator`/`viewer` são rótulos de papéis sem permissões granulares por rota/UI — a restrição efetiva hoje é o gerenciamento de usuários (admin). Permissões finas e troca de senha pelo próprio usuário seguem no roadmap (`PLANOS-FUTUROS.md`).

---

## 5. Tarefas em segundo plano com polling

**Decisão:** Operações longas (pull de imagem, deploy de compose, ações de container) são enfileiradas no `TaskService` (background thread) e o frontend acompanha via polling a cada ~2500 ms, com toasts Alpine e auto-refresh das listas.

**Por quê:**
- Evita travar a navegação durante downloads/deploys.
- Feedback visual imediato (toast de início) e final (sucesso/falha).
- Polling simples é suficiente para o volume e latência esperados em rede local.

**Trade-off:** Polling tem latência de até ~2.5s para refletir o estado final. WebSockets/SSE seriam mais "real-time", mas adicionam complexidade desnecessária para o caso de uso.

---

## 6. Status do Docker via polling HTMX

**Decisão:** O status do daemon (online/offline) é exposto por `GET /docker/status` e atualizado no painel via polling HTMX a cada 5s, com `HX-Trigger` notificando a UI.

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

## 9. Hardening de segurança sem dependências extras

**Decisão:** CSRF por token de sessão + verificação de Origin/Referer em métodos inseguros, rate limiting de login por IP em memória, headers de segurança/CSP, validação de IDs/refs com regex, restrição de arquivos Compose a `STACKS_DIR` e bloqueio por padrão de diretivas perigosas (`privileged`, namespaces host, capabilities como `ALL`/`SYS_ADMIN`, bind mounts de `/etc`, `/proc`, `docker.sock` etc.). Comportamentos permissivos são opt-in por env (`ALLOW_PRIVILEGED_COMPOSE`, `ALLOW_CUSTOM_DOCKER_START_COMMAND`).

**Por quê:** Superfície de ataque de um painel com acesso ao Docker socket é alta; mitigar por padrão sem adicionar bibliotecas mantém o runtime enxuto.

**Trade-off:** Bloqueios podem atrapalhar stacks legítimas que precisem de privilégios; por isso há flags explícitas para liberar quando o operador assume o risco.

---

## 10. Links de acesso a portas publicadas

**Decisão:** Na lista e no inspect de containers, portas TCP publicadas de containers em execução viram links `http(s)://host:porta` (esquema `https` para 443/8443). O host usa o IP de bind quando específico, ou o hostname da requisição quando o bind é `0.0.0.0`/`::`.

**Por quê:** Facilita abrir serviços do homelab com um clique, sem precisar decorar portas.

**Trade-off:** A URL é uma heurística (não há detecção real de protocolo/TLS nem de path do serviço); portas UDP e containers parados permanecem como texto.

---

### English summary

1. **Python 3.14+ single runtime** — one ecosystem, low maintenance, ideal for homelab.
2. **FastAPI + Jinja2 + HTMX, no frontend build** — zero Node.js, low memory, full Python maintainability.
3. **SQLite for cache, metrics history, users, audit & tasks** — zero-config, single file, sufficient for single-node.
4. **Multi-user auth via signed cookie** — SQLite users, PBKDF2 hashing, admin/operator/viewer roles, admin-only user management.
5. **Background tasks with polling (~2.5s)** — non-blocking UX, toasts, auto-refresh, retry for failed tasks.
6. **Docker status via HTMX polling (5s)** — reactive badges; `npipe://` on Windows.
7. **Local Docker only (no multi-node / Traefik)** — lean scope, anti-goals documented.
8. **Deploy via Docker Compose or WSL2 native** — flexibility with documented trade-offs.
9. **Security hardening with no extra dependencies** — CSRF, login rate limit, CSP/headers, Compose/path validation with explicit opt-in flags.
10. **Clickable published-port links** — heuristic `http(s)` URL for running TCP ports.