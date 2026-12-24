# Docker Compose — Formulário Simples e YAML Avançado — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Oferecer um modo Simples (formulário) e um modo Avançado (YAML) no mesmo editor de Compose, tanto para criar novas stacks quanto para editar stacks existentes, preservando chaves avançadas do YAML.

**Architecture:** Um módulo puro `app/services/compose_form.py` faz parsing/extração/aplicação não-destrutiva e a máquina de transição de modos usando PyYAML. As rotas existentes de criação (`app/routers/docker.py`) e edição (`app/routers/containers.py`) aceitam `mode=simple|advanced`, convertem o estado em round-trip no servidor e reutilizam `create_stack`, `save_compose_file` e `deploy_compose`. Partials compartilhados (`compose_tabs.html`, `compose_simple_fields.html`) e um componente Alpine `composeForm` desenham as abas e linhas dinâmicas.

**Tech Stack:** FastAPI, Jinja2, HTMX, Alpine.js, PyYAML, pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-docker-compose-form-yaml-design.md`

## Global Constraints

- Sem novas dependências; PyYAML (`pyyaml`) no backend, nenhum parser YAML no frontend.
- O baseline é o YAML atual do editor (campo oculto `compose_content`), não o arquivo em disco; o disco só é lido ao abrir o editor (`get_compose_info`) ou inicialmente na criação (`generate_starter_compose`).
- Aplicar o formulário preserva chaves desconhecidas do serviço, outros serviços e chaves de topo; remove apenas chaves conhecidas cujo campo ficou vazio.
- `restart` ausente no YAML é extraído como `""` (não definir) e só é gravado se o usuário escolher uma política; políticas válidas: `""`, `unless-stopped`, `always`, `on-failure`, `no`.
- Validação de linhas do formulário é leve (portas, volumes, chave de ambiente, imagem, `container_name`, `restart`, nome de serviço); o schema completo do Compose continua a cargo do `docker compose`. A política de segurança (`validate_compose_yaml`) é aplicada ao salvar/implantar, não na troca de modo.
- Alternar Avançado → Simples valida apenas sintaxe/estrutura (mapeamento YAML com `services` não vazio).
- Toda rota nova ou alterada mantém `require_auth` e `require_csrf` (router-level em `/docker` e `/containers`).
- Comandos de teste na raiz do projeto: `.venv\Scripts\python.exe -m pytest ... -q` (Windows) ou `pytest ... -q` (Linux). Python 3.14.
- Não fazer commit sem pedido explícito do usuário.

## Review Focus

- Edições não salvas no modo Avançado não podem se perder ao alternar para Simples, trocar de serviço ou salvar pelo formulário (testes de `transition_editor` e das rotas de conversão/salvar).
- Chaves desconhecidas (`depends_on`, `healthcheck`, `labels`, etc.), outros serviços e chaves de topo (`networks`, `volumes`) devem sobreviver ao salvar pelo formulário (testes de `apply_service_form` e das rotas de salvar/implantar).
- Entrada inválida no formulário (porta/volume/chave de ambiente/imagem) não pode salvar nem implantar e deve manter os valores digitados (testes de validação e das rotas de criar/salvar).
- YAML inválido ou sem `services` vindo do Avançado não pode gerar erro 500 nem formulário vazio: a conversão permanece no Avançado com mensagem de erro (testes de `transition_editor` e das rotas de conversão).
- Rotas POST novas (`/docker/compose/convert`, `/containers/{id}/compose/convert`) exigem autenticação e CSRF, e erros de conversão preservam o modo e os valores submetidos (testes de CSRF e de erro de validação).
- Linhas em sintaxe longa (portas/volumes como dict) e entradas de ambiente sem `=` (passthrough) são preservadas no YAML, apenas não editáveis no formulário (testes de `apply_service_form`).

---

### Task 1: Módulo puro de formulário Compose

**Files:**
- Create: `app/services/compose_form.py`
- Test: `tests/test_compose_form.py`

**Interfaces:**
- Produces:
  - `class ComposeFormError(ValueError)`
  - `RESTART_POLICIES = ("", "unless-stopped", "always", "on-failure", "no")`
  - `@dataclass class EnvRow: key: str; value: str`
  - `@dataclass class ServiceFormData`: campos `source_service: str`, `service_name: str`, `image: str = ""`, `container_name: str = ""`, `restart: str = ""`, `ports: list[str] = field(default_factory=list)`, `volumes: list[str] = field(default_factory=list)`, `environment: list[EnvRow] = field(default_factory=list)`, `services: list[str] = field(default_factory=list)`, `advanced_ports: int = 0`, `advanced_volumes: int = 0`, `advanced_environment: int = 0`
  - `@dataclass class EditorState`: `mode: str`, `compose_content: str`, `form: ServiceFormData | None = None`, `error: str | None = None`
  - `parse_compose_structure(content: str) -> dict`
  - `extract_service_form(content: str, service_name: str | None = None) -> ServiceFormData`
  - `build_form_data(*, source_service: str, service_name: str, image: str, container_name: str, restart: str, ports: list[str], volumes: list[str], env_keys: list[str], env_values: list[str]) -> ServiceFormData`
  - `validate_form_data(form: ServiceFormData, *, baseline_service_has_build: bool = False) -> str | None`
  - `apply_service_form(baseline: str, form: ServiceFormData) -> str`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_compose_form.py`:

```python
import pytest
import yaml

from app.services.compose_form import (
    ComposeFormError,
    EnvRow,
    apply_service_form,
    build_form_data,
    extract_service_form,
    parse_compose_structure,
    validate_form_data,
)

BASELINE = """\
services:
  web:
    image: nginx:alpine
    container_name: my-web
    restart: always
    depends_on:
      - db
    healthcheck:
      test: ["CMD", "true"]
    ports:
      - "8080:80"
    volumes:
      - ./data:/data
    environment:
      - FOO=bar
      - PASS
  db:
    image: postgres:16
networks:
  default: {}
"""


def test_extract_service_form_reads_fields_and_counts_advanced():
    form = extract_service_form(BASELINE, "web")
    assert form.source_service == "web"
    assert form.service_name == "web"
    assert form.services == ["web", "db"]
    assert form.image == "nginx:alpine"
    assert form.container_name == "my-web"
    assert form.restart == "always"
    assert form.ports == ["8080:80"]
    assert form.volumes == ["./data:/data"]
    assert form.environment == [EnvRow("FOO", "bar")]
    assert form.advanced_environment == 1
    assert form.advanced_ports == 0
    assert form.advanced_volumes == 0


def test_extract_service_form_dict_environment_and_fallback_first():
    content = (
        "services:\n"
        "  a:\n"
        "    image: nginx\n"
        "    environment:\n"
        "      A: '1'\n"
        "      B:\n"
        "  b:\n"
        "    image: redis\n"
    )
    form = extract_service_form(content, "missing")
    assert form.source_service == "a"
    assert form.services == ["a", "b"]
    assert form.environment == [EnvRow("A", "1")]
    assert form.advanced_environment == 1


def test_extract_missing_restart_is_empty():
    form = extract_service_form("services:\n  web:\n    image: nginx\n")
    assert form.restart == ""


def test_apply_preserves_unknown_keys_other_services_and_top_level():
    form = extract_service_form(BASELINE, "web")
    form.image = "nginx:1.27"
    form.ports = ["9090:90"]
    form.environment = [EnvRow("NEW", "1")]
    result = yaml.safe_load(apply_service_form(BASELINE, form))
    web = result["services"]["web"]
    assert web["image"] == "nginx:1.27"
    assert web["depends_on"] == ["db"]
    assert web["healthcheck"] == {"test": ["CMD", "true"]}
    assert web["ports"] == ["9090:90"]
    assert web["environment"] == ["NEW=1", "PASS"]
    assert result["services"]["db"] == {"image": "postgres:16"}
    assert result["networks"] == {"default": {}}


def test_apply_preserves_long_syntax_and_removes_empty_keys():
    content = """\
services:
  web:
    image: nginx
    ports:
      - "8080:80"
      - target: 81
        published: "8081"
    volumes:
      - ./a:/a
      - type: bind
        source: /tmp/x
        target: /x
    environment:
      - KEEP=1
      - HOST_PASS
"""
    form = extract_service_form(content)
    assert form.advanced_ports == 1
    assert form.advanced_volumes == 1
    assert form.advanced_environment == 1
    form.ports = []
    form.volumes = []
    form.environment = []
    result = yaml.safe_load(apply_service_form(content, form))
    svc = result["services"]["web"]
    assert svc["ports"] == [{"target": 81, "published": "8081"}]
    assert svc["volumes"] == [{"type": "bind", "source": "/tmp/x", "target": "/x"}]
    assert svc["environment"] == ["HOST_PASS"]


def test_apply_removes_keys_when_fields_empty():
    content = (
        "services:\n"
        "  web:\n"
        "    image: nginx\n"
        "    container_name: old\n"
        "    ports:\n"
        "      - '80:80'\n"
        "    volumes:\n"
        "      - ./a:/a\n"
        "    environment:\n"
        "      - A=1\n"
    )
    form = extract_service_form(content)
    form.container_name = ""
    form.ports = []
    form.volumes = []
    form.environment = []
    result = yaml.safe_load(apply_service_form(content, form))
    assert result["services"]["web"] == {"image": "nginx"}


def test_apply_renames_service_and_rejects_collision():
    content = "services:\n  a:\n    image: nginx\n  b:\n    image: redis\n"
    form = extract_service_form(content, "a")
    form.service_name = "renamed"
    result = yaml.safe_load(apply_service_form(content, form))
    assert list(result["services"]) == ["renamed", "b"]
    assert result["services"]["renamed"]["image"] == "nginx"

    form2 = extract_service_form(content, "a")
    form2.service_name = "b"
    with pytest.raises(ComposeFormError) as exc:
        apply_service_form(content, form2)
    assert "já existe" in str(exc.value)


@pytest.mark.parametrize(
    "overrides,expected",
    [
        ({"image": ""}, "Informe a imagem"),
        ({"image": "bad image"}, "imagem"),
        ({"container_name": "bad name"}, "container_name"),
        ({"restart": "sometimes"}, "restart"),
        ({"ports": ["not-a-port"]}, "Porta inválida"),
        ({"ports": ["8080:80:90:100"]}, "Porta inválida"),
        ({"volumes": ["badvolume"]}, "Volume inválido"),
        ({"volumes": ["./a:"]}, "Volume inválido"),
        ({"environment": [EnvRow("1BAD", "x")]}, "Variável de ambiente inválida"),
        ({"service_name": "bad service"}, "serviço"),
    ],
)
def test_validate_form_data_rejects_invalid(overrides, expected):
    content = "services:\n  web:\n    image: nginx\n"
    form = extract_service_form(content)
    for key, value in overrides.items():
        setattr(form, key, value)
    error = validate_form_data(form)
    assert error is not None
    assert expected in error


def test_validate_allows_missing_image_with_build():
    content = "services:\n  web:\n    build: .\n"
    form = extract_service_form(content)
    assert form.image == ""
    assert validate_form_data(form) is not None
    assert validate_form_data(form, baseline_service_has_build=True) is None


def test_build_form_data_pairs_and_filters_blank_rows():
    form = build_form_data(
        source_service="web",
        service_name="web",
        image="nginx",
        container_name="",
        restart="",
        ports=["80:80"],
        volumes=[],
        env_keys=["A", "", "B"],
        env_values=["1", "", ""],
    )
    assert form.environment == [EnvRow("A", "1"), EnvRow("B", "")]
    assert form.ports == ["80:80"]


@pytest.mark.parametrize(
    "content,fragment",
    [
        ("", "não pode estar vazio"),
        ("services:\n  web:\n   ports: [80:80", "Erro de sintaxe"),
        ("version: '3'\nnetworks: {}", "services"),
        ("services: {}", "ao menos um serviço"),
    ],
)
def test_parse_compose_structure_errors(content, fragment):
    with pytest.raises(ComposeFormError) as exc:
        parse_compose_structure(content)
    assert fragment in str(exc.value)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest tests/test_compose_form.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.services.compose_form'`.

- [ ] **Step 3: Implement `app/services/compose_form.py`**

Regras exatas:

- `parse_compose_structure(content: str) -> dict`:
  - vazio/whitespace → `ComposeFormError("O conteúdo do arquivo compose não pode estar vazio.")`
  - `yaml.safe_load` com `YAMLError` → mensagem no mesmo formato de `ComposeService.validate_compose_yaml` (`Erro de sintaxe no YAML (linha L, coluna C): ...` quando houver `problem_mark`, senão `Erro de sintaxe no YAML: ...`).
  - não é `dict` → `"O arquivo Compose deve ser um mapeamento YAML (objeto)."`
  - `services` ausente ou não é `dict` → `"O arquivo Compose deve conter uma seção 'services' com mapeamento de serviços."`
  - `services` vazio → `"A seção 'services' deve conter ao menos um serviço definido."`
  - serviço cujo valor não é `dict` → `f"O serviço '{name}' deve ser um mapeamento YAML."`
  - **Não** aplica a política de segurança.
- `extract_service_form(content, service_name=None)`:
  - usa `parse_compose_structure`; se `service_name` existir em `services` usa-o, senão usa o primeiro serviço.
  - `restart`: `str(svc.get("restart") or "")` quando string; ausente → `""`.
  - `ports`/`volumes`: entradas `str` viram linhas editáveis; qualquer outra entrada incrementa `advanced_*` e é preservada no apply.
  - `environment`: lista → itens `str` com `=` viram `EnvRow(key, value)` via `split("=", 1)`; itens sem `=` ou não-str incrementam `advanced_environment`; dict → pares com valor não-`None` viram `EnvRow(str(k), valor)` (bool vira `"true"`/`"false"`), valores `None` incrementam `advanced_environment`.
  - `services = list(services.keys())`.
- `build_form_data(...)`: usa `itertools.zip_longest(env_keys, env_values, fillvalue="")`, faz `strip()` nas chaves/linhas de portas/volumes, descarta linha de ambiente com chave e valor vazios, mantém linha com chave vazia e valor preenchido (para a validação acusar), e devolve `ServiceFormData` com `source_service`/`service_name` como recebidos.
- `validate_form_data(form, *, baseline_service_has_build=False) -> str | None`:
  - `service_name` deve casar `^[a-zA-Z0-9][a-zA-Z0-9._-]*$` → `"Nome de serviço inválido: '<name>'."`
  - `image` vazia: se `baseline_service_has_build` é False → `"Informe a imagem do serviço."`; se contém espaço → `"Referência de imagem inválida: '<image>'."`
  - `container_name` não vazio deve casar `^[a-zA-Z0-9][a-zA-Z0-9_.-]*$` → `"Nome de container_name inválido."`
  - `restart` deve estar em `RESTART_POLICIES` → `"Política de restart inválida: '<restart>'."`
  - portas (após strip, ignorando vazias): sem espaços, sufixo opcional `/tcp|/udp|/sctp` removido, dividir por `:` em 1–3 partes; 1 parte = porta contêiner numérica 1–65535; 2 partes = host e contêiner numéricos 1–65535; 3 partes = IP não vazio + host/contêiner numéricos 1–65535; senão `"Porta inválida: '<linha>'. Use [ip:]porta_host:porta_container[/proto]."`
  - volumes (após strip, ignorando vazios): sem espaços; se contém `:` dividir em 2–3 partes com origem e destino não vazios; se não contém `:` deve começar com `/` (volume anônimo); senão `"Volume inválido: '<linha>'. Use origem:destino[:modo] ou /caminho_anonimo."`
  - ambiente: chave vazia com valor preenchido ou chave que não casa `^[A-Za-z_][A-Za-z0-9_]*$` → `"Variável de ambiente inválida: '<chave>'. Use letras, números e '_' e não comece com número."`
  - válido → `None`.
- `apply_service_form(baseline, form) -> str`:
  1. `data = parse_compose_structure(baseline)`; `source = form.source_service.strip() or form.service_name.strip()`; se `source` não existir em `services` → `ComposeFormError(f"Serviço '{source}' não encontrado no compose.")`.
  2. `target = form.service_name.strip() or source`; se `target != source`: se `target in services` → `ComposeFormError(f"Já existe um serviço chamado '{target}'.")`; renomear a chave preservando a ordem de inserção (outros serviços intactos).
  3. `svc = data["services"][target]`; `error = validate_form_data(form, baseline_service_has_build=("build" in svc))`; se erro → `ComposeFormError(error)`.
  4. `image` strip: não vazia seta `svc["image"]`; vazia remove `image` (o build, se existir, permanece).
  5. `container_name` strip: não vazio seta; vazio remove.
  6. `restart` strip: não vazio seta; vazio remove.
  7. `ports`: novas linhas editadas (strip, não vazias) + itens antigos não-`str` preservados; se lista final vazia remove `ports`, senão seta.
  8. `volumes`: mesma regra de portas.
  9. `environment`: pares `EnvRow` viram `f"{key}={value}"` (key com strip) + itens antigos preservados: lista → itens que não são `str` ou não contêm `=`; dict → chaves com valor `None` viram `key` (passthrough); se lista final vazia remove `environment`, senão seta. Observação: environment em dict vira lista no YAML salvo.
  10. `yaml.safe_dump(data, sort_keys=False, default_flow_style=False, allow_unicode=True)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest tests/test_compose_form.py tests/test_compose_service.py -q`
Expected: PASS (todos).

---

### Task 2: Máquina de transição de modos (`transition_editor`)

**Files:**
- Modify: `app/services/compose_form.py` (adicionar `transition_editor`)
- Modify: `tests/test_compose_form.py` (adicionar testes)

**Interfaces:**
- Consumes: `EditorState`, `ComposeFormError`, `apply_service_form`, `extract_service_form`, `parse_compose_structure`.
- Produces: `transition_editor(*, current_mode: str, target_mode: str, compose_content: str, form: ServiceFormData | None = None, selected_service: str | None = None) -> EditorState`

Regras exatas de `transition_editor`:
- Se `target_mode` não for `"simple"` nem `"advanced"` → `EditorState(mode=current_mode, compose_content=compose_content, form=form, error="Modo inválido.")`.
- `target == "advanced"`:
  - se `current == "simple"`: se `form is None` → erro `"Formulário ausente."` no modo simple; tenta `new_yaml = apply_service_form(compose_content, form)`; em `ComposeFormError` → `EditorState("simple", compose_content, form, str(exc))`; senão `EditorState("advanced", new_yaml, None)`.
  - se `current == "advanced"` → devolve `EditorState("advanced", compose_content, None)`.
- `target == "simple"`:
  - se `current == "advanced"`: tenta `extracted = extract_service_form(compose_content, selected_service)`; em `ComposeFormError` → `EditorState("advanced", compose_content, None, str(exc))`; senão `EditorState("simple", compose_content, extracted)`.
  - se `current == "simple"`: se `form is None` → erro `"Formulário ausente."`; se `selected_service` preenchido e diferente de `form.source_service`: primeiro aplica `form` ao baseline (`apply_service_form`); em erro devolve estado simple atual com erro; depois extrai os campos do novo serviço com `extract_service_form(applied_yaml, selected_service)` (erro → estado simple original com erro); senão devolve `EditorState("simple", compose_content, form)`.

- [ ] **Step 1: Write the failing tests**

Append em `tests/test_compose_form.py` (adicionar `transition_editor` ao import):

```python
TWO_SERVICES = """\
services:
  a:
    image: nginx:1
    ports:
      - "80:80"
  b:
    image: redis:7
"""


def test_transition_simple_to_advanced_applies_form():
    form = extract_service_form(TWO_SERVICES, "a")
    form.image = "nginx:2"
    state = transition_editor(
        current_mode="simple",
        target_mode="advanced",
        compose_content=TWO_SERVICES,
        form=form,
    )
    assert state.mode == "advanced"
    assert state.form is None
    assert state.error is None
    assert state.compose_content == apply_service_form(TWO_SERVICES, form)


def test_transition_simple_invalid_stays_simple_with_error():
    form = extract_service_form(TWO_SERVICES, "a")
    form.image = ""
    state = transition_editor(
        current_mode="simple",
        target_mode="advanced",
        compose_content=TWO_SERVICES,
        form=form,
    )
    assert state.mode == "simple"
    assert state.form is form
    assert state.compose_content == TWO_SERVICES
    assert "Informe a imagem" in state.error


def test_transition_advanced_to_simple_extracts_selected_service():
    state = transition_editor(
        current_mode="advanced",
        target_mode="simple",
        compose_content=TWO_SERVICES,
        selected_service="b",
    )
    assert state.mode == "simple"
    assert state.form.source_service == "b"
    assert state.form.image == "redis:7"
    assert state.compose_content == TWO_SERVICES
    assert state.error is None


def test_transition_advanced_invalid_yaml_stays_advanced():
    bad = "services:\n  a:\n   ports: [80:80"
    state = transition_editor(
        current_mode="advanced",
        target_mode="simple",
        compose_content=bad,
    )
    assert state.mode == "advanced"
    assert state.form is None
    assert "Erro de sintaxe" in state.error


def test_transition_advanced_missing_services_stays_advanced():
    state = transition_editor(
        current_mode="advanced",
        target_mode="simple",
        compose_content="version: '3'\nnetworks: {}",
    )
    assert state.mode == "advanced"
    assert "services" in state.error


def test_transition_simple_switch_service_preserves_edits():
    form = extract_service_form(TWO_SERVICES, "a")
    form.image = "nginx:9"
    state = transition_editor(
        current_mode="simple",
        target_mode="simple",
        compose_content=TWO_SERVICES,
        form=form,
        selected_service="b",
    )
    assert state.mode == "simple"
    assert state.form.source_service == "b"
    assert state.form.image == "redis:7"
    assert state.error is None
    applied = yaml.safe_load(state.compose_content)
    assert applied["services"]["a"]["image"] == "nginx:9"
    assert applied["services"]["b"]["image"] == "redis:7"


def test_transition_invalid_target_mode_returns_error():
    state = transition_editor(
        current_mode="advanced",
        target_mode="weird",
        compose_content=TWO_SERVICES,
    )
    assert state.mode == "advanced"
    assert state.error == "Modo inválido."
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest tests/test_compose_form.py -q`
Expected: FAIL with `ImportError`/`AttributeError` para `transition_editor`.

- [ ] **Step 3: Implement `transition_editor` em `app/services/compose_form.py`**

Seguir exatamente as regras acima. Retornar sempre `EditorState` (nunca levantar exceção).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest tests/test_compose_form.py -q`
Expected: PASS.

---

### Task 3: Criação de stack — rotas, partials compartilhados e Alpine

**Files:**
- Create: `app/routers/compose_shared.py` (dependência `service_form_from_fields`)
- Modify: `app/routers/docker.py` (`compose_editor`, novo `convert_create_compose` em `POST /docker/compose/convert`, `create_stack` em `POST /docker/create`)
- Create: `app/templates/partials/compose_tabs.html`
- Create: `app/templates/partials/compose_simple_fields.html`
- Modify: `app/templates/partials/create_compose.html`
- Modify: `app/static/js/alpine-components.js` (adicionar `composeForm`)
- Test: `tests/test_docker_router.py`

**Interfaces:**
- Consumes: `EditorState`, `ServiceFormData`, `ComposeFormError`, `extract_service_form`, `apply_service_form`, `transition_editor`, `build_form_data`.
- Produces:
  - `app/routers/compose_shared.py`: `service_form_from_fields(source_service: str = Form(""), service_name: str = Form(""), image: str = Form(""), container_name: str = Form(""), restart: str = Form(""), ports: list[str] = Form(default=[]), volumes: list[str] = Form(default=[]), env_key: list[str] = Form(default=[]), env_value: list[str] = Form(default=[])) -> ServiceFormData` (chama `build_form_data`).
  - Contexto do template `create_compose.html`: `mode`, `form`, `compose_content`, `env_content`, `stack_name`, `image`, `error`, `is_creation=True`, `convert_url="/docker/compose/convert"`, `convert_target="#compose-creator"`.
  - Contexto do partial `compose_tabs.html`: `mode`, `convert_url`, `convert_target`.
  - Contexto do partial `compose_simple_fields.html`: `form`, `is_creation`, `stack_name`, `convert_url`, `convert_target`.

Regras das rotas em `app/routers/docker.py`:
- `GET /docker/compose?image=...`:
  - com imagem: `compose_content = compose_svc.generate_starter_compose(image_ref)`, `stack_name = compose_svc.derive_service_name(image_ref)`; tenta `form = extract_service_form(compose_content)` → `EditorState("simple", compose_content, form)`; em `ComposeFormError` → `EditorState("advanced", compose_content, None, str(exc))`.
  - sem imagem: `EditorState("advanced", "", None, "Informe uma imagem para gerar o Compose.")`, `stack_name = ""`, `image = ""`.
- `POST /docker/compose/convert` (novo, `user: str = Depends(require_auth)`):
  - params: `mode: str = Form("simple")`, `target_mode: str = Form(...)`, `compose_content: str = Form("")`, `stack_name: str = Form("")`, `env_content: str | None = Form(None)`, `selected_service: str | None = Form(None)`, `initial_image: str = Form("")`, `submitted_form: ServiceFormData = Depends(service_form_from_fields)`.
  - normaliza `mode` para `"advanced"` se não for `"simple"`/`"advanced"`.
  - `state = transition_editor(current_mode=mode, target_mode=target_mode, compose_content=compose_content, form=submitted_form if mode == "simple" else None, selected_service=selected_service or None)`.
  - `image` de contexto = `state.form.image` se `state.form` senão `submitted_form.image or initial_image`.
  - renderiza `partials/create_compose.html` com o contexto acima (`error=state.error`).
- `POST /docker/create`:
  - params: `stack_name: str = Form(...)`, `compose_content: str = Form(...)`, `env_content: str | None = Form(None)`, `mode: str = Form("advanced")`, `initial_image: str = Form("")`, `submitted_form: ServiceFormData = Depends(service_form_from_fields)`, `user`, `compose_svc`, `hub_cache`.
  - normaliza `mode`; se `mode == "simple"`: `final_yaml = apply_service_form(compose_content, submitted_form)`; em `ComposeFormError` renderiza editor simple com `error=str(exc)`, baseline `compose_content`, `form=submitted_form`, `stack_name` e `image=submitted_form.image` (sem chamar `create_stack`). Se `mode == "advanced"`: `final_yaml = compose_content`.
  - chama `compose_svc.create_stack(stack_name, final_yaml, env_content)`.
  - sucesso: `for used in compose_svc.extract_images(final_yaml): hub_cache.record_used_image(used, stack_name)` e devolve `partials/create_result.html` (como hoje).
  - falha: renderiza editor no `mode` usado com `error=message`, `compose_content=final_yaml`, `form=submitted_form if mode == "simple" else None`, `image=submitted_form.image or initial_image`.
  - manter `success=None`/`output` não usados no template de criação.

Regras dos templates/JS:
- `compose_tabs.html`: barra de abas com botões `Simples`, `Avançado`, `.env`.
  - Aba ativa controlada por `tab` do Alpine (`:class="tab === 'simple' ..."`).
  - Quando `mode == "simple"`, botão Simples usa `type="button" @click="tab = 'simple'"`; quando `mode == "advanced"`, botão Simples usa `type="button" hx-post="{{ convert_url }}" hx-vals='{"target_mode":"simple"}' hx-include="#compose-form" hx-target="{{ convert_target }}" hx-swap="outerHTML"`.
  - Avançado espelha a lógica com `target_mode: "advanced"` e `tab = 'advanced'`.
  - `.env`: `type="button" @click="tab = 'env'"`.
- `compose_simple_fields.html`:
  - Nome da stack: input `name="stack_name"` com `value="{{ stack_name }}"`; `readonly` quando `not is_creation`.
  - Hidden `<input type="hidden" name="source_service" value="{{ form.source_service }}">`.
  - Se `is_creation`: input `name="service_name"` `value="{{ form.service_name }}"`.
  - Se não `is_creation`: `<select name="selected_service" hx-post="{{ convert_url }}" hx-trigger="change" hx-vals='{"target_mode":"simple"}' hx-include="#compose-form" hx-target="{{ convert_target }}" hx-swap="outerHTML">` com `<option>` para cada `form.services`, selecionado se igual a `form.source_service`; e hidden `name="service_name"` com `value="{{ form.source_service }}"`.
  - Input `name="image"` `value="{{ form.image }}"` (sem `required` HTML para permitir serviço só com `build`; validação no servidor).
  - Input `name="container_name"` `value="{{ form.container_name }}"`.
  - Select `name="restart"` com opções `""` (label "Padrão (não definir)"), `unless-stopped`, `always`, `on-failure`, `no`, marcando `form.restart`.
  - Portas: container `data-rows="ports"` com uma `<div data-row>` por `p in form.ports` contendo `<input type="text" name="ports" value="{{ p }}" placeholder="8080:80" class="field">` e botão `type="button" @click="$el.closest('[data-row]').remove()"`; `<template data-row-template="ports">` com a mesma linha vazia; botão `type="button" @click="addRow('ports')"` "Adicionar porta".
  - Volumes: idem `data-rows="volumes"`, `name="volumes"`, placeholder `./dados:/data`, template `volumes`, botão "Adicionar volume".
  - Variáveis: container `data-rows="env"`, uma linha `data-row` por `row in form.environment` com `<input name="env_key" value="{{ row.key }}" placeholder="CHAVE">` e `<input name="env_value" value="{{ row.value }}" placeholder="valor">` + botão remover; template `data-row-template="env"` com os dois inputs vazios; botão "Adicionar variável".
  - Se `form.advanced_ports + form.advanced_volumes + form.advanced_environment > 0`: texto discreto informando que itens em sintaxe avançada são preservados no YAML e editáveis apenas no modo Avançado.
  - Aviso discreto (quando `not is_creation`): salvar pelo formulário reescreve o YAML normalizado e preserva campos avançados, mas remove comentários.
- `create_compose.html`:
  - Raiz `<div id="compose-creator" x-data="composeForm('{{ mode }}')" ...>`.
  - Form `<form id="compose-form" hx-post="/docker/create" hx-target="#image-detail" hx-swap="innerHTML" ...>`, com hidden `name="mode"` = `{{ mode }}` e hidden `name="initial_image"` = `{{ image }}`.
  - Mostra alert de erro se `error`.
  - Inclui `partials/compose_tabs.html`; quando `mode == "simple"`: `<textarea name="compose_content" hidden>{{ compose_content }}</textarea>`, `<div x-show="tab !== 'env'">{% include "partials/compose_simple_fields.html" %}</div>` e painel `.env` (`x-show="tab === 'env'" x-cloak`) com `<textarea name="env_content" rows="16" ...>{{ env_content or "" }}</textarea>`.
  - Quando `mode == "advanced"`: painel YAML (`<div x-show="tab !== 'env'">`) com `<textarea name="compose_content" id="compose-content" rows="16" spellcheck="false" autocapitalize="off" autocomplete="off" @keydown.tab.prevent="indent($event)" class="textarea-code">{{ compose_content }}</textarea>` e painel `.env` igual ao acima com `@keydown.tab.prevent="indent($event)"`.
  - Botão submit "Implantar" (`btn btn-primary`).
- `alpine-components.js`: adicionar dentro de `alpine:init`:
  - `Alpine.data("composeForm", function (initialTab) { return { tab: initialTab || "simple", setTab(next) { this.tab = next; }, addRow(kind) { /* clona template[data-row-template=kind] e anexa em [data-rows=kind], foca o primeiro input */ }, indent(event) { /* mesma lógica de composeEditor.indent (2 espaços, selectionStart/End) */ } }; });`
  - Manter `composeEditor` existente intacto.

- [ ] **Step 1: Write the failing tests**

Em `tests/test_docker_router.py`, adicionar `import yaml` se não existir e os testes:

```python
STARTER_YAML = (
    "services:\n"
    "  jellyfin:\n"
    "    image: jellyfin/jellyfin:latest\n"
    "    restart: unless-stopped\n"
    "    networks: [stackpilot_net]\n"
    "networks:\n"
    "  stackpilot_net:\n"
    "    external: true\n"
)


def test_compose_editor_renders_simple_mode_by_default():
    mock_compose = MagicMock()
    mock_compose.generate_starter_compose.return_value = STARTER_YAML
    mock_compose.derive_service_name.return_value = "jellyfin"
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        r = _client().get("/docker/compose?image=jellyfin/jellyfin:latest")
        assert r.status_code == 200
        assert "Simples" in r.text and "Avançado" in r.text
        assert 'name="service_name"' in r.text
        assert 'value="jellyfin"' in r.text
        assert 'name="image"' in r.text
        assert "image: jellyfin/jellyfin:latest" in r.text
        assert 'name="compose_content"' in r.text
    finally:
        app.dependency_overrides.clear()


def test_compose_convert_simple_to_advanced_generates_yaml():
    r = _client().post(
        "/docker/compose/convert",
        data={
            "mode": "simple",
            "target_mode": "advanced",
            "compose_content": "services:\n  web:\n    image: nginx:latest\n",
            "stack_name": "site",
            "source_service": "web",
            "service_name": "web",
            "image": "nginx:1.27",
            "container_name": "my-web",
            "restart": "unless-stopped",
            "ports": ["8080:80"],
            "volumes": ["./data:/data"],
            "env_key": ["FOO"],
            "env_value": ["bar"],
            "env_content": "",
        },
    )
    assert r.status_code == 200
    assert "nginx:1.27" in r.text
    assert "8080:80" in r.text
    assert "FOO=bar" in r.text
    assert 'name="compose_content"' in r.text


def test_compose_convert_advanced_to_simple_extracts_selected_service():
    content = "services:\n  a:\n    image: nginx:1\n  b:\n    image: redis:7\n"
    r = _client().post(
        "/docker/compose/convert",
        data={
            "mode": "advanced",
            "target_mode": "simple",
            "compose_content": content,
            "selected_service": "b",
            "stack_name": "app",
            "initial_image": "",
        },
    )
    assert r.status_code == 200
    assert 'value="redis:7"' in r.text
    assert 'name="service_name"' in r.text or 'name="selected_service"' in r.text


def test_compose_convert_invalid_yaml_stays_advanced():
    r = _client().post(
        "/docker/compose/convert",
        data={
            "mode": "advanced",
            "target_mode": "simple",
            "compose_content": "services:\n  a:\n   ports: [80:80",
            "stack_name": "app",
        },
    )
    assert r.status_code == 200
    assert "Erro de sintaxe" in r.text
    assert 'name="compose_content"' in r.text


def test_create_stack_simple_mode_builds_yaml_and_records_images():
    mock_compose = MagicMock()
    mock_compose.create_stack.return_value = (True, "Stack criada")
    mock_compose.extract_images.return_value = ["nginx:1.27"]
    mock_cache = MagicMock()
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    app.dependency_overrides[get_hub_cache] = lambda: mock_cache
    baseline = (
        "services:\n  web:\n    image: nginx:latest\n    networks: [stackpilot_net]\n"
        "networks:\n  stackpilot_net:\n    external: true\n"
    )
    try:
        r = _client().post(
            "/docker/create",
            data={
                "mode": "simple",
                "stack_name": "site",
                "compose_content": baseline,
                "source_service": "web",
                "service_name": "web",
                "image": "nginx:1.27",
                "container_name": "",
                "restart": "unless-stopped",
                "ports": ["8080:80"],
                "volumes": [],
                "env_key": [],
                "env_value": [],
                "env_content": "",
            },
        )
        assert r.status_code == 200
        assert "Stack criada" in r.text
        args, _ = mock_compose.create_stack.call_args
        assert args[0] == "site"
        created = yaml.safe_load(args[1])
        assert created["services"]["web"]["image"] == "nginx:1.27"
        assert created["services"]["web"]["ports"] == ["8080:80"]
        assert created["networks"] == {"stackpilot_net": {"external": True}}
        mock_cache.record_used_image.assert_called_once_with("nginx:1.27", "site")
    finally:
        app.dependency_overrides.clear()


def test_create_stack_simple_validation_error_keeps_form_values():
    mock_compose = MagicMock()
    mock_cache = MagicMock()
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    app.dependency_overrides[get_hub_cache] = lambda: mock_cache
    try:
        r = _client().post(
            "/docker/create",
            data={
                "mode": "simple",
                "stack_name": "site",
                "compose_content": "services:\n  web:\n    image: nginx\n",
                "source_service": "web",
                "service_name": "web",
                "image": "nginx",
                "restart": "",
                "ports": ["not-a-port"],
                "env_content": "",
            },
        )
        assert r.status_code == 200
        assert "Porta inválida" in r.text
        assert 'value="not-a-port"' in r.text
        assert 'value="site"' in r.text
        mock_compose.create_stack.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_compose_convert_requires_csrf():
    c = TestClient(app)
    login_token = _extract_csrf(c.get("/login").text)
    c.post(
        "/login",
        data={"username": "admin", "password": "admin", "csrf_token": login_token},
    )
    r = c.post(
        "/docker/compose/convert",
        data={
            "mode": "simple",
            "target_mode": "advanced",
            "compose_content": "services:\n  a:\n    image: nginx\n",
        },
    )
    assert r.status_code == 403
```

Nota: o teste `test_compose_editor_prefills` existente continua valendo (`image: jellyfin/...` aparece no baseline oculto). Os testes existentes de `/docker/create` sem `mode` usam o padrão `advanced`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest tests/test_docker_router.py -q`
Expected: FAIL nos novos testes (404 em `/docker/compose/convert`, falta de campos/abas no HTML).

- [ ] **Step 3: Implement `compose_shared.py`, rotas de `docker.py`, partials e `composeForm`**

Seguir as regras das rotas, templates e JS descritas acima. Reaproveitar classes CSS existentes (`field`, `field-label`, `textarea-code`, `btn`, `btn-outline`, `btn-ghost`, `btn-primary`, `btn-sm`, `alert alert-error`, `seal`). Não alterar as rotas `/docker/images/*`, `/hub/*` nem o fluxo de imagens.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest tests/test_docker_router.py tests/test_routers.py -q`
Expected: PASS em todos (incluindo os testes existentes de criação em modo avançado).

---

### Task 4: Edição de stack existente — rotas de container e template do editor

**Files:**
- Modify: `app/routers/containers.py` (`get_container_compose`, novo `convert_container_compose` em `POST /containers/{container_id}/compose/convert`, `save_or_deploy_container_compose`)
- Modify: `app/templates/partials/container_compose.html`
- Test: `tests/test_routers.py`

**Interfaces:**
- Consumes: `service_form_from_fields`; `EditorState`, `ServiceFormData`, `ComposeFormError`, `extract_service_form`, `apply_service_form`, `transition_editor`; partials `compose_tabs.html` e `compose_simple_fields.html`.
- Produces:
  - Helper local `_render_editor(request, *, container_id: str, info, state: EditorState, env_content: str | None, stack_name: str = "", success: str | None = None, output: str | None = None, error: str | None = None, selected_service: str = "")` que renderiza `partials/container_compose.html` com contexto `container_id`, `info`, `mode=state.mode`, `form=state.form`, `compose_content=state.compose_content`, `env_content`, `stack_name`, `success`, `output`, `error=(error if error is not None else state.error)`, `is_creation=False`, `selected_service=(selected_service or (state.form.source_service if state.form else ""))`, `convert_url=f"/containers/{container_id}/compose/convert"`, `convert_target="#container-compose"`.
  - `stack_name = info.stack_name` se `info` senão `""`.

Regras das rotas em `app/routers/containers.py`:
- `GET /containers/{container_id}/compose`:
  - depois de `info = compose_svc.get_compose_info(cid)` (erros como hoje), se `info`: tenta `form = extract_service_form(info.compose_content, info.service_name)` → `EditorState("simple", info.compose_content, form)`; em `ComposeFormError` → `EditorState("advanced", info.compose_content, None, str(exc))` (abre em Avançado com aviso). Se `info is None` → `EditorState("advanced", "", None)`.
  - `env_content = info.env_content if info else None`.
  - retorna `_render_editor(...)` com `error=error` (erro original de carregamento) e `selected_service=(info.service_name if info else "")`.
- `POST /containers/{container_id}/compose/convert` (novo):
  - `cid = _validate_container_id(...)`; params `mode: str = Form("simple")`, `target_mode: str = Form(...)`, `compose_content: str = Form("")`, `env_content: str | None = Form(None)`, `selected_service: str | None = Form(None)`, `submitted_form: ServiceFormData = Depends(service_form_from_fields)`, `user: str = Depends(require_auth)`, `compose_svc: ComposeService = Depends(get_compose_service)`.
  - tenta carregar `info = compose_svc.get_compose_info(cid)` em try/except (em erro loga/ignora, `info=None`).
  - normaliza `mode`; `state = transition_editor(current_mode=mode, target_mode=target_mode, compose_content=compose_content, form=submitted_form if mode == "simple" else None, selected_service=selected_service or None)`.
  - `render_selected = state.form.source_service if state.form else (selected_service or submitted_form.source_service)`.
  - retorna `_render_editor(...)` com `env_content=env_content` e `selected_service=render_selected`.
- `POST /containers/{container_id}/compose`:
  - adicionar `mode: str = Form("advanced")`, `selected_service: str | None = Form(None)` e `submitted_form: ServiceFormData = Depends(service_form_from_fields)`.
  - normaliza `mode`; `final_yaml = compose_content`; se `mode == "simple"`: tenta `final_yaml = apply_service_form(compose_content, submitted_form)`; em `ComposeFormError`: carrega `info` (try/except) e retorna `_render_editor(...)` em modo simple com `error=str(exc)`, baseline `compose_content`, `form=submitted_form`, `env_content=env_content` (não salva nem enfileira).
  - fluxo de `action == "deploy"`: enfileira task usando `final_yaml` (como hoje), título igual; retorna editor no `mode` submetido com `state=EditorState(mode, final_yaml, submitted_form if mode == "simple" else None)`, `info=None`, `env_content=env_content`, `success="Implantação iniciada em segundo plano."`, headers `task_started_headers(record)` (manter texto exato).
  - fluxo de save: chama `save_compose_file(cid, final_yaml, env_content)` como hoje; em sucesso `success = f"Arquivo salvo com sucesso em '{saved_path.name}'!"`; em `ValueError`/erro inesperado mantém mensagens atuais. Depois tenta recarregar `info` via `get_compose_info(cid)`; se `error` e `info is not None`, sobrescreve `info.compose_content = final_yaml` e `info.env_content = env_content` (como hoje) para não perder o conteúdo digitado; `yaml_content = info.compose_content` se `info is not None`, senão `final_yaml`.
  - monta estado de renderização: se `mode == "simple"`: tenta `extracted = extract_service_form(yaml_content, submitted_form.source_service or submitted_form.service_name)` → `EditorState("simple", yaml_content, extracted, error)`; em `ComposeFormError` → `EditorState("advanced", yaml_content, None, error)`. Se `mode == "advanced"` → `EditorState("advanced", yaml_content, None, error)`.
  - `env_content` de renderização: se `info is not None` e `info.env_content is not None` usa `info.env_content`; senão usa `env_content` submetido.
  - retorna `_render_editor(...)` com `success`, `output=None`, `error=error`, `selected_service=(state.form.source_service if state.form else (selected_service or ""))`.
- `container_compose.html`:
  - Raiz `<div id="container-compose" x-data="composeForm('{{ mode }}')" ...>` mantendo header atual (título, badges, caminho, botão Fechar).
  - Manter aviso de `info.is_generated`, alertas de `error`/`success`/`output` como hoje.
  - Condição do form: `{% if info or compose_content is defined %}`.
  - Form `<form id="compose-form" hx-post="/containers/{{ container_id }}/compose" hx-target="#container-compose" hx-swap="outerHTML" class="space-y-3">` com hidden `name="mode"` = `{{ mode }}`.
  - Inclui `partials/compose_tabs.html`.
  - Modo advanced: `<input type="hidden" name="selected_service" value="{{ selected_service }}">`, textarea `name="compose_content"` visível (`x-show="tab !== 'env'"`, `@keydown.tab.prevent="indent($event)"`, `class="textarea-code"`, `required`, `rows="16"`, `spellcheck="false"`, `autocapitalize="off"`, `autocomplete="off"`) com `{{ compose_content }}` e painel `.env` (`x-show="tab === 'env'" x-cloak`) com textarea `name="env_content"` `rows="16"` etc. com `{{ env_content or "" }}`.
  - Modo simple: `<textarea name="compose_content" hidden>{{ compose_content }}</textarea>`; `<div x-show="tab !== 'env'">{% include "partials/compose_simple_fields.html" %}</div>`; painel `.env` com textarea `name="env_content"` `rows="10"` `class="textarea-code"` e `{{ env_content or "" }}`.
  - Botões atuais: `Salvar` (`name="action" value="save"`) e `Salvar &amp; Aplicar` (`name="action" value="deploy"`), no mesmo rodapé.

- [ ] **Step 1: Write the failing tests**

Adicionar em `tests/test_routers.py` (usar `_authed_client`, `ComposeInfo`, `app.dependency_overrides` já importados):

```python
def test_get_container_compose_simple_mode_prefills_fields():
    mock_compose = MagicMock()
    mock_compose.get_compose_info.return_value = ComposeInfo(
        container_id="c_123",
        container_name="my_web",
        stack_name="webstack",
        service_name="web",
        file_path=Path("/opt/stacks/webstack/compose.yaml"),
        compose_content=(
            "services:\n"
            "  web:\n"
            "    image: nginx:alpine\n"
            "    ports:\n"
            "      - '8080:80'\n"
            "    environment:\n"
            "      - FOO=bar\n"
        ),
        env_content="PORT=80\n",
        is_generated=False,
        exists_on_disk=True,
    )
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        resp = _authed_client().get("/containers/c_123/compose")
        assert resp.status_code == 200
        assert "Simples" in resp.text and "Avançado" in resp.text
        assert 'name="service_name"' in resp.text or 'name="selected_service"' in resp.text
        assert 'value="nginx:alpine"' in resp.text
        assert 'value="8080:80"' in resp.text
        assert 'value="FOO"' in resp.text
        assert 'value="bar"' in resp.text
        assert "PORT=80" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_save_container_compose_simple_preserves_unknown_keys():
    baseline = (
        "services:\n"
        "  web:\n"
        "    image: nginx:alpine\n"
        "    ports:\n"
        "      - '8080:80'\n"
        "    depends_on:\n"
        "      - db\n"
        "    healthcheck:\n"
        "      test: ['CMD', 'true']\n"
        "  db:\n"
        "    image: postgres:16\n"
    )
    info = ComposeInfo(
        container_id="c_123",
        container_name="my_web",
        stack_name="webstack",
        service_name="web",
        file_path=Path("/opt/stacks/webstack/compose.yaml"),
        compose_content=baseline,
        env_content=None,
        is_generated=False,
        exists_on_disk=True,
    )
    mock_compose = MagicMock()
    mock_compose.save_compose_file.return_value = Path("/opt/stacks/webstack/compose.yaml")
    mock_compose.get_compose_info.return_value = info
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        resp = _authed_client().post(
            "/containers/c_123/compose",
            data={
                "mode": "simple",
                "compose_content": baseline,
                "source_service": "web",
                "service_name": "web",
                "image": "nginx:1.27",
                "container_name": "",
                "restart": "",
                "ports": ["9090:90"],
                "volumes": [],
                "env_key": [],
                "env_value": [],
                "env_content": "",
                "action": "save",
            },
        )
        assert resp.status_code == 200
        assert "Arquivo salvo com sucesso" in resp.text
        _, kwargs = mock_compose.save_compose_file.call_args
        saved = yaml.safe_load(kwargs["compose_content"])
        assert saved["services"]["web"]["image"] == "nginx:1.27"
        assert saved["services"]["web"]["ports"] == ["9090:90"]
        assert saved["services"]["web"]["depends_on"] == ["db"]
        assert saved["services"]["web"]["healthcheck"] == {"test": ["CMD", "true"]}
        assert saved["services"]["db"] == {"image": "postgres:16"}
    finally:
        app.dependency_overrides.clear()


def test_save_container_compose_simple_invalid_keeps_form():
    mock_compose = MagicMock()
    mock_compose.get_compose_info.return_value = ComposeInfo(
        container_id="c_123",
        container_name="my_web",
        stack_name="webstack",
        service_name="web",
        file_path=Path("/opt/stacks/webstack/compose.yaml"),
        compose_content="services:\n  web:\n    image: nginx:alpine\n",
        env_content=None,
        is_generated=False,
        exists_on_disk=True,
    )
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        resp = _authed_client().post(
            "/containers/c_123/compose",
            data={
                "mode": "simple",
                "compose_content": "services:\n  web:\n    image: nginx:alpine\n",
                "source_service": "web",
                "service_name": "web",
                "image": "nginx:alpine",
                "restart": "",
                "ports": ["not-a-port"],
                "env_content": "",
                "action": "save",
            },
        )
        assert resp.status_code == 200
        assert "Porta inválida" in resp.text
        assert 'value="not-a-port"' in resp.text
        mock_compose.save_compose_file.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_deploy_container_compose_simple_enqueues_modified_yaml():
    mock_compose = MagicMock()
    mock_compose.deploy_compose.return_value = (True, "ok")
    stub = _StubTaskService()
    baseline = (
        "services:\n"
        "  web:\n"
        "    image: nginx:alpine\n"
        "    depends_on:\n"
        "      - db\n"
        "  db:\n"
        "    image: postgres:16\n"
    )
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post(
            "/containers/c_123/compose",
            data={
                "mode": "simple",
                "compose_content": baseline,
                "source_service": "web",
                "service_name": "web",
                "image": "nginx:1.27",
                "restart": "",
                "ports": ["9090:90"],
                "env_content": "",
                "action": "deploy",
            },
        )
        assert resp.status_code == 200
        assert "Implanta\u00e7\u00e3o iniciada em segundo plano." in resp.text
        assert len(stub.fns) == 1
        stub.fns[0]()
        _, kwargs = mock_compose.deploy_compose.call_args
        deployed = yaml.safe_load(kwargs["compose_content"])
        assert deployed["services"]["web"]["image"] == "nginx:1.27"
        assert deployed["services"]["web"]["ports"] == ["9090:90"]
        assert deployed["services"]["web"]["depends_on"] == ["db"]
    finally:
        app.dependency_overrides.clear()


def test_edit_compose_convert_advanced_to_simple_and_back():
    mock_compose = MagicMock()
    mock_compose.get_compose_info.return_value = ComposeInfo(
        container_id="c_123",
        container_name="my_web",
        stack_name="webstack",
        service_name="web",
        file_path=Path("/opt/stacks/webstack/compose.yaml"),
        compose_content="services:\n  web:\n    image: nginx\n",
        env_content=None,
        is_generated=False,
        exists_on_disk=True,
    )
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        client = _authed_client()
        r1 = client.post(
            "/containers/c_123/compose/convert",
            data={
                "mode": "advanced",
                "target_mode": "simple",
                "compose_content": "services:\n  web:\n    image: nginx\n",
                "selected_service": "web",
                "env_content": "",
            },
        )
        assert r1.status_code == 200
        assert 'value="nginx"' in r1.text
        r2 = client.post(
            "/containers/c_123/compose/convert",
            data={
                "mode": "simple",
                "target_mode": "advanced",
                "compose_content": "services:\n  web:\n    image: nginx\n    depends_on: [db]\n",
                "source_service": "web",
                "service_name": "web",
                "image": "nginx:1.27",
                "restart": "",
                "ports": ["8080:80"],
                "env_content": "",
            },
        )
        assert r2.status_code == 200
        assert "depends_on" in r2.text
        assert "nginx:1.27" in r2.text
        assert "8080:80" in r2.text
        assert 'name="selected_service" value="web"' in r2.text
    finally:
        app.dependency_overrides.clear()


def test_edit_compose_simple_switch_service_preserves_edits():
    mock_compose = MagicMock()
    mock_compose.get_compose_info.return_value = ComposeInfo(
        container_id="c_123",
        container_name="my_web",
        stack_name="webstack",
        service_name="a",
        file_path=Path("/opt/stacks/webstack/compose.yaml"),
        compose_content="services:\n  a:\n    image: nginx\n  b:\n    image: redis:7\n",
        env_content=None,
        is_generated=False,
        exists_on_disk=True,
    )
    app.dependency_overrides[get_compose_service] = lambda: mock_compose
    try:
        r = _authed_client().post(
            "/containers/c_123/compose/convert",
            data={
                "mode": "simple",
                "target_mode": "simple",
                "compose_content": "services:\n  a:\n    image: nginx\n  b:\n    image: redis:7\n",
                "source_service": "a",
                "service_name": "a",
                "selected_service": "b",
                "image": "nginx:9",
                "restart": "",
                "env_content": "",
            },
        )
        assert r.status_code == 200
        assert "nginx:9" in r.text
        assert 'value="redis:7"' in r.text
    finally:
        app.dependency_overrides.clear()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest tests/test_routers.py -q`
Expected: FAIL nos novos testes (404 em `/compose/convert`, falta de abas/campos).

- [ ] **Step 3: Implement rotas em `containers.py` e template `container_compose.html`**

Seguir as regras acima; manter o fluxo de ações de container, logs e compose atual intacto.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest tests/test_routers.py tests/test_docker_router.py -q`
Expected: PASS em todos (incluindo os testes existentes de get/save/deploy em modo avançado).

---

### Task 5: Documentação e regressão final

**Files:**
- Modify: `README.md` (bullets de funcionalidades: mencionar formulário simples + editor YAML para criar e editar stacks)

- [ ] **Step 1: Atualizar `README.md`**

Nos bullets de "Buscar imagens no Docker Hub e criar stacks pelo painel" e "Editar Docker Compose de cada container (estilo Dockge)", mencionar que a criação/edição de stacks tem modo Simples (formulário: imagem, portas, volumes, variáveis de ambiente, restart) e modo Avançado (editor `compose.yaml`), com conversão preservando chaves avançadas.

- [ ] **Step 2: Rodar a suíte completa**

Run: `.venv\Scripts\python.exe -m pytest -q`
Expected: PASS em toda a suíte (sem regressões).

- [ ] **Step 3: Verificar imports e template rendering básico**

Run: `.venv\Scripts\python.exe -c "import app.main; print('ok')"`
Expected: `ok`.
Run: `.venv\Scripts\python.exe -m pytest tests/test_docker_router.py tests/test_routers.py tests/test_compose_form.py -q`
Expected: PASS.

