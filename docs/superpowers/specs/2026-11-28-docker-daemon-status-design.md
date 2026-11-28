# Docker Daemon — Iniciar e Status ao Vivo no Painel (Design)

## Intenção e porquê
O usuário quer iniciar o daemon do Docker a partir de Configurações e ver, no
painel, se ele está ativo. Hoje o card de Configurações já foi esboçado, mas o
restante do painel mostra status fixo ("Docker online"/"Conectado ao Docker") e
a detecção no Windows falha porque o host padrão é `tcp://localhost:2375`.

## Objetivos
- Botão em Configurações para iniciar/reconectar o daemon, com feedback real.
- Painel (topbar, rodapé da sidebar, KPI Endpoint do dashboard e card de
  Configurações) refletindo o status real, atualizado ao vivo por polling (~5s).

## Não-objetivos
- Gerenciar outros serviços do sistema além do daemon do Docker.
- Histórico, alertas ou notificações de indisponibilidade.
- Múltiplos contextos/daemons remotos simultâneos (respeitar `DOCKER_HOST`).

## Restrições
- Windows: Docker Desktop usa `npipe`; `tcp://localhost:2375` não responde por padrão.
- Docker Desktop pode demorar bem mais que 4s para ficar pronto.
- Manter o padrão Datastar + Jinja já usado; sem novas dependências.

## Abordagens consideradas
- **A — status no carregamento da página:** simples, sem polling; status é um
  retrato até recarregar. Rejeitada porque o usuário pediu status ao vivo.
- **B — status ao vivo com polling Datastar:** escolhida.

## Decisões (como construir)
1. **Detecção de host:** `docker_host` passa a ser opcional (padrão vazio). Em
   `DockerService._get_client`, se vazio usa `docker.from_env()` (respeita
   `DOCKER_HOST` e escolhe `npipe` no Windows / unix no Linux); se preenchido,
   usa `DockerClient(base_url=...)`.
2. **Endpoint de status:** `GET /docker/status` devolve um fragmento com
   `data-signals` (`dockerOnline`, `dockerLabel`) e cabeçalho `datastar-selector`
   para um nó oculto `#docker-status-source` existente em `panel_base.html`.
   Poll com `data-on-interval__duration.5s`.
3. **UI do painel:** topbar, rodapé da sidebar e KPI Endpoint do dashboard usam
   `$dockerOnline` via `data-show`/`data-text`/`data-class` para alternar
   online/offline, em vez de texto fixo.
4. **Configurações:** o card mantém o botão `POST /settings/docker/start` e ganha
   polling próprio (`@get('/docker/status?context=settings')`) para refletir o
   estado real; mensagens de sucesso/erro existentes são preservadas.
5. **`start_daemon`:** aumentar a espera (até ~20s) para o daemon subir; no
   Windows, iniciar o Docker Desktop de forma destacada (sem bloquear) antes
   dos comandos de serviço; mensagem clara quando estiver "iniciando".
6. **Centralização:** lógica de disponibilidade/estado em helpers compartilhados
   para não duplicar entre rotas.

## O que fica para o implementador
- Nomes finais dos signals/partials, marcação exata dos selos e valores de
  backoff/tempo de espera.

## Testes
- `_get_client`/`is_available` com `docker_host` vazio e preenchido.
- `GET /docker/status` retorna online/offline conforme mock.
- Páginas renderizam selos ligados a `$dockerOnline` (sem texto fixo).
- Botão de iniciar retorna fragmento com mensagem de sucesso/erro.
