import json
import logging
import time
from uuid import uuid4

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

LOG = logging.getLogger("knowledgehub.http")


class BodyLimit(Exception):
    pass


def error_response(status: int, code: str, message: str, request_id: str, details=None):
    return JSONResponse({"code": code, "message": message, "request_id": request_id,
                         "details": details or []}, status_code=status)


class HttpGuard:
    def __init__(self, app, origin: str, upload_limit: int):
        self.app = app
        self.origin = origin
        self.upload_limit = upload_limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        is_api = path == "/health" or path.startswith("/v1/")
        method = scope["method"]
        headers = Headers(scope=scope)
        request_id = str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        status = 500
        received = 0
        started = False
        clock = time.perf_counter()
        limit = self.upload_limit + 32768 if method == "POST" and path == "/v1/documents" else 32768

        async def write(message):
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                response_headers = list(message.get("headers", []))
                response_headers.extend([
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"x-frame-options", b"DENY"),
                    (b"permissions-policy", b"geolocation=(), camera=(), microphone=()"),
                    (b"x-request-id", request_id.encode()),
                    (b"content-security-policy", (
                        b"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' "
                        b"'unsafe-inline'; img-src 'self' data:; object-src 'none'; "
                        b"base-uri 'none'; frame-ancestors 'none'; form-action 'self'; connect-src 'self'"
                    )),
                ])
                if is_api:
                    response_headers.append((b"cache-control", b"no-store"))
                elif status == 200 and path.startswith("/_next/static/"):
                    response_headers.append((b"cache-control", b"public, max-age=31536000, immutable"))
                message["headers"] = response_headers
            await send(message)

        async def bounded_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise BodyLimit
            return message

        try:
            if is_api and method not in {"GET", "HEAD", "OPTIONS"}:
                origin = headers.get("origin")
                same_origin = origin == self.origin or (
                    origin is None and headers.get("x-knowledgehub-client") == "local"
                    and headers.get("sec-fetch-site") in (None, "same-origin")
                )
                if not same_origin:
                    response = error_response(403, "origin", "La solicitud debe provenir de esta aplicación.", request_id)
                    await response(scope, receive, write)
                    return
                length = headers.get("content-length")
                if length and (not length.isdecimal() or int(length) > limit):
                    raise BodyLimit
            await self.app(scope, bounded_receive if is_api else receive, write)
        except BodyLimit:
            if not started:
                response = error_response(413, "file_size", "La solicitud supera el límite permitido.", request_id)
                await response(scope, receive, write)
        except Exception as exc:
            LOG.error(json.dumps({"event": "http_error", "request_id": request_id, "type": type(exc).__name__}))
            if not started:
                response = error_response(500, "internal_error", "Ocurrió un error interno.", request_id)
                await response(scope, receive, write)
            else:
                raise
        finally:
            if is_api:
                route = scope.get("route")
                LOG.info(json.dumps({
                    "event": "request", "request_id": request_id, "method": method,
                    "route": getattr(route, "path", "unmatched"), "status": status,
                    "duration_ms": round((time.perf_counter() - clock) * 1000),
                }))
