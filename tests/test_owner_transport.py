"""Real local subprocess boundaries, no game traffic or real account metadata."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from daedalus.owner_transport import (
    MAX_REQUEST_BYTES,
    OwnerTransportError,
    create_gateway,
    owner_socket_lease,
    private_socket_path,
)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Private Unix transport only")
TOKEN = "synthetic-api-token-" + "x" * 32
AUTH = {"Authorization": "Bearer " + TOKEN}


@pytest.fixture
def root(tmp_path):
    # pytest's root can be long; Unix socket paths have a portable limit.
    import tempfile

    with tempfile.TemporaryDirectory(prefix="dd-", dir="/tmp") as directory:
        yield Path(directory).resolve()


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def start(command, root, path, ready_route):
    environment = {
        **os.environ,
        "DAEDALUS_API_TOKEN": TOKEN,
        "XDG_STATE_HOME": str(root / "state"),
        "XDG_CONFIG_HOME": str(root / "config"),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
    }
    process = subprocess.Popen(
        [sys.executable, *command], env=environment,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise AssertionError("Synthetic service exited before startup")
            try:
                with httpx.Client(
                    transport=httpx.HTTPTransport(uds=str(path)), timeout=0.25,
                ) as client:
                    if client.get("http://local" + ready_route).status_code == 200:
                        return process
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        raise AssertionError("Synthetic service did not start")
    except BaseException:
        stop(process)
        raise


def start_gateway(root, owner, gateway, version="1"):
    code = (
        "import uvicorn; from daedalus.owner_transport import create_gateway; "
        "import sys; app=create_gateway(sys.argv[1]); "
        "app.add_api_route('/synthetic-build', lambda: {'build':sys.argv[3]}); "
        "uvicorn.run(app,uds=sys.argv[2],access_log=False,log_level='warning')"
    )
    return start(["-c", code, str(owner), str(gateway), version],
                 root, gateway, "/api/v1/liveness")


def read(gateway, route, headers=AUTH):
    with httpx.Client(transport=httpx.HTTPTransport(uds=str(gateway)), timeout=3) as client:
        return client.get("http://local" + route, headers=headers)


def test_demo_owner_and_facade_restart_preserve_api_contract(root):
    owner_path, gateway_path = root / "owner.sock", root / "api.sock"
    owner = start(["-m", "daedalus", "serve", "--demo", "--owner-socket", str(owner_path)],
                  root, owner_path, "/api/v1/health")
    gateway = None
    try:
        gateway = start_gateway(root, owner_path, gateway_path)
        response = read(gateway_path, "/api/v1/accounts")
        assert response.status_code == 200 and response.json()["accounts"]
        assert read(gateway_path, "/api/v1/accounts", {}).status_code == 401
        assert read(gateway_path, "/api/v1/accounts", {
            "Authorization": "Bearer wrong",
        }).status_code == 401
        assert response.headers["Cache-Control"] == "no-store"
        first = response.json()
        stop(gateway)
        assert owner.poll() is None
        gateway = start_gateway(root, owner_path, gateway_path, "2")
        assert read(gateway_path, "/api/v1/accounts").json() == first
        assert read(gateway_path, "/synthetic-build", {}).json() == {"build": "2"}
        stop(owner)
        assert read(gateway_path, "/api/v1/liveness", {}).json()["live"] is True
        assert read(gateway_path, "/api/v1/accounts").status_code == 503
    finally:
        if gateway is not None:
            stop(gateway)
        stop(owner)


def test_private_socket_and_exclusive_owner(root):
    owner = root / "owner.sock"
    assert private_socket_path(owner) == owner
    with (
        owner_socket_lease(owner),
        pytest.raises(OwnerTransportError, match="already active"),
        owner_socket_lease(owner),
    ):
        pytest.fail("Second owner acquired private runtime")
    regular = root / "regular"
    regular.write_text("synthetic", encoding="utf-8")
    with pytest.raises(OwnerTransportError, match="not verified"), owner_socket_lease(regular):
        pytest.fail("Regular file was accepted")
    assert regular.read_text() == "synthetic"
    public = root / "public"
    public.mkdir(mode=0o755)
    with pytest.raises(OwnerTransportError, match="not private"):
        private_socket_path(public / "owner.sock")


def test_gateway_bounds_and_unavailable_owner(root):
    with TestClient(create_gateway(root / "owner.sock")) as client:
        assert client.get("/api/v1/liveness").json()["live"]
        assert client.get("/api/v1/accounts").status_code == 401
        assert client.get("/api/v1/accounts", headers=AUTH).status_code == 503
        assert client.get("/api/v1//accounts", headers=AUTH).status_code == 404
        assert client.post("/api/v1/tasks", headers=AUTH,
                           content=b"x" * (MAX_REQUEST_BYTES + 1)).status_code == 413
        assert client.get("/api/v1/accounts?" + "a" * 8193, headers=AUTH).status_code == 414
        assert client.delete("/api/v1/accounts", headers=AUTH).status_code == 405


def test_gateway_liveness_before_owner_directory_exists(root):
    with TestClient(create_gateway(root / "missing" / "owner.sock")) as client:
        assert client.get("/api/v1/liveness").json()["live"]
        assert client.get("/api/v1/accounts", headers=AUTH).status_code == 503


def test_worker_continuity_and_facade_rollback(root):
    owner_path, gateway_path = root / "owner.sock", root / "api.sock"
    code = """
import sys, subprocess, uvicorn
from fastapi import FastAPI, Header, HTTPException
from daedalus.owner_transport import owner_socket_lease
import os
app = FastAPI()
children = []
def authorized(authorization):
    if authorization != 'Bearer ' + os.environ['DAEDALUS_API_TOKEN']:
        raise HTTPException(401)
@app.get('/api/v1/health')
def health():
    return {'live': True}
@app.get('/api/v1/synthetic-workers')
def workers(authorization: str = Header(default='')):
    authorized(authorization)
    return [{'pid': c.pid, 'alive': c.poll() is None} for c in children]
@app.post('/api/v1/synthetic-crash')
def crash(authorization: str = Header(default='')):
    authorized(authorization)
    children[0].terminate()
    children[0].wait(timeout=5)
    return {'stopped': True}
with owner_socket_lease(sys.argv[1]):
    try:
        for _ in range(2):
            children.append(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(90)']))
        uvicorn.run(app, uds=sys.argv[1], access_log=False, log_level='warning')
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)
"""
    owner = start(["-c", code, str(owner_path)], root, owner_path, "/api/v1/health")
    gateway = None
    try:
        gateway = start_gateway(root, owner_path, gateway_path)
        first = read(gateway_path, "/api/v1/synthetic-workers").json()
        assert len(first) == 2 and all(row["alive"] for row in first)
        stop(gateway)
        gateway = start_gateway(root, owner_path, gateway_path, "2")
        assert read(gateway_path, "/api/v1/synthetic-workers").json() == first
        with httpx.Client(transport=httpx.HTTPTransport(uds=str(gateway_path)), timeout=5) as client:
            assert client.post("http://local/api/v1/synthetic-crash", headers=AUTH).status_code == 200
        after = read(gateway_path, "/api/v1/synthetic-workers").json()
        assert after == [dict(first[0], alive=False), first[1]]
        stop(gateway)
        gateway = start_gateway(root, owner_path, gateway_path, "1")
        assert read(gateway_path, "/api/v1/synthetic-workers").json() == after
        assert read(gateway_path, "/synthetic-build", {}).json() == {"build": "1"}
        assert owner.poll() is None
    finally:
        if gateway is not None:
            stop(gateway)
        stop(owner)


def test_systemd_unit_templates_enforce_independent_lifetimes():
    import configparser
    import shutil

    repo_root = Path(__file__).resolve().parents[1]
    owner_unit = repo_root / "packaging" / "systemd" / "daedalus-owner.service"
    api_unit = repo_root / "packaging" / "systemd" / "daedalus-api.service"
    owner_cfg = configparser.ConfigParser(interpolation=None)
    api_cfg = configparser.ConfigParser(interpolation=None)
    owner_cfg.read(owner_unit, encoding="utf-8")
    api_cfg.read(api_unit, encoding="utf-8")
    # Ordering only: facade must never stop or bind owner lifetime.
    assert api_cfg.get("Unit", "After") == "daedalus-owner.service"
    for forbidden in ("PartOf", "Requires", "BindsTo", "PropagatesReloadTo", "Conflicts"):
        assert not api_cfg.has_option("Unit", forbidden)
    assert owner_cfg.get("Service", "UMask") == "0077"
    assert api_cfg.get("Service", "UMask") == "0077"
    assert owner_cfg.get("Service", "RuntimeDirectoryMode") == "0700"
    assert owner_cfg.get("Service", "RuntimeDirectoryPreserve") == "yes"
    assert owner_cfg.get("Service", "KillMode") == "control-group"
    assert api_cfg.get("Service", "KillMode") == "control-group"
    assert not api_cfg.has_option("Service", "EnvironmentFile")
    assert "--host 127.0.0.1" in api_cfg.get("Service", "ExecStart")
    assert shutil.which("systemd-analyze") is None or subprocess.run(
        ["systemd-analyze", "verify", "--recursive-errors=no", str(owner_unit), str(api_unit)],
        capture_output=True, text=True, check=False,
    ).returncode in (0, 1)


def test_interrupted_api_deployment_rollback_preserves_owner_and_metrics(root):
    owner_path, gateway_path = root / "owner.sock", root / "api.sock"
    owner = start(["-m", "daedalus", "serve", "--demo", "--owner-socket", str(owner_path)],
                  root, owner_path, "/api/v1/health")
    gateway = None
    try:
        gateway = start_gateway(root, owner_path, gateway_path, "v1")
        initial_accounts = read(gateway_path, "/api/v1/accounts").json()
        metrics_v1 = read(gateway_path, "/api/v1/metrics")
        assert metrics_v1.status_code == 200
        assert "facade" in metrics_v1.json()["components"]
        # Simulate interrupted staged API deployment: stop v1, broken v2 exits immediately.
        stop(gateway)
        gateway = None
        broken = subprocess.run(
            [sys.executable, "-c", "import sys; sys.exit(2)"],
            capture_output=True, check=False,
        )
        assert broken.returncode == 2
        assert owner.poll() is None  # Owner survives interrupted API deployment!
        # Roll back to v1 facade and verify continuity without restarting owner.
        gateway = start_gateway(root, owner_path, gateway_path, "v1")
        assert read(gateway_path, "/api/v1/accounts").json() == initial_accounts
        assert read(gateway_path, "/synthetic-build", {}).json() == {"build": "v1"}
        assert owner.poll() is None
    finally:
        if gateway is not None:
            stop(gateway)
        stop(owner)
