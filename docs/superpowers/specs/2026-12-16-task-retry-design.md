# Retry de tarefas com falha (sessão atual) — Design

## Intenção e porquê
Na página de Tarefas, tarefas com `status == "failed"` devem oferecer "Tentar novamente", reexecutando a mesma ação. O retry vale apenas para falhas da sessão atual do servidor: a ação não é persistida, portanto falhas de execuções anteriores não são repetíveis.

## Objetivos
- `TaskService` guarda em memória o vínculo `task_id → (title, ação)` para cada tarefa enfileirada.
- Ao concluir com sucesso, o vínculo é descartado; ao falhar, permanece (permitindo retry).
- `TaskService.retry(task_id)` remove o vínculo antigo e reenfileira a mesma ação/título como **nova** tarefa (novo id), devolvendo o novo `TaskRecord` ou `None` se não houver vínculo.
- `TaskRecord` ganha o campo transiente `retryable: bool = False` (não persistido no SQLite), preenchido por `list_tasks()` conforme o registry.
- Endpoint `POST /tasks/{task_id}/retry` (requer autenticação e CSRF) dispara o retry e responde com o parcial `partials/task_list.html` + header `HX-Trigger` de `task-started` quando reenfileira.
- O parcial mostra o botão "Tentar novamente" apenas em tarefas `failed` com `retryable == True`.

## Não-objetivos
- Não persistir ações no banco; retry não funciona após restart (tasks interrompidas viram `failed` sem vínculo).
- Não oferecer retry para tarefas `running` ou `completed`.
- Não alterar o histórico da tarefa original: ela permanece `failed` e deixa de ser retryable após ser repetida.

## Restrições
- CSRF: `app.js` já envia `X-CSRF-Token` em requisições htmx; a rota POST deve usar `Depends(require_csrf)` (o router de tasks hoje não tem esse dependency).
- Concorrência: dict em memória manipulado no event loop, sem lock.
- A página de Tarefas atualiza a cada 2s (`hx-get="/tasks/list"`, swap innerHTML); o botão deve usar `hx-post="/tasks/{id}/retry"` com `hx-target="#task-list-container"` e `hx-swap="innerHTML"`.

## Abordagem escolhida
A — retry cria uma nova tarefa; a falha original vira apenas histórico.

## Decisões deixadas ao construtor
- Formato interno do registry e nomes de métodos auxiliares.
- Como o router reage a `retry()` retornando `None` (resposta recomendada: devolver a lista atual sem novos headers).
- Testes adicionais de serviço/rota/template conforme os objetivos acima.
