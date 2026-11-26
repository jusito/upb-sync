"""Stateful CalDAV mock for the calendar service (plan calendar-sync §13, D51).

`DavMock.handle(httpx.Request) -> httpx.Response` serves in process through `httpx.MockTransport`, and
`DavMock.serve()` puts the same handler behind a local HTTP server for subprocess tests (with
`RedirectingTransport`). It implements PROPFIND (Depth 0/1), MKCALENDAR, GET, PUT (If-Match, If-None-Match, 412) and
DELETE, Basic authentication, principal and home, `/.well-known/caldav` with 301, and counts requests (Δ0).
Switches for server quirks are plain attributes.
"""

import base64
import hashlib
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.sax.saxutils import escape

import httpx

HOST = "dav.example.org"
PORT = 8443
ORIGIN = f"https://{HOST}:{PORT}"


@dataclass
class Seen:
    method: str
    path: str
    headers: dict
    body: bytes


@dataclass
class DavMock:
    user: str = "upb-sync"
    secret: str = "synthetic-dav-pass"
    principal: str = "/upb-sync/"
    home: str = "/upb-sync/"
    root_principal: bool = True  # `current-user-principal` on `/` (otherwise only via /.well-known/caldav)
    wellknown_redirect: str | None = None  # 301 Location of /.well-known/caldav
    calendars: dict = field(default_factory=dict)  # path → {"kind": calendar|addressbook|plain|vtodo}
    items: dict = field(default_factory=dict)  # path → (etag, body)
    requests: list = field(default_factory=list)
    # quirks
    put_etag: str = "strong"  # strong | weak | none
    rewrite: bool = False  # the server changes the body on PUT (and then gives no strong ETag)
    without_etag: set = field(default_factory=set)  # children listed without getetag
    href_outside: bool = False
    unauthorized: bool = False
    unauthenticated: bool = False
    status_for: dict = field(default_factory=dict)  # (method, path) → status (once per entry: list or int)
    retry_after: str | None = None
    foreign_redirect: bool = False
    redirect_to: dict = field(default_factory=dict)  # path → Location of a 301 on PROPFIND (same origin)
    doctype: bool = False
    mkcalendar_status: int = 201
    reject_vtodo: bool = False  # a server without VTODO support: every PUT of a VTODO gets 415
    after_request: object = None  # callable(seen) after the server processed a request
    before_request: object = None  # callable(seen) before the server processes a request
    counter: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    # helpers for tests
    def calendar_path(self, segment="upb-sync/") -> str:
        return self.home + segment

    def add_calendar(self, kind="calendar", segment="upb-sync/"):
        self.calendars[self.calendar_path(segment)] = {"kind": kind}

    def add_item(self, name, body=b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", segment="upb-sync/"):
        path = self.calendar_path(segment) + name
        self.items[path] = (self._etag(body), body)
        return path

    def names(self, segment="upb-sync/") -> dict:
        prefix = self.calendar_path(segment)
        return {p[len(prefix):]: v for p, v in self.items.items() if p.startswith(prefix)}

    def user_edit(self, name, change=b"STATUS:COMPLETED", segment="upb-sync-tasks/"):
        """A change of the user in his app (e.g. ticked off): new body, new ETag."""
        path = self.calendar_path(segment) + name
        body = self.items[path][1].replace(b"STATUS:NEEDS-ACTION", change)
        self.items[path] = (self._etag(body + b"user"), body)

    def writes(self) -> list:
        return [r for r in self.requests if r.method in ("PUT", "DELETE", "MKCALENDAR")]

    def _etag(self, body) -> str:
        self.counter += 1
        return '"' + hashlib.sha256(body).hexdigest()[:12] + f"-{self.counter}" + '"'

    # protocol
    def handle(self, request: httpx.Request) -> httpx.Response:
        with self._lock:
            seen = Seen(request.method, request.url.raw_path.decode(), dict(request.headers), request.content)
            self.requests.append(seen)
            if self.before_request is not None:
                self.before_request(seen)
            response = self._handle(request, seen)
            if self.after_request is not None:
                self.after_request(seen)
            return response

    def _handle(self, request, seen) -> httpx.Response:
        expected = "Basic " + base64.b64encode(f"{self.user}:{self.secret}".encode()).decode()
        if self.unauthorized or request.headers.get("authorization") != expected:
            return httpx.Response(401, headers={"WWW-Authenticate": 'Basic realm="dav"'})
        override = self.status_for.get((seen.method, seen.path))
        if override is not None:
            status = override.pop(0) if isinstance(override, list) else override
            if isinstance(override, list) and not override:
                del self.status_for[(seen.method, seen.path)]
            if status is not None:
                head = {"Retry-After": self.retry_after} if self.retry_after else {}
                if status in (301, 302, 307, 308):
                    head["Location"] = "https://elsewhere.example.org/x/" if self.foreign_redirect else seen.path
                return httpx.Response(status, headers=head)
        method = seen.method
        if method == "PROPFIND" and seen.path in self.redirect_to:
            return httpx.Response(301, headers={"Location": self.redirect_to[seen.path]})
        if method == "PROPFIND":
            return self._propfind(seen, request.headers.get("depth"))
        if method == "MKCALENDAR":
            if seen.path in self.calendars or not seen.path.startswith(self.home):
                return httpx.Response(405)
            if self.mkcalendar_status == 201:
                self.calendars[seen.path] = {"kind": "vtodo" if b'name="VTODO"' in seen.body else "calendar"}
            return httpx.Response(self.mkcalendar_status)
        if method == "GET":
            current = self.items.get(seen.path)
            if current is None:
                return httpx.Response(404)
            return httpx.Response(200, content=current[1],
                                  headers={"ETag": current[0], "Content-Type": "text/calendar; charset=utf-8"})
        if method == "PUT":
            return self._put(seen, request)
        if method == "DELETE":
            current = self.items.get(seen.path)
            if current is None:
                return httpx.Response(404)
            if request.headers.get("if-match") != current[0]:
                return httpx.Response(412)
            del self.items[seen.path]
            return httpx.Response(204)
        return httpx.Response(405)

    def _put(self, seen, request):
        parent = seen.path.rsplit("/", 1)[0] + "/"
        if parent not in self.calendars:
            return httpx.Response(409)
        current = self.items.get(seen.path)
        if self.reject_vtodo and b"\r\nBEGIN:VTODO\r\n" in seen.body:
            return httpx.Response(415)
        if request.headers.get("if-none-match") == "*" and current is not None:
            return httpx.Response(412)
        if "if-match" in request.headers and (current is None or request.headers["if-match"] != current[0]):
            return httpx.Response(412)
        body = seen.body.replace(b"\r\nEND:VEVENT", b"\r\nX-REWRITTEN:1\r\nEND:VEVENT") if self.rewrite else seen.body
        etag = self._etag(body)
        self.items[seen.path] = (etag, body)
        head = {}
        if self.put_etag == "strong" and not self.rewrite:
            head["ETag"] = etag
        elif self.put_etag == "weak":
            head["ETag"] = "W/" + etag
        return httpx.Response(204 if current else 201, headers=head)

    def _multistatus(self, responses: list[str]) -> httpx.Response:
        doctype = '<!DOCTYPE x [<!ENTITY a "b">]>' if self.doctype else ""
        body = ('<?xml version="1.0" encoding="utf-8"?>' + doctype +
                '<D:multistatus xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
                + "".join(responses) + "</D:multistatus>")
        return httpx.Response(207, content=body.encode(), headers={"Content-Type": "application/xml; charset=utf-8"})

    @staticmethod
    def _response(href: str, props: str, missing: str = "") -> str:
        out = f"<D:response><D:href>{escape(href)}</D:href>"
        out += f"<D:propstat><D:prop>{props}</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat>"
        if missing:
            out += f"<D:propstat><D:prop>{missing}</D:prop><D:status>HTTP/1.1 404 Not Found</D:status></D:propstat>"
        return out + "</D:response>"

    def _collection_props(self, path) -> str:
        kind = self.calendars[path]["kind"]
        types = {"calendar": "<D:collection/><C:calendar/>", "vtodo": "<D:collection/><C:calendar/>",
                 "addressbook": '<D:collection/><CR:addressbook xmlns:CR="urn:ietf:params:xml:ns:carddav"/>',
                 "plain": "<D:collection/>"}[kind]
        comps = {"vtodo": '<C:supported-calendar-component-set><C:comp name="VTODO"/></C:supported-calendar-component-set>',
                 "calendar": '<C:supported-calendar-component-set><C:comp name="VEVENT"/></C:supported-calendar-component-set>'
                 }.get(kind, "")
        return f"<D:resourcetype>{types}</D:resourcetype>{comps}"

    def _propfind(self, seen, depth):
        path = seen.path
        principal = f"<D:current-user-principal><D:href>{self.principal}</D:href></D:current-user-principal>"
        if self.unauthenticated:
            principal = "<D:current-user-principal><D:unauthenticated/></D:current-user-principal>"
        if path == "/.well-known/caldav":
            if self.wellknown_redirect:
                location = "https://elsewhere.example.org/" if self.foreign_redirect else self.wellknown_redirect
                return httpx.Response(301, headers={"Location": location})
            return self._multistatus([self._response(path, principal + "<D:resourcetype><D:collection/></D:resourcetype>")])
        if depth == "0":
            if path == "/" or path == "/dav/":
                if not self.root_principal:
                    return self._multistatus([self._response(path, "<D:resourcetype><D:collection/></D:resourcetype>",
                                                             "<D:current-user-principal/>")])
                return self._multistatus([self._response(path, principal + "<D:resourcetype><D:collection/></D:resourcetype>")])
            if path == self.principal or path == self.home:
                props = (f"<C:calendar-home-set><D:href>{self.home}</D:href></C:calendar-home-set>"
                         "<D:resourcetype><D:collection/><D:principal/></D:resourcetype>")
                if path == self.principal:
                    props = principal + props
                return self._multistatus([self._response(path, props)])
            if path in self.calendars:
                return self._multistatus([self._response(path, self._collection_props(path)
                                                         + "<D:displayname>x</D:displayname>")])
            return httpx.Response(404)
        if depth == "1" and path in self.calendars:
            responses = [self._response(path, self._collection_props(path) + "<D:getetag/>")]
            for item, (etag, _) in sorted(self.items.items()):
                if item.rsplit("/", 1)[0] + "/" == path:
                    props = '<D:resourcetype/><D:getcontenttype>text/calendar; charset=utf-8</D:getcontenttype>'
                    if item in self.without_etag:
                        responses.append(self._response(item, props, "<D:getetag/>"))
                    else:
                        responses.append(self._response(item, props + f"<D:getetag>{escape(etag)}</D:getetag>"))
            for sub in self.calendars:
                if sub != path and sub.startswith(path) and "/" not in sub[len(path):].rstrip("/"):
                    responses.append(self._response(sub, self._collection_props(sub) + '<D:getetag>"c"</D:getetag>'))
            if self.href_outside:
                responses.append(self._response("/elsewhere/x.ics", "<D:getetag>\"x\"</D:getetag>"))
            return self._multistatus(responses)
        return httpx.Response(404)

    # HTTP server for subprocess tests
    def serve(self) -> "MockServer":
        return MockServer(self)


class MockServer:
    def __init__(self, mock: DavMock):
        mock_ = mock

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def _process(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                request = httpx.Request(self.command, f"{ORIGIN}{self.path}",
                                        headers=[(k, v) for k, v in self.headers.items()], content=body)
                response = mock_.handle(request)
                self.send_response(response.status_code)
                for name, value in response.headers.items():
                    if name.lower() != "content-length":
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(response.content)))
                self.end_headers()
                self.wfile.write(response.content)

            do_PROPFIND = do_MKCALENDAR = do_PUT = do_DELETE = do_GET = do_POST = _process

            def log_message(self, *args):
                pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass

        self._httpd = Server(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def stop(self):
        self._httpd.shutdown()
        self._httpd.server_close()
