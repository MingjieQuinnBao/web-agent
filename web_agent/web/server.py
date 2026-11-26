"""Loopback HTTP transport with explicit application injection."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import mimetypes
import os
from pathlib import Path
import socket
from urllib.parse import parse_qs, unquote, urlsplit

from ..domain import ConflictError, ModelError, NotFoundError, UserError
from .events import EventWriter
from .errors import error_payload
from .routes import Response, route


STATIC_ROOT = Path(__file__).with_name("static").resolve()
MAX_BODY_BYTES = 32 * 1024 * 1024


class LocalHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def create_server(app, port: int = 8788) -> LocalHTTPServer:
    from ..infrastructure.accounts import Accounts
    accounts = Accounts(app)
    class Handler(BaseHTTPRequestHandler):
        def _json(self, response: Response):
            data = json.dumps(response.body, ensure_ascii=False).encode("utf-8")
            self._bytes(data, "application/json; charset=utf-8", response.status, response.headers)

        def _bytes(self, data, content_type, status=200, headers=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            if self.headers.get("Transfer-Encoding"):
                raise UserError("invalidRequest")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= MAX_BODY_BYTES:
                raise UserError("requestTooLarge")
            if not length:
                return {}
            if self.headers.get_content_type() != "application/json":
                raise UserError("invalidJSON")
            raw = self.rfile.read(length)
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise UserError("invalidJSON")
            return value

        def _dispatch(self):
            writer = None
            try:
                path = unquote(urlsplit(self.path).path)
                if self.command == "GET" and (path in {"/", "/diagnostics"} or path.startswith("/static/")):
                    relative = {"/": "index.html", "/diagnostics": "diagnostics.html"}.get(path, path.removeprefix("/static/"))
                    target = (STATIC_ROOT / relative).resolve()
                    if not target.is_relative_to(STATIC_ROOT) or not target.is_file():
                        raise NotFoundError("notFound")
                    content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                    if target.suffix == ".js":
                        content_type = "application/javascript"
                    self._bytes(target.read_bytes(), content_type)
                    return
                body = {}
                if self.command in {"POST", "PATCH", "DELETE", "PUT"}:
                    origin = self.headers.get("Origin")
                    if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                        self._json(Response(error_payload(code="originMismatch"), 403))
                        return
                    body = self._body()
                if path in {'/api/auth/login', '/api/auth/register'} and self.command == 'POST':
                    token, user = accounts.authenticate(body, path.endswith('register'))
                    self._json(Response({'user': user}, headers={'Set-Cookie': f'assistant_auth={token}; HttpOnly; SameSite=Strict; Path=/'}))
                    return
                if path == '/api/auth/logout' and self.command == 'POST':
                    token, _ = accounts.identity(self.headers)
                    accounts.tokens.pop(token, None)
                    self._json(Response({}, headers={'Set-Cookie':'assistant_auth=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0'}))
                    return
                if path == '/api/auth/me':
                    _, user = accounts.identity(self.headers)
                    self._json(Response({'user': user}))
                    return
                if path == '/api/auth/guest/end' and self.command == 'POST':
                    with accounts.lock:
                        guest=accounts.guests.pop(self.headers.get('X-Guest-Token',''), None)
                        if guest:guest[1].chat.tasks.cancel_all()
                    self._json(Response({})); return
                scoped, user = accounts.application(self.headers)
                guest_lease = accounts.guests.get(self.headers.get('X-Guest-Token',''), (None,))[0]
                if path == '/api/profile/summary':
                    if not user:
                        self._json(Response(error_payload(code='loginRequired'),403)); return
                    if self.command == 'POST': self._json(Response(scoped.chat.memory_summary()))
                    elif self.command == 'PUT': self._json(Response(scoped.chat.memory_summary(body)))
                    else: self._json(Response(error_payload(code='notFound'),404))
                    return
                if path == '/api/profile':
                    if not user:
                        self._json(Response(error_payload(code='loginRequired'),403)); return
                    memory = scoped.chat.memory
                    if self.command == 'GET': self._json(Response(memory.get()))
                    elif self.command == 'PUT': self._json(Response(memory.save(body)))
                    else: self._json(Response(error_payload(code='notFound'),404))
                    return
                response = route(scoped, self.command, path, body, parse_qs(urlsplit(self.path).query))
                if response.stream:
                    writer = EventWriter(self)
                    result = response.stream(writer.send)
                    writer.send("done", **result)
                else:
                    self._json(response)
            except (ValueError, FileNotFoundError, ModelError) as exc:
                status = 409 if isinstance(exc, ConflictError) else 404 if isinstance(exc, FileNotFoundError) else 502 if isinstance(exc, ModelError) else 400
                if writer and writer.started:
                    writer.send("error", **error_payload(exc))
                else:
                    self._json(Response(error_payload(exc), status))
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:
                logging.getLogger(__name__).exception("Request failed: %s", self.path)
                if writer and writer.started:
                    writer.send("error", **error_payload())
                else:
                    self._json(Response(error_payload(), 500))

        do_GET = do_POST = do_PATCH = do_DELETE = do_PUT = _dispatch

        def log_message(self, format, *args):
            pass

    server = LocalHTTPServer(("127.0.0.1", port), Handler)
    server.accounts = accounts
    return server

