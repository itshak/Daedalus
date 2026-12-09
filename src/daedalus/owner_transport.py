"""Private owner transport and independently restartable HTTP facade.

The owner retains the existing authenticated API implementation, leases and
receipt authority. The facade never authenticates to the game, owns workers,
or interprets task requests. It forwards one bounded request, without retries,
to the owner's fixed OS-protected Unix socket. Windows remains on monolithic
mode until an equivalent protected transport is implemented.
"""

from __future__ import annotations

import json
import os
import socket
import stat
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from filelock import FileLock, Timeout

MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_RESPONSE_BYTES = 32 * 1024 * 1024
MAX_TARGET_BYTES = 8192
OWNER_TIMEOUT_SECONDS = 120


class OwnerTransportError(RuntimeError):
    """Safe diagnostic about the local transport, not a private path or secret."""


def _socket_path(value: str | Path) -> Path:
    if os.name != "posix" or not hasattr(socket, "AF_UNIX"):
        raise OwnerTransportError("Independent owner transport unsupported on this platform")
    path = Path(value)
    if (not path.is_absolute() or path.name in ("", ".", "..")
            or len(os.fsencode(path)) > 100):
        raise OwnerTransportError("Invalid owner socket path")
    return path


def private_socket_path(value: str | Path) -> Path:
    """Only a direct child of an existing owner-only directory is accepted."""
    path = _socket_path(value)
    try:
        parent = path.parent
        info = parent.stat(follow_symlinks=False)
        if (parent.resolve() != parent or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise OwnerTransportError("Owner socket directory is not private")
    except OSError as exc:
        raise OwnerTransportError("Owner socket directory unavailable") from exc
    return path


def verify_socket(path: Path) -> None:
    try:
        info = path.stat(follow_symlinks=False)
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
            raise OwnerTransportError("Owner socket not verified")
    except OSError as exc:
        raise OwnerTransportError("Owner socket unavailable") from exc


@contextmanager
def owner_socket_lease(value: str | Path):
    """Keep duplicate owner startup out before any account recovery runs."""
    path = private_socket_path(value)
    lock_path = path.parent / ".owner-runtime.lock"
    if lock_path.is_symlink():
        raise OwnerTransportError("Owner lock not verified")
    lease = FileLock(str(lock_path), mode=0o600)
    try:
        lease.acquire(timeout=0)
    except Timeout as exc:
        raise OwnerTransportError("Owner runtime already active") from exc
    try:
        if path.exists() or path.is_symlink():
            verify_socket(path)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                probe.settimeout(0.5)
                try:
                    probe.connect(str(path))
                except ConnectionRefusedError:
                    # Exclusive private directory and writer lease held.
                    path.unlink()
                except OSError as exc:
                    raise OwnerTransportError("Existing owner socket inconclusive") from exc
                else:
                    raise OwnerTransportError("Owner runtime already listening")
        yield path
    finally:
        lease.release()


def _safe_headers(response: httpx.Response) -> dict[str, str]:
    result = {"cache-control": "no-store", "pragma": "no-cache",
              "x-content-type-options": "nosniff", "referrer-policy": "no-referrer"}
    for name in ("content-type", "www-authenticate", "retry-after"):
        if name in response.headers:
            result[name] = response.headers[name]
    return result


def _error(code: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=code,
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def create_gateway(socket_path: str | Path) -> FastAPI:
    """Forward the existing API contract, never an arbitrary destination."""
    path = _socket_path(socket_path)
    if path.parent.exists() or path.parent.is_symlink():
        private_socket_path(path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        transport = httpx.AsyncHTTPTransport(uds=str(path), retries=0)
        async with httpx.AsyncClient(
            transport=transport, timeout=httpx.Timeout(OWNER_TIMEOUT_SECONDS, connect=2.0),
            follow_redirects=False, trust_env=False,
        ) as client:
            app.state.owner_client = client
            yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.metrics = {
        "forwarded": 0, "owner_unavailable": 0, "unauthorized": 0, "rejected": 0,
    }

    @app.get("/api/v1/liveness")
    def liveness():
        return {"service": "daedalus-api", "live": True}

    @app.api_route("/api/v1/{route:path}", methods=["GET", "POST", "PUT"])
    async def forward(route: str, request: Request):
        metrics = request.app.state.metrics
        if (not route or any(part in ("", ".", "..") for part in route.split("/"))
                or "\\" in route or any(ord(char) < 32 or ord(char) == 127 for char in route)):
            metrics["rejected"] += 1
            return _error(404, "Unknown API route")
        query = request.scope.get("query_string", b"")
        if len(route.encode("utf-8")) + len(query) > MAX_TARGET_BYTES:
            metrics["rejected"] += 1
            return _error(414, "API request target too large")
        # The owner's existing API authorizes every non-public route. Do not
        # parse bearer contents, cookies, or operation bodies in the facade.
        if route != "health" and not request.headers.get("authorization"):
            metrics["unauthorized"] += 1
            return JSONResponse(
                {"detail": "Unauthorized"}, status_code=401,
                headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
            )
        headers = {"accept-encoding": "identity"}
        for name in ("authorization", "content-type", "accept"):
            if name in request.headers:
                headers[name] = request.headers[name]
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > MAX_REQUEST_BYTES:
                metrics["rejected"] += 1
                return _error(413, "API request too large")
        try:
            private_socket_path(path)
            verify_socket(path)
            url = httpx.URL("http://daedalus-owner").copy_with(
                path="/api/v1/" + route, query=query or None,
            )
            async with request.app.state.owner_client.stream(
                request.method, url, headers=headers, content=bytes(body),
            ) as reply:
                if 300 <= reply.status_code < 400:
                    metrics["owner_unavailable"] += 1
                    return _error(502, "Unexpected owner response")
                payload = bytearray()
                async for chunk in reply.aiter_bytes():
                    payload.extend(chunk)
                    if len(payload) > MAX_RESPONSE_BYTES:
                        metrics["owner_unavailable"] += 1
                        return _error(502, "Owner response too large")
                metrics["forwarded"] += 1
                if reply.status_code == 401:
                    metrics["unauthorized"] += 1
                if route == "metrics" and request.method == "GET" and reply.status_code == 200:
                    try:
                        parsed = json.loads(payload)
                        if isinstance(parsed, dict) and isinstance(parsed.get("components"), dict):
                            parsed["components"]["facade"] = dict(metrics)
                            return JSONResponse(parsed, status_code=200, headers=_safe_headers(reply))
                    except ValueError:
                        pass
                return Response(bytes(payload), status_code=reply.status_code,
                                headers=_safe_headers(reply))
        except (OwnerTransportError, httpx.HTTPError, OSError):
            # Never retry a write after an ambiguous transport failure.
            metrics["owner_unavailable"] += 1
            return _error(503, "Owner unavailable; request outcome may be unknown")

    return app
