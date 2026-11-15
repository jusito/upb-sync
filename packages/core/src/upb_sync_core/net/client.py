"""PolicyClient: check → send → log. Redirects only step by step.

Every request is built, checked by `policy.check` and passed to the transport only as
`CheckedRequest`. The client keeps cookies only in
memory, per exact host; Y hosts never get cookies (policy §1.8). Every
sent and every rejected request results in exactly one log line (§1.10).
"""

import time
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from upb_sync_core.output import paul_chain
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister, SecretTooShort
from upb_sync_core.net import policy, rules
from upb_sync_core.net.response import Reply, ResponseTooLarge, ReplyWithheld, NetError, net_class
from upb_sync_core.net.context import Call, Context, Provenance, _Y3Redirect
from upb_sync_core.net.transport import Transport

__all__ = [
    "PolicyClient", "PolicyRejected", "NetError", "ResponseTooLarge", "ReplyWithheld", "Reply",
    "ChainEnded", "DestinationReadOnly", "DestinationRejected", "REDIRECT_STATUS",
]

DEFAULT_TIMEOUT = {"connect": 10.0, "read": 60.0, "write": 60.0, "pool": 10.0}
MAX_HOPS = 5
REDIRECT_STATUS = (301, 302, 303, 307, 308)
_METHODS = ("GET", "POST", "PUT", "HEAD", "DELETE", "PATCH", "OPTIONS")
_FINAL_DESTINATIONS = {r.id: (r.hosts[0], r.final_destination) for r in rules.RULES if r.final_destination}
_WITH_307 = {r.id for r in rules.RULES if r.redirect_307}
_REDIRECT_FINAL = {r.id for r in rules.RULES if r.redirect_final}
UNREACHABLE_AFTER = 3  # connect errors in a row after which a run sends nothing more to the host (D373)
_DELETION_PLACEHOLDER = "deleted"  # value PHP sends for setcookie(name, "") with an expiry in the past
# D520: observed in the redacted HAR paul_fresh_login_2026-11-10 (fixture paul/browser_headers.json)
PAUL_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:153.0) Gecko/20100101 Firefox/153.0",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-GB,en;q=0.9",
                # D552: the remaining navigation headers; Accept-Encoding only what httpx decodes (no br, no zstd)
                "Accept-Encoding": "gzip, deflate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
                "Upgrade-Insecure-Requests": "1"}


def _navigation(host: str, method: str, provenance: Provenance | None) -> dict:
    """D552: Sec-Fetch-Site/-User per step as in the capture: same-site for the jumps PAUL → paul-dsf (A1, A2) and
    paul-dsf → PAUL (C1), else same-origin; no Sec-Fetch-User for `refresh` and script navigations (C2, MLSSTART)."""
    came_from = provenance.rule if provenance is not None else None
    jump = (came_from == "A4" if host == rules.HOST_PAUL
            else (came_from is None and method == "GET") or came_from == "A1")
    head = {"Sec-Fetch-Site": "same-site" if jump else "same-origin"}
    if provenance is None or provenance.kind not in ("refresh", "js"):
        head["Sec-Fetch-User"] = "?1"
    return head


class PolicyRejected(Exception):
    """Request not sent. Carries only the error code and the rule ID."""

    def __init__(self, error: ErrorCode, rule: str | None) -> None:
        super().__init__(error.value)
        self.error = error
        self.rule = rule


@dataclass(frozen=True)
class ChainEnded:
    """The target is the final target of the rule (e.g. `/my/` for P2): not fetched, not an error."""

    rule: str


@dataclass(frozen=True)
class DestinationReadOnly:
    """Target only as data (P5 `url`), not fetched."""

    url: str


@dataclass(frozen=True)
class DestinationRejected:
    error: ErrorCode
    step: str | None = None


@dataclass(frozen=True, repr=False)
class _Y3ReplyProof:
    """Release facts of the client; mutable reply fields do not establish origin."""

    client: object
    call: Call
    binding: tuple
    headers: tuple[tuple[str, str], ...]


def _y3_binding(a):
    return (a.method, a.url, a.rule, a.chain, a.provenance, a.hop, a.status, a.head.get("location"))


def _timeout(timeout) -> dict:
    if timeout is None:
        return dict(DEFAULT_TIMEOUT)
    if isinstance(timeout, (int, float)):
        return {k: float(timeout) for k in DEFAULT_TIMEOUT}
    return {**DEFAULT_TIMEOUT, **timeout}


class PolicyClient:
    def __init__(self, context: Context, log: Log, register: SecretRegister, transport: Transport,
                 *, source: str | None = None) -> None:
        self._context = context
        self._log = log
        self._register = register
        self._transport = transport
        self._source = source
        self._cookies: dict[str, dict[str, str]] = {}
        self._y3_client = object()

    def _log_event(self, *, method: str, host: str | None, **fields) -> None:
        self._log.event(
            source=self._source,
            method=method if method in _METHODS else None,
            host=host if host and rules.host_known(host) else None,
            **fields,
        )

    def send(self, method: str, url: str, *, query=None, form=None, json=None, content=None,
               headers=None, range=None, course=None, provenance: Provenance | None = None, timeout=None,
               review: tuple[int, int] | None = None) -> Reply:
        method = method.upper()
        head = dict(headers or {})
        host = None
        sent = ()
        try:
            destination = httpx.URL(url)
            if query:
                destination = destination.copy_merge_params(query)
            host = destination.host
            if not rules.is_y_host(host):
                if any(k.lower() == "cookie" for k in head):  # Only the client sets cookies (§1.8)
                    self._log_event(method=method, host=host, level="warning",
                                        error=ErrorCode.HEADER_INADMISSIBLE)
                    raise PolicyRejected(ErrorCode.HEADER_INADMISSIBLE, None)
                if self._cookies.get(host):
                    head["Cookie"] = "; ".join(f"{n}={w}" for n, w in self._cookies[host].items())
                    sent = tuple(paul_chain.name_class(n) for n in self._cookies[host])
            if host in (rules.HOST_PAUL, rules.HOST_PAUL_DSF):  # D520: navigation headers as in the browser
                given = {k.lower() for k in head}  # a caller's header wins in any case (HTTP/2: lowercase names)
                defaults = {**PAUL_HEADERS, **_navigation(host, method, provenance)}
                head = {**{k: v for k, v in defaults.items() if k.lower() not in given}, **head}
                if host == rules.HOST_PAUL and "referer" not in given:  # Referer as under PAUL's strict-origin:
                    came_from = rules.HOST_PAUL_DSF if provenance is not None and provenance.rule == "A4" else host
                    head["Referer"] = f"https://{came_from}/"  # C1 from paul-dsf, all else PAUL
            if range is not None:
                start, finish = range
                head["Range"] = f"bytes={start}-{'' if finish is None else finish}"
            request = httpx.Request(method, destination, data=form, json=json, content=content, headers=head,
                                    extensions={"timeout": _timeout(timeout)})
        except (httpx.InvalidURL, ValueError, TypeError):
            self._log_event(method=method, host=host, level="warning", error=ErrorCode.POLICY_URL)
            raise PolicyRejected(ErrorCode.POLICY_URL, None) from None

        call = self._context.current_call
        redirect = self._context._y3_redirect
        result = policy.check(request, self._context, course=course, provenance=provenance, input_url=url,
                                review=review, _client=self._y3_client)
        if isinstance(result, policy.Rejected):
            self._log_event(method=method, host=host, level="warning", rule=result.rule,
                                error=result.error)
            raise PolicyRejected(result.error, result.rule)

        rule = result.rule
        if self._context.connect_errors[host] >= UNREACHABLE_AFTER:  # D373: the host is unreachable in this run
            self._net_diagnosis("net_skipped", "host_unreachable", course)
            raise NetError("net")
        self._context.record(rule.id, course)  # before sending: counts even on timeout (N-18)
        if result.a4_destination is not None:
            self._context.bind_a4(result.a4_destination)
        if result.a2_return is not None:
            self._context.bind_a2_return(result.a2_return)
        begin = time.monotonic()
        kind = None
        try:
            response = self._transport.send(result.request)
        except httpx.TimeoutException as exc:
            kind = "timeout"
            klass = net_class(exc)
        except httpx.TransportError as exc:
            kind = "net"
            klass = net_class(exc)
        duration_ms = int((time.monotonic() - begin) * 1000)
        if kind is None:
            self._context.connect_errors.pop(host, None)
        self._context.record_request(self._source, failed=kind is not None or response.status_code == 429
                                     or response.status_code >= 500)
        if kind is not None:  # outside the except block: no __context__ with a URL
            if klass == "connect_error":
                self._context.connect_errors[host] += 1
            self._net_diagnosis("net_head", klass, course)
            self._log_event(method=method, host=host, level="error", rule=rule.id, duration_ms=duration_ms,
                                error=ErrorCode.NET_TIMEOUT if kind == "timeout" else ErrorCode.NET_ERROR)
            raise NetError(kind)

        if not self._take_over_cookies(host, response):
            # A cookie value below 4 bytes cannot be recognized as a secret: do not release the reply, abort the run
            response.close()
            self._context.abort(ErrorCode.SECRET_TOO_SHORT)
            self._log_event(method=method, host=host, level="error", rule=rule.id,
                                status=response.status_code, duration_ms=duration_ms, error=ErrorCode.SECRET_TOO_SHORT)
            raise ReplyWithheld(ErrorCode.SECRET_TOO_SHORT)
        self._log_event(method=method, host=host, rule=rule.id, status=response.status_code,
                            duration_ms=duration_ms)
        facts = paul_chain.ReplyFacts(  # D550: names, flags and the connection object only, never a value
            set_cookies=paul_chain.set_cookie_facts(response.headers.get_list("set-cookie")),
            stored=tuple(paul_chain.name_class(n) for n in self._cookies.get(host, {})), sent=sent,
            http=paul_chain.http_class(response.extensions.get("http_version")),
            stream=response.extensions.get("network_stream"))
        reply = Reply(response, method=method, url=str(request.url), rule=rule.id,
                       chain=provenance.chain if provenance is not None else rule.id, provenance=provenance,
                       destination_read_only=rule.destination_read_only,
                       diagnosis=lambda klass: self._net_diagnosis("net_body", klass, course),
                       _y3=rule.id == "Y3",
                       _on_close=self._close_y3_proof if rule.id == "Y3" else None, facts=facts)
        if (rule.id == "Y3" and call is not None and call == self._context.current_call
                and (course is None or course == call.course) and (provenance is None or redirect is not None)):
            headers = tuple((n, v) for n, v in request.headers.items() if n in ("range", "accept-encoding"))
            self._context._y3_replies[reply] = _Y3ReplyProof(
                self._y3_client, call, _y3_binding(reply), headers)
        return reply

    def _net_diagnosis(self, step, klass, course):
        # No request fields: the request was already logged exactly once.
        self._log.event(source=self._source, step=step, comparison=klass,
                           ids=[course] if type(course) is int and course >= 0 else [])

    def _take_over_cookies(self, host: str, response: httpx.Response) -> bool:
        """Registers and stores cookies; False if a value is too short to be recognized (nothing stored)."""
        new_items = []
        for line in response.headers.get_list("set-cookie"):
            pair, _, attribute = line.partition(";")
            name, sep, val = pair.strip().partition("=")
            if not sep or not name:
                continue
            deleted = any(a.strip().lower() in ("max-age=0", "max-age=-1") for a in attribute.split(";"))
            # D371: PHP's placeholder of a deleting cookie (Moodle drops `MOODLEID1_` at every login) is no secret
            if not (deleted and val == _DELETION_PLACEHOLDER):
                try:
                    self._register.remember(val)
                except SecretTooShort:
                    return False
            new_items.append((name, val, attribute, deleted))
        for name, val, attribute, deleted in new_items:
            if rules.is_y_host(host):
                continue  # Policy §1.8: Y hosts get no cookies, so do not store any either
            jar = self._cookies.setdefault(host, {})
            if deleted or not val:
                jar.pop(name, None)
            else:
                jar[name] = val
        return True

    # Redirects, policy §1.6

    def redirect(self, reply: Reply, *, course=None):
        if reply._y3 or reply.rule == "Y3":
            return self._sequence_y3(reply, course=course)
        location = reply.head.get("location")
        if reply.rule in _REDIRECT_FINAL:  # the redirect is the result (P12, D141): no request, no target check
            return self._rejected(ErrorCode.REDIRECT_DESTINATION_REJECTED, reply.rule)
        if reply.status not in REDIRECT_STATUS or not location:
            return self._rejected(ErrorCode.REDIRECT_DESTINATION_REJECTED, reply.rule)
        if reply.status in (307, 308) and reply.method != "GET" and reply.rule not in _WITH_307:
            return self._rejected(ErrorCode.REDIRECT_DESTINATION_REJECTED, reply.rule)
        return self._sequence(reply, urljoin(reply.url, location), "location", course)

    def destination(self, url: str, *, kind: str, from_: Reply, course=None):
        """PAUL `refresh` headers and JS redirects: a new, fully checked GET."""
        if kind not in ("refresh", "js"):
            raise ValueError("art muss refresh oder js sein")
        if from_._y3 or from_.rule == "Y3":
            return self._y3_rejected(ErrorCode.ORIGIN_MISSING, "youtube_redirect_origin")
        if from_.rule in _REDIRECT_FINAL:
            return self._rejected(ErrorCode.REDIRECT_DESTINATION_REJECTED, from_.rule)
        return self._sequence(from_, urljoin(from_.url, url), kind, course)

    def _y3_diagnosis(self, step):
        call = self._context.current_call
        self._log.event(source=self._source, step=step, ids=[call.course] if call else [])

    def _close_y3_proof(self, reply):
        self._context._y3_replies.pop(reply, None)
        n = self._context._y3_redirect
        if n is not None and n.source is reply:
            self._context._y3_redirect = None

    def _y3_rejected(self, error, step):
        self._y3_diagnosis(step)
        self._rejected(error, "Y3")
        return DestinationRejected(error, step)

    def _sequence_y3(self, from_, *, course):
        proof = self._context._y3_replies.get(from_)
        if proof is not None and proof.client is self._y3_client:
            self._context._y3_replies.pop(from_)
        if (proof is None or proof.client is not self._y3_client or from_.closed
                or proof.call != self._context.current_call
                or (course is not None and course != proof.call.course)
                or proof.binding != _y3_binding(from_)):
            return self._y3_rejected(ErrorCode.ORIGIN_MISSING, "youtube_redirect_origin")
        _, url, _, _, _, previous_hop, status, location = proof.binding
        if status not in REDIRECT_STATUS or not location:
            return self._y3_rejected(ErrorCode.REDIRECT_DESTINATION_REJECTED, "youtube_redirect_location")
        hop = previous_hop + 1
        if hop > MAX_HOPS:
            return self._y3_rejected(ErrorCode.REDIRECT_LIMIT, "youtube_redirect_limit")
        destination = None
        try:
            unparsed = urljoin(url, location)
            destination = str(httpx.URL(unparsed))
        except (ValueError, httpx.InvalidURL):
            pass
        if destination is None:
            return self._y3_rejected(ErrorCode.REDIRECT_DESTINATION_REJECTED, "youtube_redirect_location")
        provenance = Provenance("Y3", "location", "Y3", hop)
        self._context._y3_redirect = _Y3Redirect(
            self._y3_client, proof.call, from_, destination, provenance, proof.headers)
        rejected = False
        try:
            reply = self.send("GET", unparsed, course=proof.call.course,
                                  headers={n.title(): v for n, v in proof.headers}, provenance=provenance)
        except PolicyRejected:
            rejected = True
        finally:
            self._context._y3_redirect = None
        if rejected:
            self._y3_diagnosis("youtube_redirect_destination")
            return DestinationRejected(ErrorCode.REDIRECT_DESTINATION_REJECTED, "youtube_redirect_destination")
        self._y3_diagnosis("youtube_redirect")
        return reply

    def _sequence(self, from_: Reply, destination: str, kind: str, course):
        hop = from_.hop + 1
        if hop > MAX_HOPS:
            return self._rejected(ErrorCode.REDIRECT_LIMIT, from_.rule)
        if from_.chain in _FINAL_DESTINATIONS and self._is_final_destination(destination, *_FINAL_DESTINATIONS[from_.chain]):
            self._log_event(method="GET", host=None, rule=from_.chain, step="chain_ended")
            return ChainEnded(from_.chain)
        if from_.destination_read_only:
            self._log_event(method="GET", host=None, rule=from_.rule, step="destination_read_only")
            return DestinationReadOnly(destination)
        try:
            return self.send("GET", destination, course=course,
                               provenance=Provenance(rule=from_.rule, kind=kind, chain=from_.chain, hop=hop))
        except PolicyRejected:
            return DestinationRejected(ErrorCode.REDIRECT_DESTINATION_REJECTED)

    @staticmethod
    def _is_final_destination(destination: str, host: str, path: str) -> bool:
        try:
            u = httpx.URL(destination)
        except httpx.InvalidURL:
            return False
        return u.scheme == "https" and u.host == host and u.path == path and not u.query and u.port is None

    def _rejected(self, error: ErrorCode, rule: str | None) -> DestinationRejected:
        self._log_event(method="GET", host=None, level="warning", rule=rule, error=error)
        return DestinationRejected(error)

    def close(self) -> None:
        for a, n in list(self._context._y3_replies.items()):
            if n.client is self._y3_client:
                self._context._y3_replies.pop(a, None)
        n = self._context._y3_redirect
        if n is not None and n.client is self._y3_client:
            self._context._y3_redirect = None
        self._transport.close()


# request-policy.md §2.7 (D108): the calendar client. Its own class with its own rule set; it shares the
# transport and the reply reader with the PolicyClient, never a rule.

DAV_HOST = "dav"  # the log names the DAV host only by this fixed value, never by DAV_SERVER (D114)
DAV_USER_AGENT = "upb-sync-calendar-sync"
DAV_MAX_MULTISTATUS = 8 * 1024 * 1024
DAV_MAX_OTHER = 64 * 1024


@dataclass(frozen=True)
class DavReply:
    status: int
    headers: httpx.Headers
    body: bytes
    path: str  # after same-origin K1 redirects


class DavClient:
    def __init__(self, rules_: rules.DavRules, log: Log, transport: Transport, authorization: str,
                 *, timeout=None) -> None:
        self._rules = rules_
        self._log = log
        self._transport = transport
        self._authorization = authorization
        self._timeout = _timeout(timeout)

    @property
    def origin(self) -> str:
        r = self._rules
        return f"https://{r.host}" + ("" if r.port == 443 else f":{r.port}")

    def send(self, method: str, path: str, *, depth: str | None = None, body: bytes = b"",
             headers: dict | None = None) -> DavReply:
        hop = 0
        while True:
            reply, rule = self._send_once(method, path, depth, body, headers or {})
            location = reply.headers.get("location")
            if reply.status not in REDIRECT_STATUS:
                return reply
            if rule != "K1" or not location:  # K2–K5 never follow (request-policy §1.6, §2.7)
                self._log_dav(method, level="warning", rule=rule, error=ErrorCode.REDIRECT_DESTINATION_REJECTED)
                raise PolicyRejected(ErrorCode.REDIRECT_DESTINATION_REJECTED, rule)
            hop += 1
            if hop > MAX_HOPS:
                self._log_dav(method, level="warning", rule=rule, error=ErrorCode.REDIRECT_LIMIT)
                raise PolicyRejected(ErrorCode.REDIRECT_LIMIT, rule)
            try:
                target = httpx.URL(urljoin(self.origin + path, location))
            except (httpx.InvalidURL, ValueError):
                target = None
            if (target is None or target.scheme != "https" or target.host != self._rules.host
                    or (target.port or 443) != self._rules.port or target.query or target.userinfo):
                self._log_dav(method, level="warning", rule=rule, error=ErrorCode.REDIRECT_DESTINATION_REJECTED)
                raise PolicyRejected(ErrorCode.REDIRECT_DESTINATION_REJECTED, rule)
            path = target.raw_path.decode("ascii")
            self._rules.learn_k1(path)  # same method, body and Depth (RFC 6764)

    def _send_once(self, method, path, depth, body, extra) -> tuple[DavReply, str]:
        head = {"Authorization": self._authorization, "Accept-Encoding": "identity", "User-Agent": DAV_USER_AGENT}
        if depth is not None:
            head["Depth"] = depth
        head.update(extra)
        try:
            request = httpx.Request(method, self.origin + path, content=body, headers=head,
                                    extensions={"timeout": dict(self._timeout)})
        except (httpx.InvalidURL, ValueError, TypeError):
            self._log_dav(method, level="warning", error=ErrorCode.POLICY_URL)
            raise PolicyRejected(ErrorCode.POLICY_URL, None) from None
        if request.url.raw_path != path.encode("ascii", "replace") or request.url.fragment:
            # the URL parser changed the path (`..`, `.`, IDN, spaces): reject when in doubt (policy §1.3)
            self._log_dav(method, level="warning", error=ErrorCode.POLICY_URL)
            raise PolicyRejected(ErrorCode.POLICY_URL, None)
        result = policy.check_dav(request, self._rules)
        if isinstance(result, policy.Rejected):
            self._log_dav(method, level="warning", rule=result.rule, error=result.error)
            raise PolicyRejected(result.error, result.rule)
        rule = result.rule.id
        begin = time.monotonic()
        kind = None
        try:
            response = self._transport.send(result.request)
        except httpx.TimeoutException:
            kind = "timeout"
        except httpx.TransportError:
            kind = "net"
        if kind is not None:  # outside the except block: no __context__ with a URL
            self._log_dav(method, level="error", rule=rule, duration_ms=int((time.monotonic() - begin) * 1000),
                          error=ErrorCode.NET_TIMEOUT if kind == "timeout" else ErrorCode.NET_ERROR)
            raise NetError(kind)
        reply = Reply(response, method=method, url=self.origin + path, rule=rule, chain=rule, provenance=None)
        limit = DAV_MAX_MULTISTATUS if response.status_code == 207 else DAV_MAX_OTHER
        try:
            content = reply.content(limit)
        except ResponseTooLarge:
            self._log_dav(method, level="error", rule=rule, status=response.status_code,
                          duration_ms=int((time.monotonic() - begin) * 1000), error=ErrorCode.RESPONSE_TOO_LARGE)
            raise
        except NetError as error:
            self._log_dav(method, level="error", rule=rule, status=response.status_code,
                          error=ErrorCode.NET_TIMEOUT if error.kind == "timeout" else ErrorCode.NET_ERROR)
            raise
        finally:
            reply.close()
        self._log_dav(method, rule=rule, status=response.status_code,
                      duration_ms=int((time.monotonic() - begin) * 1000), bytes=len(content))
        return DavReply(response.status_code, reply.head, content, path), rule  # Reply.head drops Set-Cookie

    def _log_dav(self, method, **fields) -> None:
        self._log.event(method=method if method in rules.DAV_METHODS.values() else None, host=DAV_HOST, **fields)

    def close(self) -> None:
        self._transport.close()
