import os
import platform
import shlex
import shutil
import subprocess
import time

import docker
from docker.errors import APIError, DockerException, ImageNotFound, NotFound
from pydantic import BaseModel


class DockerUnavailableError(Exception):
    pass


class ContainerNotFoundError(Exception):
    pass


class ImageNotFoundError(Exception):
    pass


class ImageInUseError(Exception):
    pass


class ImagePullError(Exception):
    pass


class PortMapping(BaseModel):
    host_ip: str = ""
    host_port: str = ""
    container_port: str
    protocol: str = "tcp"
    display: str


class MountInfo(BaseModel):
    type: str = "bind"
    source: str = ""
    destination: str = ""
    mode: str = ""
    rw: bool = True


class NetworkAttachment(BaseModel):
    name: str
    ip_address: str = ""
    gateway: str = ""
    mac_address: str = ""


class EnvVarInfo(BaseModel):
    key: str
    value: str
    sensitive: bool = False


class ContainerInfo(BaseModel):
    id: str
    short_id: str
    name: str
    image: str
    status: str
    stack: str | None = None
    service: str | None = None
    compose_file: str | None = None
    ports: list[str] = []
    ip_address: str = ""
    networks: list[str] = []
    health: str | None = None
    created: str = ""
    mounts_count: int = 0
    restart_policy: str = ""


class ContainerDetails(BaseModel):
    id: str
    short_id: str
    name: str
    image: str
    status: str
    state_running: bool = False
    state_paused: bool = False
    health: str | None = None
    created: str = ""
    started_at: str = ""
    finished_at: str = ""
    restart_count: int = 0
    exit_code: int | None = None
    restart_policy: str = ""
    platform: str = ""
    working_dir: str = ""
    entrypoint: list[str] = []
    cmd: list[str] = []
    stack: str | None = None
    service: str | None = None
    ports: list[PortMapping] = []
    networks: list[NetworkAttachment] = []
    mounts: list[MountInfo] = []
    env: list[EnvVarInfo] = []
    labels: dict[str, str] = {}


class ContainerStats(BaseModel):
    container_id: str
    cpu_percent: float = 0.0
    memory_usage: int = 0
    memory_limit: int = 0
    memory_percent: float = 0.0
    network_rx: int = 0
    network_tx: int = 0
    block_read: int = 0
    block_write: int = 0
    pids: int = 0


class ImageInfo(BaseModel):
    id: str
    short_id: str
    tags: list[str]
    size: int
    created: str


_SENSITIVE_ENV_TOKENS = (
    "PASSWORD",
    "PASSWD",
    "SECRET",
    "TOKEN",
    "API_KEY",
    "PRIVATE_KEY",
    "CREDENTIALS",
    "ACCESS_KEY",
    "DATABASE_URL",
    "AUTH_KEY",
)


def _is_sensitive_env(key: str) -> bool:
    upper = key.upper()
    return any(tok in upper for tok in _SENSITIVE_ENV_TOKENS)


def _as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _as_list(value) -> list:
    return value if isinstance(value, list) else []


def build_port_access_url(port_display: str, request_host: str | None = None) -> str | None:
    """Constrói URL http/https para uma porta TCP publicada no formato '[ip:]host→container/proto'."""
    if not port_display or "→" not in port_display:
        return None
    left, right = port_display.split("→", 1)
    if "/" in right:
        c_port, proto = right.split("/", 1)
    else:
        c_port, proto = right, "tcp"
    if proto.strip().lower() != "tcp":
        return None

    left = left.strip()
    if not left:
        return None
    if ":" in left:
        bind_ip, h_port = left.rsplit(":", 1)
        bind_ip = bind_ip.strip().strip("[]")
    else:
        bind_ip, h_port = "", left

    h_port = h_port.strip()
    if not h_port.isdigit():
        return None

    fallback_host = (request_host or "localhost").strip() or "localhost"
    if not bind_ip or bind_ip in ("0.0.0.0", "::"):
        target_host = fallback_host
    else:
        target_host = bind_ip

    if ":" in target_host and not target_host.startswith("["):
        target_host = f"[{target_host}]"

    scheme = "https" if h_port in ("443", "8443") or c_port.strip() in ("443", "8443") else "http"
    return f"{scheme}://{target_host}:{h_port}"


def _extract_ports(attrs: dict) -> list[PortMapping]:
    network_settings = _as_dict(attrs.get("NetworkSettings"))
    raw_ports = _as_dict(network_settings.get("Ports"))
    if not raw_ports:
        host_config = _as_dict(attrs.get("HostConfig"))
        raw_ports = _as_dict(host_config.get("PortBindings"))

    mappings: list[PortMapping] = []
    seen: set[str] = set()
    for port_proto, bindings in raw_ports.items():
        if not isinstance(port_proto, str):
            continue
        if "/" in port_proto:
            c_port, proto = port_proto.split("/", 1)
        else:
            c_port, proto = port_proto, "tcp"
        if not isinstance(bindings, list) or not bindings:
            continue
        for binding in bindings:
            if not isinstance(binding, dict):
                continue
            h_port = str(binding.get("HostPort") or "").strip()
            h_ip = str(binding.get("HostIp") or "").strip()
            if not h_port:
                continue
            prefix = f"{h_ip}:" if h_ip and h_ip not in ("0.0.0.0", "::") else ""
            display = f"{prefix}{h_port}→{c_port}/{proto}"
            if display in seen:
                continue
            seen.add(display)
            mappings.append(
                PortMapping(
                    host_ip=h_ip,
                    host_port=h_port,
                    container_port=c_port,
                    protocol=proto,
                    display=display,
                )
            )
    mappings.sort(key=lambda p: p.display)
    return mappings


def _extract_networks(attrs: dict) -> list[NetworkAttachment]:
    network_settings = _as_dict(attrs.get("NetworkSettings"))
    raw_nets = _as_dict(network_settings.get("Networks"))
    items: list[NetworkAttachment] = []
    for name, cfg in raw_nets.items():
        cfg_dict = _as_dict(cfg)
        items.append(
            NetworkAttachment(
                name=str(name),
                ip_address=str(cfg_dict.get("IPAddress") or ""),
                gateway=str(cfg_dict.get("Gateway") or ""),
                mac_address=str(cfg_dict.get("MacAddress") or ""),
            )
        )
    items.sort(key=lambda n: n.name)
    return items


def _extract_mounts(attrs: dict) -> list[MountInfo]:
    raw_mounts = _as_list(attrs.get("Mounts"))
    items: list[MountInfo] = []
    for m in raw_mounts:
        if not isinstance(m, dict):
            continue
        items.append(
            MountInfo(
                type=str(m.get("Type") or "bind"),
                source=str(m.get("Source") or m.get("Name") or ""),
                destination=str(m.get("Destination") or ""),
                mode=str(m.get("Mode") or ""),
                rw=bool(m.get("RW", True)),
            )
        )
    items.sort(key=lambda m: m.destination)
    return items


def _extract_health(attrs: dict) -> str | None:
    state = _as_dict(attrs.get("State"))
    health = _as_dict(state.get("Health"))
    status = health.get("Status")
    return str(status) if status else None


def _calculate_cpu_percent(stats: dict) -> float:
    cpu_stats = _as_dict(stats.get("cpu_stats"))
    precpu_stats = _as_dict(stats.get("precpu_stats"))
    cpu_usage = _as_dict(cpu_stats.get("cpu_usage"))
    precpu_usage = _as_dict(precpu_stats.get("cpu_usage"))
    try:
        total = float(cpu_usage.get("total_usage", 0) or 0)
        pretotal = float(precpu_usage.get("total_usage", 0) or 0)
        sys_cpu = float(cpu_stats.get("system_cpu_usage", 0) or 0)
        presys_cpu = float(precpu_stats.get("system_cpu_usage", 0) or 0)
        cpu_delta = total - pretotal
        sys_delta = sys_cpu - presys_cpu
        online_cpus = cpu_stats.get("online_cpus")
        if not online_cpus:
            percpu = _as_list(cpu_usage.get("percpu_usage"))
            online_cpus = len(percpu) if percpu else 1
        if cpu_delta > 0 and sys_delta > 0:
            return round((cpu_delta / sys_delta) * float(online_cpus) * 100.0, 2)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0
    return 0.0


def _extract_memory(stats: dict) -> tuple[int, int, float]:
    mem = _as_dict(stats.get("memory_stats"))
    mem_detail = _as_dict(mem.get("stats"))
    try:
        usage = int(mem.get("usage", 0) or 0)
        cache = int(mem_detail.get("inactive_file", mem_detail.get("cache", 0)) or 0)
        net_usage = max(0, usage - cache) if cache <= usage else usage
        limit = int(mem.get("limit", 0) or 0)
        pct = round((net_usage / limit) * 100.0, 2) if limit > 0 else 0.0
        return net_usage, limit, pct
    except (TypeError, ValueError, ZeroDivisionError):
        return 0, 0, 0.0


def _extract_network_io(stats: dict) -> tuple[int, int]:
    networks = _as_dict(stats.get("networks"))
    rx = 0
    tx = 0
    for net in networks.values():
        nd = _as_dict(net)
        try:
            rx += int(nd.get("rx_bytes", 0) or 0)
            tx += int(nd.get("tx_bytes", 0) or 0)
        except (TypeError, ValueError):
            continue
    return rx, tx


def _extract_block_io(stats: dict) -> tuple[int, int]:
    blkio = _as_dict(stats.get("blkio_stats"))
    entries = _as_list(blkio.get("io_service_bytes_recursive"))
    read_bytes = 0
    write_bytes = 0
    for entry in entries:
        ed = _as_dict(entry)
        op = str(ed.get("op") or "").lower()
        try:
            val = int(ed.get("value", 0) or 0)
        except (TypeError, ValueError):
            continue
        if op == "read":
            read_bytes += val
        elif op == "write":
            write_bytes += val
    return read_bytes, write_bytes


_ALLOWED_START_COMMANDS = {
    ("systemctl", "start", "docker"),
    ("sudo", "-n", "systemctl", "start", "docker"),
    ("sudo", "systemctl", "start", "docker"),
    ("service", "docker", "start"),
    ("sudo", "-n", "service", "docker", "start"),
    ("sudo", "service", "docker", "start"),
    ("net", "start", "docker"),
}


class DockerService:
    def __init__(self, client: docker.DockerClient | None = None):
        self._client = client

    def _get_client(self) -> docker.DockerClient:
        if self._client is not None:
            return self._client
        try:
            from app.config import get_settings
            settings = get_settings()
            if settings.docker_host:
                self._client = docker.DockerClient(base_url=settings.docker_host)
            else:
                self._client = docker.from_env()
            return self._client
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker daemon unavailable: {exc}") from exc

    def list_containers(self) -> list[ContainerInfo]:
        try:
            containers = self._get_client().containers.list(all=True)
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker daemon unavailable: {exc}") from exc

        result = []
        for c in containers:
            image_tag = c.image.tags[0] if c.image.tags else str(c.image.short_id)
            raw_labels = getattr(c, "labels", None)
            labels = raw_labels if isinstance(raw_labels, dict) else {}
            attrs = _as_dict(getattr(c, "attrs", None))
            ports = _extract_ports(attrs)
            networks = _extract_networks(attrs)
            mounts = _extract_mounts(attrs)
            host_config = _as_dict(attrs.get("HostConfig"))
            restart_policy = _as_dict(host_config.get("RestartPolicy")).get("Name") or ""
            ip_address = next((n.ip_address for n in networks if n.ip_address), "")
            result.append(
                ContainerInfo(
                    id=c.id,
                    short_id=c.short_id,
                    name=c.name,
                    image=image_tag,
                    status=c.status,
                    stack=labels.get("com.docker.compose.project"),
                    service=labels.get("com.docker.compose.service"),
                    compose_file=labels.get("com.docker.compose.project.config_files"),
                    ports=[p.display for p in ports],
                    ip_address=ip_address,
                    networks=[n.name for n in networks],
                    health=_extract_health(attrs),
                    created=str(attrs.get("Created") or ""),
                    mounts_count=len(mounts),
                    restart_policy=str(restart_policy),
                )
            )
        return result

    def list_images(self) -> list[ImageInfo]:
        try:
            images = self._get_client().images.list()
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker daemon unavailable: {exc}") from exc

        return [
            ImageInfo(
                id=img.id,
                short_id=img.short_id,
                tags=list(img.tags or []),
                size=int(img.attrs.get("Size", 0)),
                created=img.attrs.get("Created", ""),
            )
            for img in images
        ]

    def remove_image(self, ref: str, force: bool = False) -> None:
        try:
            self._get_client().images.remove(ref, force=force)
        except NotFound as exc:
            raise ImageNotFoundError(f"Imagem '{ref}' não encontrada") from exc
        except ImageNotFound as exc:
            raise ImageNotFoundError(f"Imagem '{ref}' não encontrada") from exc
        except APIError as exc:
            message = str(exc).lower()
            if (
                exc.status_code == 409
                or "in use" in message
                or "being used" in message
                or "is using" in message
                or "unable to remove repository reference" in message
            ):
                raise ImageInUseError(
                    f"Imagem '{ref}' está em uso por um container; pare/remova o container antes."
                ) from exc
            raise DockerUnavailableError(f"Falha ao remover imagem: {exc}") from exc
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker daemon unavailable: {exc}") from exc

    def pull_image(self, ref: str) -> None:
        try:
            self._get_client().images.pull(ref)
        except NotFound as exc:
            raise ImagePullError(f"Imagem '{ref}' não encontrada no registry") from exc
        except ImageNotFound as exc:
            raise ImagePullError(f"Imagem '{ref}' não encontrada no registry") from exc
        except APIError as exc:
            raise ImagePullError(f"Falha ao baixar imagem '{ref}': {exc}") from exc
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker daemon unavailable: {exc}") from exc

    def get_container(self, container_id: str):
        try:
            return self._get_client().containers.get(container_id)
        except NotFound as exc:
            raise ContainerNotFoundError(f"Container {container_id} not found") from exc
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker daemon unavailable: {exc}") from exc

    def get_container_details(self, container_id: str) -> ContainerDetails:
        container = self.get_container(container_id)
        attrs = _as_dict(getattr(container, "attrs", None))
        config = _as_dict(attrs.get("Config"))
        state = _as_dict(attrs.get("State"))
        host_config = _as_dict(attrs.get("HostConfig"))
        raw_labels = config.get("Labels")
        if not isinstance(raw_labels, dict):
            raw_labels = getattr(container, "labels", None)
        labels = {str(k): str(v) for k, v in _as_dict(raw_labels).items()}

        image_tag = ""
        img_obj = getattr(container, "image", None)
        if img_obj is not None and getattr(img_obj, "tags", None):
            image_tag = img_obj.tags[0]
        if not image_tag:
            image_tag = str(config.get("Image") or "")

        env_items: list[EnvVarInfo] = []
        for raw_env in _as_list(config.get("Env")):
            if isinstance(raw_env, str) and "=" in raw_env:
                k, v = raw_env.split("=", 1)
                env_items.append(EnvVarInfo(key=k, value=v, sensitive=_is_sensitive_env(k)))
        env_items.sort(key=lambda e: e.key)

        entrypoint_raw = config.get("Entrypoint")
        entrypoint = (
            [str(x) for x in entrypoint_raw]
            if isinstance(entrypoint_raw, list)
            else ([str(entrypoint_raw)] if isinstance(entrypoint_raw, str) and entrypoint_raw else [])
        )
        cmd_raw = config.get("Cmd")
        cmd = (
            [str(x) for x in cmd_raw]
            if isinstance(cmd_raw, list)
            else ([str(cmd_raw)] if isinstance(cmd_raw, str) and cmd_raw else [])
        )
        exit_code_raw = state.get("ExitCode")
        exit_code = int(exit_code_raw) if isinstance(exit_code_raw, int) else None
        restart_count_raw = attrs.get("RestartCount", 0)
        restart_count = int(restart_count_raw) if isinstance(restart_count_raw, int) else 0

        return ContainerDetails(
            id=container.id,
            short_id=container.short_id,
            name=container.name.lstrip("/"),
            image=image_tag,
            status=container.status,
            state_running=bool(state.get("Running", container.status == "running")),
            state_paused=bool(state.get("Paused", container.status == "paused")),
            health=_extract_health(attrs),
            created=str(attrs.get("Created") or ""),
            started_at=str(state.get("StartedAt") or ""),
            finished_at=str(state.get("FinishedAt") or ""),
            restart_count=restart_count,
            exit_code=exit_code,
            restart_policy=str(_as_dict(host_config.get("RestartPolicy")).get("Name") or ""),
            platform=str(attrs.get("Platform") or ""),
            working_dir=str(config.get("WorkingDir") or ""),
            entrypoint=entrypoint,
            cmd=cmd,
            stack=labels.get("com.docker.compose.project"),
            service=labels.get("com.docker.compose.service"),
            ports=_extract_ports(attrs),
            networks=_extract_networks(attrs),
            mounts=_extract_mounts(attrs),
            env=env_items,
            labels=dict(sorted(labels.items())),
        )

    def get_container_stats(self, container_id: str) -> ContainerStats:
        container = self.get_container(container_id)
        try:
            raw_stats = container.stats(stream=False)
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker daemon unavailable: {exc}") from exc

        stats = _as_dict(raw_stats)
        mem_usage, mem_limit, mem_pct = _extract_memory(stats)
        net_rx, net_tx = _extract_network_io(stats)
        blk_read, blk_write = _extract_block_io(stats)
        pids_stats = _as_dict(stats.get("pids_stats"))
        try:
            pids = int(pids_stats.get("current", 0) or 0)
        except (TypeError, ValueError):
            pids = 0

        return ContainerStats(
            container_id=container.id,
            cpu_percent=_calculate_cpu_percent(stats),
            memory_usage=mem_usage,
            memory_limit=mem_limit,
            memory_percent=mem_pct,
            network_rx=net_rx,
            network_tx=net_tx,
            block_read=blk_read,
            block_write=blk_write,
            pids=pids,
        )

    def container_action(self, container_id: str, action: str) -> None:
        container = self.get_container(container_id)

        if action == "start":
            container.start()
        elif action == "stop":
            container.stop()
        elif action == "restart":
            container.restart()
        elif action == "pause":
            container.pause()
        elif action == "unpause":
            container.unpause()
        elif action == "remove":
            container.remove(force=True)
        else:
            raise ValueError(f"Unsupported action: {action}")

    def get_logs(self, container_id: str, tail: int = 100, timestamps: bool = False) -> str:
        container = self.get_container(container_id)
        try:
            if timestamps:
                raw = container.logs(tail=tail, timestamps=True)
            else:
                raw = container.logs(tail=tail)
            return raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
        except DockerException as exc:
            raise DockerUnavailableError(f"Docker daemon unavailable: {exc}") from exc

    def is_available(self) -> bool:
        """Verifica se o daemon Docker está acessível e respondendo ao ping."""
        try:
            client = self._get_client()
            return bool(client.ping())
        except Exception:
            self._client = None
            return False

    def start_daemon(
        self,
        custom_cmd: str | None = None,
        allow_arbitrary_cmd: bool = False,
    ) -> tuple[bool, str]:
        """
        Tenta iniciar o serviço do daemon Docker no host.
        Retorna (sucesso: bool, mensagem: str).
        """
        if self.is_available():
            return True, "O serviço Docker já está em execução."

        commands_to_try: list[list[str]] = []
        errors: list[str] = []
        launched = False

        if custom_cmd and custom_cmd.strip():
            parsed_cmd = shlex.split(custom_cmd.strip())
            if allow_arbitrary_cmd or tuple(parsed_cmd) in _ALLOWED_START_COMMANDS:
                commands_to_try.append(parsed_cmd)
            else:
                errors.append("DOCKER_START_COMMAND rejeitado pela política de segurança (não está na allowlist)")

        system = platform.system().lower()
        if "linux" in system:
            if shutil.which("systemctl"):
                commands_to_try.append(["systemctl", "start", "docker"])
                commands_to_try.append(["sudo", "-n", "systemctl", "start", "docker"])
            if shutil.which("service"):
                commands_to_try.append(["service", "docker", "start"])
                commands_to_try.append(["sudo", "-n", "service", "docker", "start"])
        elif "windows" in system:
            docker_desktop = r"C:\Program Files\Docker\Docker\Docker Desktop.exe"
            if os.path.exists(docker_desktop):
                try:
                    creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
                    )
                    subprocess.Popen(
                        [docker_desktop],
                        creationflags=creationflags,
                        close_fds=True,
                    )
                    launched = True
                except Exception as exc:
                    errors.append(f"{docker_desktop}: {exc}")
            commands_to_try.append(["powershell", "-NoProfile", "-Command", "Start-Service docker -ErrorAction SilentlyContinue"])
            commands_to_try.append(["net", "start", "docker"])
        elif "darwin" in system:
            commands_to_try.append(["open", "-a", "Docker"])

        for cmd in commands_to_try:
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if proc.returncode == 0:
                    launched = True
                    break
                stderr = (proc.stderr or proc.stdout or "").strip()
                errors.append(f"{' '.join(cmd)}: {stderr or f'código {proc.returncode}'}")
            except Exception as exc:
                errors.append(f"{' '.join(cmd)}: {exc}")

        self._client = None
        for _ in range(40):
            time.sleep(0.5)
            if self.is_available():
                return True, "Daemon do Docker iniciado com sucesso!"

        if launched:
            return True, "Comando de inicialização disparado. O Docker pode levar alguns segundos para ficar pronto."

        detail = " | ".join(errors) if errors else "Nenhum comando de inicialização suportado foi encontrado no host."
        return False, (
            f"Não foi possível iniciar o Docker automaticamente ({detail}). "
            "No Linux/WSL, execute 'sudo systemctl start docker' no host ou configure permissão sudo sem senha para o usuário."
        )
