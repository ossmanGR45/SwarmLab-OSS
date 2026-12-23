"""Loopback HTTP policy, bounded request bodies, and safe API errors."""

import logging
import os
import re
from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .models import ErrorDetail, ErrorEnvelope, FieldError

MAX_REQUEST_BYTES = 128 * 1024
_DEV_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")
_HOST = re.compile(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::([0-9]{1,5}))?", re.I)
_LOG = logging.getLogger(__name__)


class ApiProblem(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def error_response(
    status: int,
    code: str,
    message: str,
    *,
    fields: Sequence[FieldError] = (),
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    envelope = ErrorEnvelope(
        error=ErrorDetail(code=code, message=message, fields=list(fields))
    )
    return JSONResponse(
        envelope.model_dump(mode="json", by_alias=True), status, headers=headers
    )


def local_origins(origins: tuple[str, ...] | None) -> frozenset[str]:
    if origins is None:
        configured = os.environ.get("SWARMLAB_ALLOWED_ORIGINS")
        origins = (
            _DEV_ORIGINS
            if configured is None
            else tuple(item.strip() for item in configured.split(",") if item.strip())
        )
    for origin in origins:
        url = urlsplit(origin)
        if (
            url.scheme not in ("http", "https")
            or not _valid_host(url.netloc)
            or origin != f"{url.scheme}://{url.netloc.lower()}"
        ):
            raise ValueError("allowed origins must be explicit loopback HTTP origins")
    return frozenset(origins)


class LocalBoundary:
    def __init__(self, app: ASGIApp, origins: frozenset[str]) -> None:
        self.app = app
        self.origins = origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        if len(hosts) != 1 or not _valid_host(hosts[0]):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            response = error_response(
                403, "host_denied", "A loopback Host is required."
            )
            await response(scope, receive, send)
            return
        origin_headers = headers.getlist("origin")
        origin = origin_headers[0] if len(origin_headers) == 1 else None
        scheme = {"ws": "http", "wss": "https"}.get(scope["scheme"], scope["scheme"])
        same_origin = f"{scheme}://{hosts[0].lower()}"
        if (
            len(origin_headers) > 1
            or origin is not None
            and origin != same_origin
            and origin not in self.origins
        ):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            response = error_response(
                403, "origin_denied", "Browser origin is not allowed."
            )
            await response(scope, receive, send)
            return

        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        started = False

        async def with_cors(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                if origin is not None:
                    response_headers = MutableHeaders(scope=message)
                    response_headers["Access-Control-Allow-Origin"] = origin
                    response_headers.add_vary_header("Origin")
            await send(message)

        if (
            scope["method"] == "OPTIONS"
            and origin is not None
            and "access-control-request-method" in headers
        ):
            preflight = _preflight(headers)
            await preflight(scope, receive, with_cors)
            return

        downstream_receive = receive
        if scope["method"] in ("POST", "PUT", "DELETE"):
            request_body = bytearray()
            while True:
                incoming = await receive()
                if incoming["type"] == "http.disconnect":
                    return
                part: bytes = incoming.get("body", b"")
                if len(request_body) + len(part) > MAX_REQUEST_BYTES:
                    response = error_response(
                        413, "body_too_large", "Request exceeds the 128 KiB limit."
                    )
                    await response(scope, receive, with_cors)
                    return
                request_body.extend(part)
                if not incoming.get("more_body", False):
                    break
            delivered = False

            async def buffered() -> Message:
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {
                    "type": "http.request",
                    "body": bytes(request_body),
                    "more_body": False,
                }

            downstream_receive = buffered
        try:
            await self.app(scope, downstream_receive, with_cors)
        except Exception as exc:
            if started:
                raise
            _LOG.error("Unexpected API failure (%s)", type(exc).__name__)
            response = error_response(
                500, "internal_error", "Unexpected service failure."
            )
            await response(scope, downstream_receive, with_cors)


def _preflight(headers: Headers) -> Response:
    method = headers["access-control-request-method"]
    names = {
        name.strip().lower()
        for name in headers.get("access-control-request-headers", "").split(",")
    } - {""}
    if method not in ("GET", "POST", "PUT", "DELETE") or names - {"content-type"}:
        return error_response(
            403, "preflight_denied", "Requested method or header is not allowed."
        )
    return Response(
        status_code=204,
        headers={
            "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Max-Age": "600",
            "Vary": "Access-Control-Request-Method, Access-Control-Request-Headers",
        },
    )


def _valid_host(host: str) -> bool:
    match = _HOST.fullmatch(host)
    if match is None:
        return False
    port = match.group(1)
    return port is None or 1 <= int(port) <= 65535
