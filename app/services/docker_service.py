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


class ContainerInfo(BaseModel):
    id: str
    short_id: str
    name: str
    image: str
    status: str
    stack: str | None = None
    service: str | None = None
    compose_file: str | None = None


class ImageInfo(BaseModel):
    id: str
    short_id: str
    tags: list[str]
    size: int
    created: str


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

    def container_action(self, container_id: str, action: str) -> None:
        container = self.get_container(container_id)

        if action == "start":
            container.start()
        elif action == "stop":
            container.stop()
        elif action == "restart":
            container.restart()
        elif action == "remove":
            container.remove(force=True)
        else:
            raise ValueError(f"Unsupported action: {action}")

    def get_logs(self, container_id: str, tail: int = 100) -> str:
        container = self.get_container(container_id)
        try:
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

    def start_daemon(self, custom_cmd: str | None = None) -> tuple[bool, str]:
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
            commands_to_try.append(shlex.split(custom_cmd.strip()))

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
