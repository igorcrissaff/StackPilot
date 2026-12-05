# Notificações de Tarefas (toasts flutuantes)

**Data:** 2026-12-04

## Objetivo
Exibir cards de notificação flutuantes no canto do painel quando uma tarefa em segundo plano é **iniciada** e quando ela **termina** — com sucesso ou falha — em qualquer página do painel, usando Alpine.js e mantendo a consistência visual atual.

## Não-objetivos
- Não substituir nem alterar a página `/tasks` (continua com a lista e o polling atuais).
- Não exibir progresso percentual nem logs das tarefas.
- Não notificar rotinas internas (coletor de métricas).
- Não implementar histórico/central de notificações persistente (toasts são efêmeros).

## Escopo
- Apenas as ações que hoje enfileiram tarefas: `POST /docker/images/pull` e `POST /docker/images/remove`.
- Toasts globais (visíveis em qualquer página), fixos no canto inferior direito.

## Abordagem Escolhida
**Opção A — `HX-Trigger` no início + poller Alpine global para conclusão.**

- **Início:** as respostas de `pull`/`remove` passam a incluir o header `HX-Trigger` com um evento `task-started` (`{id, title, status}`). O Alpine escuta `task-started` e mostra o toast imediatamente.
- **Conclusão:** um componente Alpine global faz polling de `GET /tasks/state` (~2,5s), detecta transições `running → completed` / `running → failed` e mostra o toast correspondente.
- **Fallback:** o poller também detecta tarefas `running` que ele ainda não viu (cobre início em fluxos sem HTMX/evento).
- **Alternativa descartada:** um único poller para tudo (início atrasado até o próximo poll).
- **Alternativa descartada:** SSE `/tasks/stream` (mais complexo que o necessário; polling já é padrão no projeto).

## Arquitetura e Componentes

### Backend
1. **`GET /tasks/state` (JSON)** em `app/routers/tasks.py`
   - Autenticado via `require_auth`.
   - Retorna `{"tasks": [{id, title, status, created_at, finished_at}, ...]}`, derivado de `TaskService.list_tasks()`.

2. **Header `HX-Trigger` no início** em `app/routers/docker.py`
   - Em `pull_image` e `remove_image`, incluir no `TemplateResponse` o header:
     `HX-Trigger: {"task-started": {"id": ..., "title": ..., "status": "running"}}`.
   - `_render_images` ganha um parâmetro opcional para repassar headers.

### Frontend
3. **Componente Alpine `taskNotifications`** em `app/static/js/alpine-components.js`
   - Estado: `toasts` (array), `seen` (map `id → status`), `initialized` (bool), contador de chaves.
   - `onTaskStarted(detail)`: adiciona toast de início (info) e registra `seen[id] = "running"`.
   - `poll()`: `fetch('/tasks/state')`; na primeira chamada apenas semeia `seen` (sem toasts). Nas seguintes:
     - novo id `running` → toast de início (fallback);
     - `running → completed` → toast de sucesso;
     - `running → failed` → toast de falha;
     - atualiza `seen`.
   - `push(type, title, message)`: cria toast com chave única; sucesso/início auto-dispensam após ~5s; falha permanece até fechar.
   - `dismiss(key)`.
   - `init()`/`destroy()`: inicia/limpa o `setInterval` (~2500ms).

4. **Container de toasts** em `app/templates/panel_base.html`
   - `x-data="taskNotifications()"` + `@task-started.window="onTaskStarted($event.detail)"`.
   - Contêiner `fixed bottom-4 right-4 z-[60] flex flex-col gap-3 w-[min(92vw,360px)]`.
   - `template x-for` com card: ícone por tipo, título, mensagem opcional, botão de fechar, `x-transition` (slide/fade).

5. **Estilos** em `app/static/css/app.css`
   - `.toast` (card branco, `rounded-xl`, `border`, `shadow`), variantes `.toast-success` / `.toast-error` / `.toast-info` reaproveitando a paleta (`--success`, `--destructive`, `--blue`).
   - Animação de entrada; respeita `prefers-reduced-motion` (regra global já existente).
   - Bump de versão em `base.html` (`app.css?v=5`, `alpine-components.js?v=2`).

## Comportamento
- Ao clicar em "Baixar/Atualizar" ou confirmar "Remover": toast de início aparece na hora.
- Quando a tarefa termina: toast de sucesso ("Concluída") ou de falha ("Falhou").
- Falhas permanecem até o usuário fechar; sucessos desaparecem sozinhos após ~5s.
- Recarregar a página não replaya notificações antigas (o primeiro poll apenas semeia o estado).

## Testes
- Backend (`tests/test_tasks_router.py`): `/tasks/state` retorna JSON com as tarefas; exige autenticação.
- Backend (`tests/test_docker_router.py` ou similar): `pull`/`remove` retornam header `HX-Trigger` contendo `task-started`.
- Frontend: verificação manual no painel (sem infra de teste JS no projeto).

## Riscos
- Polling de ~2,5s é leve (já existe polling de 2s em `/tasks`); aceitável.
- O evento `HX-Trigger` borbulha até `window`; caso o elemento que disparou seja trocado pelo swap, o poller cobre o início como fallback.
