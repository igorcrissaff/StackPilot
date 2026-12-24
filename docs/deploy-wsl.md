# Deploy nativo em WSL2

Roda o Peer como processo Python nativo numa distro WSL2, com acesso direto ao Docker Engine da mesma distro. Instalação limpa: stacks antigas não são migradas.

## Pré-requisitos
- Windows 11 + WSL2.
- Uma distro **Ubuntu ou Debian** (não use a distro `docker-desktop`, que não tem shell completo).
- Acesso `sudo` na distro e o repositório clonado (ex.: `/opt/stackpilot`).

## 0. Garantir uma distro Ubuntu/Debian
Se `wsl -l -v` mostrar apenas `docker-desktop`, instale uma distro:
```
wsl --install -d Ubuntu
```
Depois abra a distro e clone o projeto:
```bash
sudo mkdir -p /opt/stackpilot
sudo chown "$USER:$USER" /opt/stackpilot
git clone <repo-url> /opt/stackpilot
cd /opt/stackpilot
```

## 1. Provisionar o host
```bash
sudo ./deploy/provision-wsl.sh
```
Na primeira execução o script habilita `systemd` em `/etc/wsl.conf` e para. No Windows:
```
wsl --shutdown
```
Reabra a distro e rode o script de novo. Ele instala `docker-ce` + plugin `docker compose`, adiciona seu usuário ao grupo `docker`, instala `uv` + Python 3.14 (fallback 3.13 com `PY_VERSION=3.13`), cria os diretórios de dados e a rede `stackpilot_net`.

> Saia e entre na distro após o script para o grupo `docker` valer.

## 2. Instalar o Peer
```bash
./deploy/install-stackpilot.sh
```
Cria `.venv` com Python 3.14, instala as dependências, gera `.env` a partir de `.env.wsl.example` e registra e ativa o serviço `systemd`. Para usar o fallback de Python: `PY_VERSION=3.13 ./deploy/install-stackpilot.sh`.

## 3. Acessar
- App: `http://localhost:8000` (login de `.env`). No primeiro start, `STACKPILOT_USER`/`STACKPILOT_PASSWORD` criam o admin inicial; depois, gerencie usuários em `/users`.

> Antes de expor na LAN, edite `.env` (defina `STACKPILOT_PASSWORD` e um `SECRET_KEY` forte) e rode `systemctl restart stackpilot`. O instalador avisa se os padrões continuarem.

## 4. Rede para a LAN
Por padrão o WSL2 fica atrás de NAT. Em Windows 11, crie `%USERPROFILE%\.wslconfig`:
```ini
[wsl2]
networkingMode=mirrored
```
Rode `wsl --shutdown` e reabra. Alternativa sem mirrored networking: `netsh interface portproxy` para 8000.

## 5. Iniciar no boot/login do Windows
Crie uma Tarefa Agendada no logon executando:
```
wsl.exe -d <distro> -u root -e systemctl start stackpilot.service
```

## 6. Operação
```bash
systemctl status stackpilot
journalctl -u stackpilot -f
```

## Manter o deploy em Docker
O caminho antigo continua válido em outra máquina/daemon, mas não na mesma distro provisionada: os dois caminhos disputam a porta 8000 e a rede `stackpilot_net` — são mutuamente exclusivos no mesmo host.

```bash
cp .env.example .env
docker compose up -d
```
