# Docker Compose — Modo Simples (Formulário) e Avançado (YAML) (Design)

## Intenção e porquê

O Peer já gerencia imagens, containers e edita o Compose por container (estilo
Dockge), mas criar uma stack só é possível escrevendo YAML bruto em
`create_compose.html`. Inspirado no Portainer (editor web + variáveis de
ambiente) e no Dockge (formulário com imagem, portas e volumes ao lado do
`compose.yaml`), queremos oferecer dois modos no mesmo editor: um **formulário
simples** para o caso comum e o **editor YAML avançado**, ambos disponíveis
tanto na criação de uma nova stack quanto na edição de stacks existentes.

## Objetivos

- Editor de Compose com abas **Simples** (formulário), **Avançado**
  (`compose.yaml`) e **.env** (existente), tanto na criação
  (`/docker/compose` → `/docker/create`) quanto na edição de stack existente
  (`/containers/{id}/compose`).
- O formulário cobre o essencial de um serviço: imagem, `container_name`,
  política de `restart`, portas, volumes e variáveis de ambiente. Em stacks com
  vários serviços, um seletor escolhe qual serviço está sendo editado.
- Edição de stack existente pelo formulário é **não-destrutiva**: chaves que o
  formulário não conhece (`build`, `depends_on`, `healthcheck`, `networks`,
  etc.), outros serviços e chaves de topo permanecem no YAML.
- Alternar Simples ↔ Avançado converte o conteúdo no backend (PyYAML), sem
  parser/serializador YAML no frontend.
- Manter os fluxos atuais: Salvar / Salvar & Aplicar (edição), Implantar
  (criação), validação de segurança existente e edição de `.env`.

## Não-objetivos

- Edição "ao vivo" lado a lado (painel duplo estilo Dockge).
- Renomear stack existente ou mover seu diretório.
- Adicionar/remover serviços pelo formulário; isso e recursos avançados ficam
  no modo Avançado.
- Listagem dedicada de stacks, terminal web, webhooks, Git, agentes (fora de
  escopo; roadmap).
- Gerenciar redes/volumes como entidades próprias.
- Preservar comentários/formatação original do YAML (trade-off aceito).
- Novas dependências (sem biblioteca YAML no frontend).

## Restrições

- Stack atual: FastAPI + Jinja2 + HTMX + Alpine.js; PyYAML (`pyyaml`) já é
  dependência; validação via `ComposeService.validate_compose_yaml` (políticas
  de segurança existentes).
- Rotas devem seguir os padrões atuais de `require_auth`, `require_csrf` e
  respostas em partials HTMX.
- O arquivo em disco continua sendo a fonte da verdade (`compose.yaml` +
  `.env`).
- Criação usa `ComposeService.create_stack` (`docker compose up -d`); edição
  usa `save_compose_file` / `deploy_compose`.

## Abordagens consideradas

- **A — Dois modos com conversão no servidor (escolhida)**: abas Simples e
  Avançado no mesmo editor; alternar converte via backend com PyYAML; campos
  desconhecidos são preservados no baseline. Robusto, reusa a validação
  existente e atende criação e edição de stacks existentes. Contra: não é
  sincronização ao vivo e o YAML é reescrito normalizado (sem comentários).
- **B — Painel duplo ao vivo (estilo Dockge)**: formulário à esquerda, YAML à
  direita, sincronizados em tempo real no navegador. Exigiria parser YAML no
  frontend, perderia comentários a cada sync e ficaria frágil com Compose
  avançado; mais código e risco de bugs. Rejeitada.
- **C — Formulário só como gerador auxiliar**: formulário apenas insere um
  bloco de serviço no YAML; edição de stack existente continuaria no YAML.
  Não atende ao pedido de editar stacks existentes pelo formulário. Rejeitada.

## Decisões (como construir)

1. **Modelo de formulário** (em `app/services/compose_form.py`, com dataclasses
   puras independentes do FastAPI):
   - Campos por serviço: `image`, `container_name`, `restart` (`unless-stopped`,
     `always`, `on-failure`, `no`), `ports` (linhas em sintaxe curta
     `[ip:]host:container[/proto]` ou apenas `container`), `volumes` (linhas em
     sintaxe curta `origem:destino[:modo]`), `environment` (pares chave/valor).
   - Leitura aceita portas/volumes como string e `environment` como lista
     `K=V` ou mapa. Entradas em sintaxe longa (dict) e entradas de ambiente sem
     `=` (passthrough do host) são mantidas como "avançadas" e preservadas sem
     edição no formulário.
   - Escrita normaliza apenas os itens editados; entradas avançadas voltam
     intactas.
2. **Conversão não-destrutiva e baseline**:
   - O **baseline é o YAML atual do editor**, não o arquivo em disco: ele
     acompanha o editor em um campo oculto (`compose_content`/baseline) e é
     atualizado a cada conversão. O disco só é a fonte inicial ao abrir o
     editor (ou ao gerar o YAML inicial na criação). Assim, edições não
     salvas no modo Avançado (inclusive chaves como `depends_on`) não são
     descartadas ao alternar para Simples e salvar.
   - Extrair campos: lê o serviço selecionado do baseline.
   - Aplicar campos: recebe baseline + valores do formulário e altera somente
     as chaves conhecidas do serviço selecionado; remove a chave quando o campo
     correspondente fica vazio (ex.: sem portas → remove `ports`).
   - Outros serviços, chaves de topo (`networks`, `volumes`, `version`) e
     chaves desconhecidas do serviço são preservados. Saída com
     `yaml.safe_dump(..., sort_keys=False)`.
   - Sempre revalidar com `validate_compose_yaml` antes de salvar/implantar.
3. **Serviços múltiplos**: seletor de serviço alimentado pelas chaves de
   `services`; o formulário edita um serviço por vez. Ao trocar de serviço, o
   backend aplica primeiro os campos atuais do serviço ao baseline e só então
   extrai os campos do novo serviço (round-trip), preservando edições não
   salvas. Adicionar/remover serviços e outros recursos ficam no modo Avançado.
4. **Alternância de modo (round-trip no servidor)**:
   - Abas Simples / Avançado / `.env`. Trocar entre Simples e Avançado envia o
     estado atual (campos do formulário + baseline, ou YAML) ao backend, que
     converte e devolve o editor re-renderizado no outro modo via HTMX,
     preservando nome da stack, imagem e conteúdo de `.env`.
   - Simples → Avançado: aplica o formulário ao baseline e mostra o YAML.
   - Avançado → Simples: valida sintaxe/estrutura do YAML (mapeamento com
     `services` não vazio); se válido, extrai os campos do serviço selecionado.
     Se inválido, permanece em Avançado com a mensagem de erro. A política de
     segurança completa (`validate_compose_yaml`) é aplicada ao salvar/implantar,
     não na troca de modo.
   - Criação: o formulário parte de imagem/nome de stack derivados
     (`derive_service_name`, `generate_starter_compose`); Avançado → Simples
     exige ao menos um serviço no YAML.
5. **Criação de stack** (`/docker/compose` → `/docker/create`):
   - Modo Simples é o padrão quando a criação parte de uma imagem. Campos:
     nome da stack (editável), **nome do serviço (editável, derivado da
     imagem por padrão)**, imagem, `container_name`, `restart`, portas,
     volumes, variáveis de ambiente e `.env`. Renomear o serviço na criação
     atualiza a chave em `services` preservando as demais chaves (ex.: rede
     padrão gerada).
   - O POST aceita `mode=simple` + campos ou `mode=advanced` + `compose_content`;
     ambos convergem para `ComposeService.create_stack` (sem alterar validação
     nem política de segurança).
   - Em erro, re-renderiza no modo usado mantendo os valores digitados.
6. **Edição de stack existente** (`/containers/{id}/compose`):
   - Continua sendo o ponto de edição da stack (lê o compose da stack do
     container, já existente). Abre em Simples quando possível; serviço
     pré-selecionado = `service_name` do container.
   - Salvar / Salvar & Aplicar funcionam nos dois modos; em Simples o backend
     aplica os campos sobre o YAML baseline (arquivo em disco ou gerado) e
     segue para `save_compose_file` / `deploy_compose` (em background, como
     hoje).
   - Nome da stack é somente leitura (renomear está fora de escopo).
   - `.env` editável nas duas visões e preservado ao alternar modo.
7. **UI**:
   - Partial/componente compartilhado para abas e campos do formulário entre
     criação e edição; linhas dinâmicas de portas/volumes/ambiente com
     Alpine.js (adicionar/remover linhas; Tab indenta o YAML como hoje).
   - Aviso discreto na edição em modo Simples: salvar pelo formulário
     reescreve o YAML normalizado e preserva campos avançados, mas remove
     comentários.
   - Mensagens de sucesso/erro existentes mantidas nos dois modos.
8. **Segurança**: entradas do formulário passam pela mesma validação de YAML e
   política de segurança; nenhum comando é executado além do fluxo atual.
9. **Validação de linhas do formulário** (decisão do autor): no modo Simples,
   validar levemente o formato das linhas de portas
   (`[ip:]host:container[/proto]` ou apenas `container`), volumes (sintaxe curta
   `origem:destino[:modo]` ou caminho absoluto para volume anônimo) e chave de
   ambiente (`[A-Za-z_][A-Za-z0-9_]*`), devolvendo erro no editor sem
   salvar/implantar. Não tenta validar o schema completo do Compose; isso
   continua a cargo do `docker compose`.

## O que fica para o implementador

- Nomes das rotas de conversão, formato de transporte dos campos repetidos
  (listas repetidas do FastAPI ou JSON em campo oculto), nomes dos partials e
  componentes Alpine, detalhes visuais de ícones/layout e testes adicionais.
- Fallback quando o YAML existente não tem serviço extraível (abrir em
  Avançado com aviso).
- Estilo de normalização de `environment` ao salvar (lista `K=V` é o padrão
  sugerido; preservar o mapa original é aceitável).

## Testes

- Unitários de `ComposeService`: extrair/aplicar campos preservando chaves
  desconhecidas, multi-serviço, chaves de topo, portas/volumes em sintaxe
  longa, `environment` como mapa/lista/passthrough, remoção de chaves
  esvaziadas e round-trip Simples → Avançado → Simples.
- Rotas: criação em modo Simples gera e implanta YAML válido; alternância
  Simples ↔ Avançado; edição de stack existente em modo Simples salva/implanta
  mantendo chaves avançadas; erro de validação re-renderiza no modo correto;
  auth/CSRF continuam exigidos.
- Regressão: testes existentes de compose/docker/containers passando.
