# Peer — Planos Futuros (Roadmap Candidato)

> **Status:** Candidato / não comprometido. Itens sujeitos a priorização e feedback da comunidade.

---

## Curto prazo (próximas iterações)

### 1. Listagem de stacks Compose
- Página dedicada listando todas as stacks em `STACKS_DIR` (`/opt/stacks`), com status (running/stopped), containers associados e ações rápidas (up/down/restart).
- Hoje o painel foca em containers individuais e edição de compose por container; uma visão agregada de stacks melhoraria a experiência Dockge-like.

### 2. Modo escuro (dark mode) no painel
- Toggle claro/escuro persistido em cookie/localStorage, alinhado ao padrão visual do painel.
- Tailwind já suporta `dark:` variants; falta o toggle e a persistência.

### 3. Alertas de métricas
- Limiares configuráveis (CPU > X%, RAM > Y%, disco > Z%) com notificação via toast ou log.
- Reaproveita o `TaskService` e o sistema de toasts já existentes.

### 4. Backup / restauração de arquivos Compose
- Exportar/importar `compose.yaml` + `.env` de cada stack (download/upload).
- Útil para migração entre hosts e versionamento manual.

---

## Médio prazo

### 5. API REST documentada
- Expor endpoints REST (OpenAPI/Swagger já disponível via FastAPI) para automação e integração com ferramentas externas (Ansible, scripts, CI).
- Adicionar exemplos de uso e autenticação por token (além do cookie de sessão).

### 6. Reintegração opcional do Traefik
- Reintroduzir suporte a rotas Traefik como feature opcional (não padrão), para usuários que já rodam Traefik no homelab.
- Spec original: `docs/superpowers/specs/2026-11-14-manual-traefik-subdomain-routes-design.md` (histórico).

### 7. Notificações push (web push / ntfy / webhook)
- Enviar notificações de conclusão/falha de tarefas para serviços externos (ntfy.sh, webhooks, e-mail).
- Reduz dependência de polling para feedback crítico.

---

## Longo prazo / exploratório

### 8. Gestão multi-servidor (SSH/agentes)
- Suporte a hosts Docker remotos via SSH ou agente leve.
- **Trade-off:** Quebra o anti-goal atual de "single-node"; requer repensar auth, cache e métricas.

### 9. Evolução de RBAC e multi-usuário
- Já entregue: usuários em SQLite, perfis `admin`/`operator`/`viewer`, gerenciamento de usuários (admin), hash PBKDF2 e log de auditoria.
- Pendente: permissões granulares por rota/UI para `operator` e `viewer` (ex.: viewer somente leitura, operator sem acesso a configurações/segurança), troca de senha pelo próprio usuário e retenção/exportação do log de auditoria.
- **Trade-off:** Aumenta complexidade; só faz sentido se o projeto for adotado por times.

### 10. Empacotamento e distribuição
- Pacotes oficiais (Docker Hub image, binário PyInstaller, `.deb`/`.rpm`) para instalação simplificada.
- Documentação de upgrade/migração entre versões.

---

### English summary (candidate roadmap)

**Short term:** Compose stack listing page; dark mode toggle; metrics threshold alerts; Compose file backup/restore.
**Mid term:** Documented REST API with token auth; optional Traefik reintegration; external push notifications (ntfy/webhook/email).
**Long term / exploratory:** Multi-server management (SSH/agent); granular RBAC & self-service password (multi-user + audit already delivered); official packaging & distribution.

> All items are **candidates** and subject to prioritization and community feedback.