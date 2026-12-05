# Ações de Container Assíncronas com Notificações

**Data:** 2026-12-05

## Objetivo

Tornar assíncronas as ações de container (`start`, `stop`, `restart`, `remove`) e o deploy de Docker Compose (`docker compose up -d`), reaproveitando o sistema de tarefas em segundo plano e os toasts de notificação já existentes (início e fim, sucesso/falha). Ao concluir uma tarefa, a lista de containers (e imagens) deve se atualizar sozinha no painel.

## Não-objetivos

- Atualizações do sistema operacional (apt/dnf, reboot) — ficam para o futuro.
- Iniciar/reconectar o daemon Docker via tarefa assíncrona.
- Criar stack nova (`POST /docker/create`) de forma assíncrona.
- Salvar arquivo de Compose (`action=save`) — continua instantâneo/síncrono.
- Alterar o comportamento de `pull`/`remove` de imagem (já assíncronos) e da página `/tasks`.
- Atualizar os cards de KPI do dashboard (containers running/stopped, stacks, imagens) após uma tarefa — os cards permanecem como estão nesta versão.
- Progresso percentual, logs ou histórico persistente de notificações.

## Escopo

Ações que passam a enfileirar tarefa em segundo plano:

| Rota | Serviço | Ação |
|------|---------|------|
| `POST /containers/{id}/start` | `DockerService.container_action(id, "start")` | iniciar container |
| `POST /containers/{id}/stop` | `DockerService.container_action(id, "stop")` | parar container |
| `POST /containers/{id}/restart` | `DockerService.container_action(id, "restart")` | reiniciar container |
| `POST /containers/{id}/remove` | `DockerService.container_action(id, "remove")` | remover container |
| `POST /containers/{id}/compose` (`action=deploy`) | `ComposeService.deploy_compose(...)` | implantar stack |

`POST /containers/{id}/compose` com `action=save` permanece síncrono.

## Abordagens Consideradas

1. **Tarefa + toast + auto-refresh por evento (escolhida)** — reaproveita `TaskService`, header `HX-Trigger` e o poller Alpine de toasts. Ao detectar `running → completed/failed`, o poller emite um evento de janela que dispara o recarregamento HTMX da lista de containers/imagens. Consistência com o fluxo de imagens e mínima infraestrutura nova.
2. **Tarefa + toast + polling da lista** — lista com `hx-trigger="every 2s"` enquanto houver tarefa ativa. Mais simples de raciocinar, porém gera requisições periódicas extras.
3. **Tarefa + toast sem auto-refresh** — usuário clica em "Atualizar" manualmente. Menos código, pior experiência.

Escolhida a **opção 1** por manter o padrão já existente e evitar polling extra.

## Arquitetura e Componentes

### Backend

#### `app/routers/containers.py` — `container_action`

- Validar `action` contra o conjunto `{"start", "stop", "restart", "remove"}` **antes** de enfileirar. Ação inválida não cria tarefa e renderiza a lista atual com `error` (comportamento atual preservado).
- Enfileirar via `TaskService.enqueue(titulo, lambda: docker_svc.container_action(container_id, action))`.
- Título da tarefa em pt-BR, por ação:
  - `start` → `Iniciar container {id_curto}`
  - `stop` → `Parar container {id_curto}`
  - `restart` → `Reiniciar container {id_curto}`
  - `remove` → `Remover container {id_curto}`
  - `id_curto` = primeiros 12 caracteres do identificador recebido.
- Buscar a lista de containers **antes/depois de enfileirar** (uma chamada já existente) e devolvê-la no template imediatamente, com o header `HX-Trigger` de `task-started` (mesmo formato de `app/routers/docker.py:152`).
- Erros de Docker na execução síncrona da listagem continuam renderizando `error`; erros da ação ocorrem na tarefa e resultam em toast de falha.

#### `app/routers/docker.py` — deploy de Compose

- No ramo `action == "deploy"` de `save_or_deploy_container_compose` (`app/routers/containers.py:66`), enfileirar o deploy em vez de executar inline:
  - Função interna que chama `compose_svc.deploy_compose(...)` e converte `(False, msg)` em exceção (`RuntimeError(msg)`), para que `TaskService` marque a tarefa como `failed`. Em sucesso, retorna imediatamente.
  - Título: `Implantar stack do container {id_curto}`.
- Resposta imediata: renderiza `partials/container_compose.html` com mensagem "Implantação iniciada em segundo plano." e header `HX-Trigger` de `task-started`.
- A resposta imediata deve exibir o **conteúdo enviado** (`compose_content`/`env_content`), não reler o arquivo antigo do disco (que ainda não foi gravado pela tarefa). Não chamar `get_compose_info` no ramo de deploy; usar os valores do formulário como conteúdo do editor.
- O ramo `save` permanece inalterado (síncrono, com `success`/`error`).

#### Header `HX-Trigger`

- Extrair/duplicar o helper `_task_started_headers(record)` (hoje em `app/routers/docker.py:152`) para um util compartilhado (ex.: `app/services/task_service.py` como função `task_started_headers(record) -> dict` ou um novo `app/routers/_tasks.py`), evitando import cruzado entre routers. Conteúdo:
  `{"task-started": {"id", "title", "status"}}`.

### Frontend

#### `app/static/js/alpine-components.js` — `taskNotifications`

- No `poll()`, ao detectar transição para `completed` ou `failed`, após atualizar `seen`, emitir:
  `window.dispatchEvent(new CustomEvent("task-finished", { detail: { id: t.id, status: t.status } }))`.
- **Tarefa nova observada já finalizada**: nos polls após a semeadura, se um `id` nunca visto aparecer diretamente como `completed`/`failed` (início perdido ou conclusão antes do próximo poll), emitir apenas o toast final e o `task-finished` — sem toast de início.
- Não emitir em `running` (exceto o toast de início do fallback) nem no primeiro poll (semeadura, sem replay).
- Mantém a lógica atual de toasts (`started`, `seen`, `push`, `dismiss`) e o intervalo de 2500 ms.

#### Templates — auto-refresh

- `app/templates/dashboard.html` (`#container-list`) e `app/templates/docker.html` (`#container-list`): adicionar
  `hx-get="/containers"`, `hx-trigger="task-finished from:window"`, `hx-target="#container-list"`, `hx-swap="innerHTML"`.
- `app/templates/docker.html` (`#image-list`): adicionar
  `hx-get="/docker/images"`, `hx-trigger="task-finished from:window"`, `hx-target="#image-list"`, `hx-swap="innerHTML"`.
- Adicionar `hx-sync="this:replace"` nos wrappers com auto-refresh para que conclusões próximas não produzam respostas fora de ordem; apenas a requisição mais recente prevalece.
- O wrapper com os atributos HTMX é preservado pois o swap é `innerHTML`.
- Bump de versão de `alpine-components.js` em `app/templates/base.html` (ex.: `?v=3`).

### Fluxo

1. Usuário clica em Iniciar/Parar/Reiniciar/Remover ou confirma Deploy.
2. Rota valida, enfileira a tarefa e responde na hora com a lista atual + `HX-Trigger: task-started`.
3. Toast de início aparece imediatamente.
4. Poller (`/tasks/state`, ~2,5 s) detecta conclusão/falha, mostra toast final e emite `task-finished`.
5. `task-finished` dispara o recarregamento HTMX da lista de containers (e imagens na página Docker).

## Comportamento e Casos de Borda

- **Ação inválida**: não enfileira; renderiza `error` na lista (como hoje).
- **Falha na tarefa** (container inexistente, Docker offline, compose falhou): tarefa fica `failed`; toast de falha persistente até fechar; lista recarrega no fim e mostra o estado real.
- **Múltiplas ações rápidas**: cada uma gera uma tarefa e um toast de início; conclusões geram toasts finais e podem disparar recarregamentos extras (inofensivo).
- **Navegação durante a tarefa**: o poller global continua em qualquer página do painel; ao concluir, notifica. Se a página não tiver `#container-list`, o evento não tem alvo e é ignorado.
- **Recarregar a página**: o primeiro poll apenas semeia `seen` (sem replay de toasts antigos), como hoje.
- **Deploy de compose**: a mensagem inline passa a indicar início em segundo plano; o resultado final chega por toast.

## Testes

Backend (`tests/test_containers_router.py` ou equivalente; `tests/test_docker_router.py` para deploy):

- Cada ação de container (`start`, `stop`, `restart`, `remove`) enfileira uma tarefa e retorna `HX-Trigger` com `task-started` (stub de `TaskService`, mock de `DockerService`).
- Ação inválida não enfileira e retorna erro renderizado.
- Deploy de compose enfileira e retorna `HX-Trigger`; `save` continua síncrono.
- Wrapper de deploy marca falha (`RuntimeError`) quando `deploy_compose` retorna `False`.

Markup/templates:

- Páginas dashboard e `/docker` contêm os atributos `hx-trigger="task-finished from:window"` nos wrappers de lista.

Manual (subir app):

- Iniciar/parar/reiniciar/remover container → toast de início imediato, toast de fim, lista atualiza sozinha.
- Deploy de compose → mesmo ciclo.
- Falha forçada (container inexistente / Docker parado) → toast de falha.
- Ações rápidas em sequência → múltiplos toasts sem duplicar início.

Frontend JS não tem infraestrutura de teste no projeto; a emissão do evento é verificada manualmente.

## Riscos

- O recarregamento dispara para **qualquer** tarefa concluída (inclusive pull de imagem), recarregando listas mesmo sem relação — custo baixo e evita lógica de correlação.
- A lista devolvida imediatamente pode refletir o estado anterior à ação; o auto-refresh corrige ao final.
- Botões permanecem clicáveis durante a tarefa; ações concorrentes no mesmo container são permitidas e podem disputar estado (aceitável nesta versão).

## Decisões deixadas ao implementador

- Onde colocar o helper `task_started_headers` (serviço vs módulo de util) sem criar import circular.
- Texto exato das mensagens inline de "iniciado em segundo plano".
- Estratégia de bump de versão dos assets.

## Decisões registradas (revisão do design)

- **Editor de Compose no deploy**: exibir o conteúdo submetido, sem reler o arquivo do disco.
- **Poller**: tarefa nova já finalizada gera toast final + `task-finished`; primeiro poll só semeia.
- **Recarregamentos concorrentes**: usar `hx-sync` nos wrappers.
- **KPIs do dashboard**: permanecem inalterados (fora de escopo).
