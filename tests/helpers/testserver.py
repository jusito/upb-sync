"""Local test server on 127.0.0.1 and a test transport that redirects to it.

The server records every request (method, Host header, path, headers, body)
and responds by routes `(method, host, path) → response`. The test transport
rewrites `https://<host>` to `http://127.0.0.1:<port>` and keeps the
`Host` header; it counts its calls (transport delta).
"""

import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx


@dataclass
class Recording:
    method: str
    host: str
    path: str
    header: dict
    body: bytes


@dataclass
class Route:
    status: int = 200
    header: dict = field(default_factory=dict)
    body: bytes = b"ok"
    delay: float = 0.0
    abort_after: int | None = None
    chunked: bool = False
    pause_after: int | None = None  # slow body: after so many bytes `paused` is set, the rest waits for `stop`


class Testserver:
    def __init__(self) -> None:
        self.requests: list[Recording] = []
        self.routes: dict[tuple[str, str, str], Route] = {}
        self.paused = threading.Event()
        self._stopped = threading.Event()
        self.date = None  # callable → value of the `Date` header; None: the real clock; a route's own Date wins
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"
            _own_date = False

            def send_response(self, code, message=None):
                self.log_request(code)
                self.send_response_only(code, message)
                self.send_header("Server", self.version_string())
                if not self._own_date:
                    self.send_header("Date", server.date() if server.date is not None else self.date_time_string())

            def _process(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                host = self.headers.get("Host", "")
                server.requests.append(Recording(self.command, host, self.path, dict(self.headers), body))
                path_without_query = self.path.split("?")[0]
                route = server.routes.get((self.command, host, self.path)) or server.routes.get(
                    (self.command, host, path_without_query)
                ) or Route()
                if callable(route):
                    route = route(server.requests[-1])
                if route.delay:
                    time.sleep(route.delay)
                if route.chunked:
                    self.protocol_version = "HTTP/1.1"
                self._own_date = any(k.lower() == "date" for k in route.header)
                self.send_response(route.status)
                for name, val in route.header.items():
                    for w in val if isinstance(val, list) else [val]:
                        self.send_header(name, w)
                if route.chunked:
                    self.send_header("Transfer-Encoding", "chunked")
                    self.send_header("Connection", "close")
                    self.close_connection = True
                elif not any(k.lower() == "content-length" for k in route.header):
                    self.send_header("Content-Length", str(len(route.body)))
                self.end_headers()
                payload = route.body if route.abort_after is None else route.body[:route.abort_after]
                if route.chunked:
                    for start in range(0, len(payload), 65536):
                        chunk = payload[start:start + 65536]
                        self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                    if route.abort_after is None:
                        self.wfile.write(b"0\r\n\r\n")
                elif route.pause_after is not None:
                    self.wfile.write(payload[:route.pause_after])
                    self.wfile.flush()
                    server.paused.set()
                    server._stopped.wait(60)
                    self.wfile.write(payload[route.pause_after:])
                else:
                    self.wfile.write(payload)

            do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = _process

            def log_message(self, *args) -> None:
                pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address) -> None:
                pass  # do not print aborted connections (timeout test)

        self._httpd = Server(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self._thread.start()

    def route(self, method: str, host: str, path: str, **kw) -> None:
        self.routes[(method, host, path)] = Route(**kw)

    def stop(self) -> None:
        self._stopped.set()
        self._httpd.shutdown()
        self._httpd.server_close()


class RedirectingTransport(httpx.BaseTransport):
    """Test transport: same bytes, only the target is the local server."""

    def __init__(self, port: int) -> None:
        self._port = port
        self._inner = httpx.HTTPTransport(retries=0)
        self.calls = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        destination = request.url.copy_with(scheme="http", host="127.0.0.1", port=self._port)
        redirected = httpx.Request(
            request.method, destination, headers=request.headers, content=request.content, extensions=request.extensions
        )
        return self._inner.handle_request(redirected)

    def close(self) -> None:
        self._inner.close()
