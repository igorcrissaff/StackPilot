# Página dedicada de Containers — Design

## Intenção e porquê
O dashboard hoje mistura métricas do servidor com a tabela de ciclo de vida dos containers. O painel principal deve ficar focado apenas nas métricas principais (cards-KPI, métricas do servidor e gráficos de consumo). A visualização e gestão dos containers passa a ter uma página própria em `/containers`.

## Objetivos
- Remover do dashboard apenas a seção de tabela de containers (`#containers-section`), mantendo cards-KPI, métricas do servidor e gráficos intactos.
- Criar a rota GET `/containers` renderizando um template `containers.html` que estende `panel_base.html`, com título/subtítulo próprios e a tabela de containers.
- Manter a tabela baseada no parcial `partials/container_list.html`, incluindo os alvos de apoio `#container-compose` e `#container-logs` e o botão "Atualizar".
- No menu lateral, "Containers" e "Compose Stacks" passam a apontar para `/containers`; o item da página fica ativo quando `current_page == 'containers'`.

## Não-objetivos
- Não alterar endpoints de ação de containers (`/containers/{id}/start|stop|restart|remove|compose|logs`).
- Não remover os cards-KPI do dashboard.
- Não mexer no funcionamento da página `/docker` nem em suas abas (apenas o `hx-get` da lista, ver abaixo).

## Restrições e conflito de rota
O router de containers hoje responde GET `/containers` com o parcial HTML (usado pelo htmx). Para `/containers` virar a página, o parcial precisa mudar de endereço:
- `GET /containers` → página completa (`containers.html`).
- `GET /containers/list` → parcial `partials/container_list.html` (novo destino do `hx-get`).
- Atualizar `hx-get` para `/containers/list` no novo template e na aba Containers de `docker.html`.

## Abordagem escolhida
Página dedicada (opção A). Nova rota/template reaproveitando o parcial existente; dashboard perde a seção; sidebar redirecionada.

## Decisões deixadas ao construtor
- Onde registrar a rota da página (no próprio router de containers, renomeando o GET parcial para `/list`).
- Ajuste dos testes que hoje esperam a tabela/htmx no dashboard (`tests/test_routers.py`) e criação de cobertura para a nova página e o endpoint parcial.
