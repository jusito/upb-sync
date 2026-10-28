"""Lokaler Testserver auf 127.0.0.1 und ein Test-Transport, der dorthin umbiegt.

Der Server zeichnet jeden Request auf (Methode, Host-Header, Pfad, Header, Body)
und antwortet nach Routen `(methode, host, pfad) → Antwort`. Der Test-Transport
schreibt `https://<host>` auf `http://127.0.0.1:<port>` um und lässt den
`Host`-Header stehen; er zählt seine Aufrufe (Transportdelta).
"""

import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx


@dataclass
class Aufzeichnung:
    methode: str
    host: str
    pfad: str
    header: dict
    body: bytes


@dataclass
class Route:
    status: int = 200
    header: dict = field(default_factory=dict)
    body: bytes = b"ok"
    verzoegerung: float = 0.0
    abbruch_nach: int | None = None
    chunked: bool = False


class Testserver:
    def __init__(self) -> None:
        self.anfragen: list[Aufzeichnung] = []
        self.routen: dict[tuple[str, str, str], Route] = {}
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def _bearbeite(self) -> None:
                laenge = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(laenge) if laenge else b""
                host = self.headers.get("Host", "")
                server.anfragen.append(Aufzeichnung(self.command, host, self.path, dict(self.headers), body))
                pfad_ohne_query = self.path.split("?")[0]
                route = server.routen.get((self.command, host, self.path)) or server.routen.get(
                    (self.command, host, pfad_ohne_query)
                ) or Route()
                if callable(route):
                    route = route(server.anfragen[-1])
                if route.verzoegerung:
                    time.sleep(route.verzoegerung)
                if route.chunked:
                    self.protocol_version = "HTTP/1.1"
                self.send_response(route.status)
                for name, wert in route.header.items():
                    for w in wert if isinstance(wert, list) else [wert]:
                        self.send_header(name, w)
                if route.chunked:
                    self.send_header("Transfer-Encoding", "chunked")
                    self.send_header("Connection", "close")
                    self.close_connection = True
                elif not any(k.lower() == "content-length" for k in route.header):
                    self.send_header("Content-Length", str(len(route.body)))
                self.end_headers()
                daten = route.body if route.abbruch_nach is None else route.body[:route.abbruch_nach]
                if route.chunked:
                    for start in range(0, len(daten), 65536):
                        chunk = daten[start:start + 65536]
                        self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                    if route.abbruch_nach is None:
                        self.wfile.write(b"0\r\n\r\n")
                else:
                    self.wfile.write(daten)

            do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = _bearbeite

            def log_message(self, *args) -> None:
                pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address) -> None:
                pass  # abgebrochene Verbindungen (Timeout-Test) nicht ausgeben

        self._httpd = Server(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self._thread.start()

    def route(self, methode: str, host: str, pfad: str, **kw) -> None:
        self.routen[(methode, host, pfad)] = Route(**kw)

    def stoppen(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


class UmbiegenderTransport(httpx.BaseTransport):
    """Test-Transport: gleiche Bytes, nur das Ziel ist der lokale Server."""

    def __init__(self, port: int) -> None:
        self._port = port
        self._innen = httpx.HTTPTransport(retries=0)
        self.aufrufe = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.aufrufe += 1
        ziel = request.url.copy_with(scheme="http", host="127.0.0.1", port=self._port)
        umgebogen = httpx.Request(
            request.method, ziel, headers=request.headers, content=request.content, extensions=request.extensions
        )
        return self._innen.handle_request(umgebogen)

    def close(self) -> None:
        self._innen.close()
