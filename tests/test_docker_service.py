from unittest.mock import MagicMock
import pytest
from docker.errors import APIError, DockerException, ImageNotFound, NotFound

from app.services.docker_service import (
    ContainerNotFoundError,
    DockerService,
    DockerUnavailableError,
    ImageInfo,
    ImageInUseError,
    ImageNotFoundError,
    ImagePullError,
)


def _make_mock_container(cid="abc123def456", name="nginx", image="nginx:latest", status="running"):
    c = MagicMock()
    c.short_id = cid[:12]
    c.id = cid
    c.name = name
    c.image.tags = [image]
    c.status = status
    c.logs.return_value = b"log line 1\nlog line 2\n"
    return c


def test_list_containers():
    client = MagicMock()
    client.containers.list.return_value = [_make_mock_container()]
    svc = DockerService(client=client)

    containers = svc.list_containers()
    assert len(containers) == 1
    assert containers[0].id == "abc123def456"
    assert containers[0].name == "nginx"
    assert containers[0].image == "nginx:latest"
    assert containers[0].status == "running"


def test_list_containers_docker_unavailable():
    client = MagicMock()
    client.containers.list.side_effect = DockerException("socket missing")
    svc = DockerService(client=client)

    with pytest.raises(DockerUnavailableError):
        svc.list_containers()


def test_container_action_start_stop_restart_remove():
    client = MagicMock()
    container = _make_mock_container()
    client.containers.get.return_value = container
    svc = DockerService(client=client)

    svc.container_action("abc123def456", "start")
    container.start.assert_called_once()

    svc.container_action("abc123def456", "stop")
    container.stop.assert_called_once()

    svc.container_action("abc123def456", "restart")
    container.restart.assert_called_once()

    svc.container_action("abc123def456", "remove")
    container.remove.assert_called_once_with(force=True)


def test_container_action_not_found():
    client = MagicMock()
    client.containers.get.side_effect = NotFound("no such container")
    svc = DockerService(client=client)

    with pytest.raises(ContainerNotFoundError):
        svc.container_action("missing", "start")


def test_get_logs():
    client = MagicMock()
    container = _make_mock_container()
    client.containers.get.return_value = container
    svc = DockerService(client=client)

    logs = svc.get_logs("abc123def456", tail=50)
    assert "log line 1" in logs
    container.logs.assert_called_once_with(tail=50)


def test_list_images():
    client = MagicMock()
    tagged = MagicMock()
    tagged.id = 'sha256:abc'
    tagged.short_id = 'abc'
    tagged.tags = ['nginx:alpine']
    tagged.attrs = {'Size': 123, 'Created': '2026-01-01T00:00:00Z'}
    dangling = MagicMock()
    dangling.id = 'sha256:def'
    dangling.short_id = 'def'
    dangling.tags = []
    dangling.attrs = {'Size': 50, 'Created': '2026-01-02T00:00:00Z'}
    client.images.list.return_value = [tagged, dangling]

    images = DockerService(client=client).list_images()
    assert images[0].tags == ['nginx:alpine']
    assert images[0].size == 123
    assert images[1].tags == []


def test_list_images_unavailable():
    client = MagicMock()
    client.images.list.side_effect = DockerException('socket missing')
    with pytest.raises(DockerUnavailableError):
        DockerService(client=client).list_images()


def test_remove_image_calls_docker():
    client = MagicMock()
    DockerService(client=client).remove_image("nginx:alpine", force=True)
    client.images.remove.assert_called_once_with("nginx:alpine", force=True)


def test_remove_image_not_found():
    client = MagicMock()
    client.images.remove.side_effect = ImageNotFound("missing")
    with pytest.raises(ImageNotFoundError):
        DockerService(client=client).remove_image("missing:tag")


def test_remove_image_in_use():
    client = MagicMock()
    client.images.remove.side_effect = APIError(
        "conflict: unable to remove repository reference (must force) - container is using its referenced image"
    )
    with pytest.raises(ImageInUseError):
        DockerService(client=client).remove_image("nginx:alpine")


def test_pull_image_calls_docker():
    client = MagicMock()
    DockerService(client=client).pull_image("nginx:alpine")
    client.images.pull.assert_called_once_with("nginx:alpine")


def test_pull_image_failure():
    client = MagicMock()
    client.images.pull.side_effect = APIError("pull access denied")
    with pytest.raises(ImagePullError):
        DockerService(client=client).pull_image("private/img:latest")

def test_get_client_uses_from_env_when_host_empty(monkeypatch):
    from types import SimpleNamespace
    import app.services.docker_service as mod

    sentinel = MagicMock()
    monkeypatch.setattr(mod.docker, "from_env", lambda: sentinel)
    monkeypatch.setattr(
        "app.config.get_settings", lambda: SimpleNamespace(docker_host="")
    )
    svc = DockerService()
    assert svc._get_client() is sentinel


def test_get_client_uses_base_url_when_host_set(monkeypatch):
    from types import SimpleNamespace
    import app.services.docker_service as mod

    sentinel = MagicMock()
    captured = {}

    def fake_client(base_url):
        captured["base_url"] = base_url
        return sentinel

    monkeypatch.setattr(mod.docker, "DockerClient", fake_client)
    monkeypatch.setattr(
        "app.config.get_settings",
        lambda: SimpleNamespace(docker_host="unix:///var/run/docker.sock"),
    )
    svc = DockerService()
    assert svc._get_client() is sentinel
    assert captured["base_url"] == "unix:///var/run/docker.sock"


def test_is_available_false_on_error():
    client = MagicMock()
    client.ping.side_effect = DockerException("down")
    assert DockerService(client=client).is_available() is False

def test_start_daemon_already_running():
    client = MagicMock()
    client.ping.return_value = True
    ok, msg = DockerService(client=client).start_daemon()
    assert ok is True
    assert "já está em execução" in msg


def test_start_daemon_reports_starting_when_launched_but_not_ready(monkeypatch):
    from types import SimpleNamespace
    import app.services.docker_service as mod

    client = MagicMock()
    client.ping.side_effect = DockerException("not ready")
    svc = DockerService(client=client)
    monkeypatch.setattr(svc, "is_available", lambda: False)

    def fake_run(cmd, capture_output=True, text=True, timeout=15):
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    monkeypatch.setattr(mod.time, "sleep", lambda *_: None)

    ok, msg = svc.start_daemon()
    assert ok is True
    assert "inici" in msg.lower() or "disparado" in msg.lower()

def test_start_daemon_launches_windows_desktop_detached(monkeypatch):
    from types import SimpleNamespace
    import app.services.docker_service as mod

    client = MagicMock()
    client.ping.side_effect = DockerException("not ready")
    svc = DockerService(client=client)
    monkeypatch.setattr(svc, "is_available", lambda: False)
    monkeypatch.setattr(mod.platform, "system", lambda: "Windows")
    monkeypatch.setattr(mod.os.path, "exists", lambda p: True)

    popen_calls = []

    def fake_popen(cmd, **kwargs):
        popen_calls.append((cmd, kwargs))
        return MagicMock()

    monkeypatch.setattr(mod.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        mod.subprocess,
        "run",
        lambda cmd, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="n/a"),
    )
    monkeypatch.setattr(mod.time, "sleep", lambda *_: None)

    ok, msg = svc.start_daemon()
    assert ok is True
    assert any("Docker Desktop.exe" in str(cmd) for cmd, _ in popen_calls)
    assert any(kwargs.get("creationflags") for _, kwargs in popen_calls)
