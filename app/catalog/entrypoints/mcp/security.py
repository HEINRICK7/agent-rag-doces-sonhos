"""HTTP boundary controls for the remote catalog MCP endpoint."""

import asyncio
import hashlib
import hmac
import json
import re
import time
from collections import deque
from urllib.parse import urlsplit
from uuid import uuid4

from app.catalog.entrypoints.mcp.telemetry import correlation_id_context
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,80}$")
_JSON_HEADERS = [(b"content-type", b"application/json; charset=utf-8")]


class SlidingWindowRateLimiter:
    """Bounded per-identity request limiter for this single-process service."""

    def __init__(self, requests_per_minute: int, *, max_identities: int = 2_048) -> None:
        self._limit = requests_per_minute
        self._max_identities = max_identities
        self._requests: dict[str, deque[float]] = {}
        self._lock = asyncio.Lock()

    async def allow(self, identity: str) -> bool:
        now = time.monotonic()
        async with self._lock:
            requests = self._requests.setdefault(identity, deque())
            while requests and now - requests[0] >= 60:
                requests.popleft()
            if len(requests) >= self._limit:
                return False
            requests.append(now)
            if len(self._requests) > self._max_identities:
                expired = [
                    key
                    for key, values in self._requests.items()
                    if not values or now - values[-1] >= 60
                ]
                for key in expired:
                    self._requests.pop(key, None)
                while len(self._requests) > self._max_identities:
                    self._requests.pop(next(iter(self._requests)))
            return True


class CatalogMcpSecurityMiddleware:
    """Require bearer auth and reject unapproved Host/Origin values."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        bearer_token: str,
        allowed_hosts: tuple[str, ...],
        allowed_origins: tuple[str, ...],
        requests_per_minute: int,
    ) -> None:
        self.app = app
        self._bearer_token = bearer_token.encode("utf-8")
        self._allowed_hosts = frozenset(host.lower().rstrip(".") for host in allowed_hosts)
        self._allowed_origins = frozenset(origin.lower().rstrip("/") for origin in allowed_origins)
        self._limiter = SlidingWindowRateLimiter(requests_per_minute)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = _header_values(scope)
        request_id = _request_id(headers.get(b"x-correlation-id", [b""])[0])
        token = correlation_id_context.set(request_id)
        try:
            host_values = headers.get(b"host", [])
            if len(host_values) != 1 or not self._is_allowed_host(host_values[0].decode("latin-1")):
                await _send_error(
                    send,
                    421,
                    -32000,
                    "INVALID_HOST",
                    "Host não permitido.",
                    request_id,
                )
                return

            origin_values = headers.get(b"origin", [])
            if len(origin_values) > 1:
                await _send_error(
                    send,
                    403,
                    -32000,
                    "INVALID_ORIGIN",
                    "Origem não permitida.",
                    request_id,
                )
                return
            if origin_values:
                origin = origin_values[0].decode("latin-1").lower().rstrip("/")
                if origin not in self._allowed_origins:
                    await _send_error(
                        send,
                        403,
                        -32000,
                        "INVALID_ORIGIN",
                        "Origem não permitida.",
                        request_id,
                    )
                    return

            path = scope.get("path", "")
            if path == "/healthz" and scope.get("method") == "GET":
                await self._call_with_request_id(scope, receive, send, request_id)
                return

            auth_values = headers.get(b"authorization", [])
            supplied = _bearer_value(auth_values)
            authenticated = supplied is not None and hmac.compare_digest(
                supplied.encode("utf-8"),
                self._bearer_token,
            )
            identity = (
                "token:" + hashlib.sha256(self._bearer_token).hexdigest()
                if authenticated
                else "peer:" + _peer_address(scope)
            )
            if not await self._limiter.allow(identity):
                await _send_error(
                    send,
                    429,
                    -32003,
                    "RATE_LIMITED",
                    "Limite de requisições atingido. Tente novamente mais tarde.",
                    request_id,
                    extra_headers=[(b"retry-after", b"60")],
                )
                return
            if not authenticated:
                await _send_error(
                    send,
                    401,
                    -32001,
                    "AUTHENTICATION_REQUIRED",
                    "Credencial MCP inválida ou ausente.",
                    request_id,
                    extra_headers=[(b"www-authenticate", b"Bearer")],
                )
                return

            await self._call_with_request_id(scope, receive, send, request_id)
        finally:
            correlation_id_context.reset(token)

    async def _call_with_request_id(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        request_id: str,
    ) -> None:
        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers = list(message.get("headers", []))
                response_headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": response_headers}
            await send(message)

        await self.app(scope, receive, send_with_request_id)

    def _is_allowed_host(self, raw_value: str) -> bool:
        if not raw_value or any(character.isspace() for character in raw_value):
            return False
        try:
            parsed = urlsplit(f"//{raw_value}")
            if (
                parsed.username is not None
                or parsed.password is not None
                or parsed.path
                or parsed.query
                or parsed.fragment
            ):
                return False
            hostname = (parsed.hostname or "").lower().rstrip(".")
            port = parsed.port
        except ValueError:
            return False
        if not hostname:
            return False
        normalized_host_port = f"{hostname}:{port}" if port is not None else hostname
        return normalized_host_port in self._allowed_hosts or hostname in self._allowed_hosts


def _header_values(scope: Scope) -> dict[bytes, list[bytes]]:
    values: dict[bytes, list[bytes]] = {}
    for key, value in scope.get("headers", []):
        values.setdefault(key.lower(), []).append(value)
    return values


def _bearer_value(values: list[bytes]) -> str | None:
    if len(values) != 1:
        return None
    try:
        value = values[0].decode("ascii")
    except UnicodeDecodeError:
        return None
    scheme, separator, credential = value.partition(" ")
    if not separator or scheme.lower() != "bearer" or not credential or " " in credential:
        return None
    return credential


def _request_id(value: bytes) -> str:
    try:
        candidate = value.decode("ascii")
    except UnicodeDecodeError:
        candidate = ""
    return candidate if _REQUEST_ID_PATTERN.fullmatch(candidate) else uuid4().hex


def _peer_address(scope: Scope) -> str:
    client = scope.get("client")
    if isinstance(client, tuple) and client:
        return str(client[0])[:64]
    return "unknown"


async def _send_error(
    send: Send,
    status: int,
    rpc_code: int,
    code: str,
    message: str,
    request_id: str,
    *,
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "error": {"code": rpc_code, "message": message, "data": {"code": code}},
            "id": None,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    headers = [
        *_JSON_HEADERS,
        (b"content-length", str(len(body)).encode("ascii")),
        (b"x-request-id", request_id.encode("ascii")),
        *(extra_headers or []),
    ]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})
