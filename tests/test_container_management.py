import json
import re
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.dependencies import get_docker_service, get_task_service
from app.main import app
from app.services.docker_service import (
    ContainerDetails,
    ContainerInfo,
    ContainerNotFoundError,
    ContainerStats,
    DockerService,
    EnvVarInfo,
    MountInfo,
    NetworkAttachment,
    PortMapping,
)
from app.services.task_service import TaskRecord


def _extract_csrf(html: str) -> str:
    m = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert m
    return m.group(1)


def _authed_client():
    client = TestClient(app)
    login_token = _extract_csrf(client.get("/login").text)
    client.post(
        "/login",
        data={"username": "admin", "password": "admin", "csrf_token": login_token},
    )
    settings_resp = client.get("/settings")
    client.headers["X-CSRF-Token"] = _extract_csrf(settings_resp.text)
    return client


class _StubTaskService:
    def __init__(self):
        self.calls = []
        self.fns = []

    def enqueue(self, title, fn):
        self.calls.append(title)
        self.fns.append(fn)
        return TaskRecord(
            id="t-bulk",
            title=title,
            status="running",
            created_at="2026-12-24T12:00:00+00:00",
        )


def _rich_mock_container():
    c = MagicMock()
    c.id = "abc123def4567890"
    c.short_id = "abc123def456"
    c.name = "webapp"
    c.status = "running"
    c.image.tags = ["nginx:1.27-alpine"]
    c.labels = {
        "com.docker.compose.project": "site",
        "com.docker.compose.service": "web",
    }
    c.attrs = {
        "Created": "2026-12-20T10:00:00Z",
        "RestartCount": 2,
        "Platform": "linux",
        "State": {
            "Running": True,
            "Paused": False,
            "ExitCode": 0,
            "StartedAt": "2026-12-20T10:00:05Z",
            "FinishedAt": "",
            "Health": {"Status": "healthy"},
        },
        "Config": {
            "Image": "nginx:1.27-alpine",
            "WorkingDir": "/app",
            "Entrypoint": ["/docker-entrypoint.sh"],
            "Cmd": ["nginx", "-g", "daemon off;"],
            "Env": [
                "APP_ENV=production",
                "DB_PASSWORD=super-secret",
                "API_TOKEN=tok-123",
            ],
            "Labels": {
                "com.docker.compose.project": "site",
                "com.docker.compose.service": "web",
            },
        },
        "HostConfig": {
            "RestartPolicy": {"Name": "unless-stopped"},
        },
        "NetworkSettings": {
            "Ports": {
                "80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8080"}],
                "443/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8443"}],
            },
            "Networks": {
                "site_default": {
                    "IPAddress": "172.18.0.5",
                    "Gateway": "172.18.0.1",
                    "MacAddress": "02:42:ac:12:00:05",
                }
            },
        },
        "Mounts": [
            {
                "Type": "bind",
                "Source": "/srv/www",
                "Destination": "/usr/share/nginx/html",
                "Mode": "ro",
                "RW": False,
            }
        ],
    }
    c.stats.return_value = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 200_000_000, "percpu_usage": [1, 1]},
            "system_cpu_usage": 2_000_000_000,
            "online_cpus": 2,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100_000_000},
            "system_cpu_usage": 1_000_000_000,
        },
        "memory_stats": {
            "usage": 128 * 1024 * 1024,
            "limit": 512 * 1024 * 1024,
            "stats": {"inactive_file": 28 * 1024 * 1024},
        },
        "networks": {
            "eth0": {"rx_bytes": 4096, "tx_bytes": 2048},
        },
        "blkio_stats": {
            "io_service_bytes_recursive": [
                {"op": "Read", "value": 1024},
                {"op": "Write", "value": 2048},
            ]
        },
        "pids_stats": {"current": 14},
    }
    c.logs.return_value = b"2026-12-24T12:00:00Z started\n"
    return c


def test_list_containers_extracts_rich_metadata():
    client = MagicMock()
    client.containers.list.return_value = [_rich_mock_container()]
    svc = DockerService(client=client)

    items = svc.list_containers()
    assert len(items) == 1
    info = items[0]
    assert "8080→80/tcp" in info.ports
    assert "127.0.0.1:8443→443/tcp" in info.ports
    assert info.ip_address == "172.18.0.5"
    assert info.networks == ["site_default"]
    assert info.health == "healthy"
    assert info.mounts_count == 1
    assert info.restart_policy == "unless-stopped"


def test_container_action_pause_and_unpause():
    client = MagicMock()
    container = _rich_mock_container()
    client.containers.get.return_value = container
    svc = DockerService(client=client)

    svc.container_action(container.id, "pause")
    container.pause.assert_called_once()

    svc.container_action(container.id, "unpause")
    container.unpause.assert_called_once()


def test_get_container_details_marks_sensitive_env():
    client = MagicMock()
    container = _rich_mock_container()
    client.containers.get.return_value = container
    svc = DockerService(client=client)

    details = svc.get_container_details(container.id)
    assert details.name == "webapp"
    assert details.health == "healthy"
    assert details.restart_count == 2
    assert details.stack == "site"
    assert len(details.ports) == 2
    assert len(details.networks) == 1
    assert len(details.mounts) == 1
    assert details.mounts[0].rw is False
    env_map = {e.key: e for e in details.env}
    assert env_map["APP_ENV"].sensitive is False
    assert env_map["DB_PASSWORD"].sensitive is True
    assert env_map["API_TOKEN"].sensitive is True


def test_get_container_stats_calculates_usage():
    client = MagicMock()
    container = _rich_mock_container()
    client.containers.get.return_value = container
    svc = DockerService(client=client)

    stats = svc.get_container_stats(container.id)
    assert stats.cpu_percent == 20.0
    assert stats.memory_usage == 100 * 1024 * 1024
    assert stats.memory_limit == 512 * 1024 * 1024
    assert stats.memory_percent > 19.0
    assert stats.network_rx == 4096
    assert stats.network_tx == 2048
    assert stats.block_read == 1024
    assert stats.block_write == 2048
    assert stats.pids == 14


def test_get_logs_with_timestamps():
    client = MagicMock()
    container = _rich_mock_container()
    client.containers.get.return_value = container
    svc = DockerService(client=client)

    out = svc.get_logs(container.id, tail=250, timestamps=True)
    assert "started" in out
    container.logs.assert_called_once_with(tail=250, timestamps=True)


def test_inspect_endpoint_renders_details():
    mock_docker = MagicMock()
    mock_docker.get_container_details.return_value = ContainerDetails(
        id="abc123def456",
        short_id="abc123def456",
        name="webapp",
        image="nginx:1.27",
        status="running",
        health="healthy",
        stack="site",
        service="web",
        ports=[PortMapping(host_port="8080", container_port="80", protocol="tcp", display="8080→80/tcp")],
        networks=[NetworkAttachment(name="site_default", ip_address="172.18.0.5")],
        mounts=[MountInfo(type="bind", source="/srv", destination="/app", rw=False)],
        env=[EnvVarInfo(key="SECRET_KEY", value="topsecret", sensitive=True)],
        labels={"env": "prod"},
    )
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers/abc123def456/inspect")
        assert resp.status_code == 200
        assert "Inspeção · webapp" in resp.text
        assert "8080→80/tcp" in resp.text
        assert "172.18.0.5" in resp.text
        assert "SECRET_KEY" in resp.text
        assert "RO" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_inspect_endpoint_handles_not_found():
    mock_docker = MagicMock()
    mock_docker.get_container_details.side_effect = ContainerNotFoundError("não encontrado")
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers/missing/inspect")
        assert resp.status_code == 200
        assert "não encontrado" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_stats_endpoint_renders_metrics():
    mock_docker = MagicMock()
    mock_docker.get_container_stats.return_value = ContainerStats(
        container_id="abc123def456",
        cpu_percent=12.5,
        memory_usage=64 * 1024 * 1024,
        memory_limit=256 * 1024 * 1024,
        memory_percent=25.0,
        network_rx=2048,
        network_tx=4096,
        block_read=1024,
        block_write=512,
        pids=9,
    )
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers/abc123def456/stats")
        assert resp.status_code == 200
        assert "12.50%" in resp.text
        assert "64.0 MiB" in resp.text
        assert "256.0 MiB" in resp.text
        assert "2.0 KiB" in resp.text
        assert "4.0 KiB" in resp.text
        assert ">9<" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_logs_endpoint_passes_tail_and_timestamps():
    mock_docker = MagicMock()
    mock_docker.get_logs.return_value = "line 1\nline 2"
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers/abc123/logs?tail=500&timestamps=true")
        assert resp.status_code == 200
        mock_docker.get_logs.assert_called_once_with("abc123", tail=500, timestamps=True)
        assert "2 linha(s)" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_bulk_action_enqueues_task():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = [
        ContainerInfo(id="c1", short_id="c1", name="one", image="nginx", status="running"),
    ]
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post(
            "/containers/bulk",
            data={"action": "restart", "container_ids": ["c1", "c2"]},
        )
        assert resp.status_code == 200
        assert stub.calls == ["Reiniciar 2 container(s)"]
        payload = json.loads(resp.headers["HX-Trigger"])
        assert payload["task-started"]["id"] == "t-bulk"
        stub.fns[0]()
        assert mock_docker.container_action.call_count == 2
    finally:
        app.dependency_overrides.clear()


def test_bulk_action_empty_selection_returns_error():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        resp = _authed_client().post("/containers/bulk", data={"action": "stop"})
        assert resp.status_code == 200
        assert "Selecione ao menos um container" in resp.text
        assert stub.calls == []
    finally:
        app.dependency_overrides.clear()


def test_pause_and_unpause_routes_enqueue_tasks():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = []
    stub = _StubTaskService()
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    app.dependency_overrides[get_task_service] = lambda: stub
    try:
        client = _authed_client()
        r1 = client.post("/containers/abc123/pause")
        r2 = client.post("/containers/abc123/unpause")
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert stub.calls == ["Pausar container abc123", "Retomar container abc123"]
    finally:
        app.dependency_overrides.clear()


def test_build_port_access_url_cases():
    from app.services.docker_service import build_port_access_url

    assert build_port_access_url("8080→80/tcp", "painel.local") == "http://painel.local:8080"
    assert build_port_access_url("127.0.0.1:8443→443/tcp", "painel.local") == "https://127.0.0.1:8443"
    assert build_port_access_url("192.168.1.10:3000→3000/tcp", "painel.local") == "http://192.168.1.10:3000"
    assert build_port_access_url("53→53/udp", "painel.local") is None
    assert build_port_access_url("invalid", "painel.local") is None


def test_containers_list_renders_active_port_links_only_when_running():
    mock_docker = MagicMock()
    mock_docker.list_containers.return_value = [
        ContainerInfo(
            id="c-run",
            short_id="c-run",
            name="web-run",
            image="nginx",
            status="running",
            ports=["8080→80/tcp"],
        ),
        ContainerInfo(
            id="c-stop",
            short_id="c-stop",
            name="web-stop",
            image="nginx",
            status="exited",
            ports=["9090→80/tcp"],
        ),
    ]
    app.dependency_overrides[get_docker_service] = lambda: mock_docker
    try:
        resp = _authed_client().get("/containers/list")
        assert resp.status_code == 200
        assert 'href="http://testserver:8080"' in resp.text
        assert 'href="http://testserver:9090"' not in resp.text
    finally:
        app.dependency_overrides.clear()
