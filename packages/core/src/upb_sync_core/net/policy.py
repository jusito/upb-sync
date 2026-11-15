"""Check of every request against request-policy.md; the default is reject.

The check covers the fully built `httpx.Request` (URL bytes, headers, body),
not the inputs. Only this file creates `CheckedRequest`; only that is accepted by
`transport.py`. Its fingerprint ensures that nothing was changed on the
request afterwards.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from urllib.parse import unquote, unquote_plus, urlsplit

import httpx

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net import rules as R
from upb_sync_core.net.context import Context, Role, Provenance, normalize

_PATH_CHARS = re.compile(r"(?:[A-Za-z0-9._~/-]|%[0-9A-Fa-f]{2})*")
_PAUL_EXTRA = re.compile(r"-A[0-9]{2}\.[0-9]{2}\.[0-9]{4}|-AN|-AP|-N[0-9]{1,15}")
_RANGE = re.compile(r"bytes=[0-9]{1,18}-(?:[0-9]{1,18})?")
_HEADER_DEFAULT = frozenset(("host", "accept", "accept-encoding", "connection", "user-agent", "content-length", "content-type", "cookie"))
# D520: on PAUL hosts also the browser's Accept-Language and Referer, the latter only as an origin (strict-origin)
_HEADER_PAUL = frozenset(("accept-language", "referer", *("sec-fetch-dest", "sec-fetch-mode", "sec-fetch-site",
                                                          "sec-fetch-user", "upgrade-insecure-requests")))
# D552: the remaining navigation headers only with the values the browser sent to the PAUL hosts
_NAVIGATION_PAUL = {"sec-fetch-dest": ("document",), "sec-fetch-mode": ("navigate",),
                    "sec-fetch-site": ("same-origin", "same-site"), "sec-fetch-user": ("?1",),
                    "upgrade-insecure-requests": ("1",)}
_HOSTS_PAUL = frozenset((R.HOST_PAUL, R.HOST_PAUL_DSF))
_REFERER_PAUL = tuple(f"https://{h}/" for h in sorted(_HOSTS_PAUL))
_Y_REGISTRATION = ("cookie", "authorization", "password", "sapisid", "oauth")
_MAX_BATCH = 50

# Levels to choose the most meaningful rejection when a rule has several variants
_PATH, _HEADER, _FORBIDDEN, _NAMES, _SCHEMA, _JSON, _CONDITION = range(1, 8)


@dataclass(frozen=True)
class Rejected:
    rule: str | None
    error: ErrorCode


_SEAL = object()


def _fingerprint(request: httpx.Request) -> bytes:
    h = hashlib.sha256()
    for part in (request.method.encode(), str(request.url).encode(), repr(request.headers.raw).encode(), request.content):
        h.update(len(part).to_bytes(8, "big"))
        h.update(part)
    return h.digest()


class CheckedRequest:
    """Sealed, checked request. Only `policy.check` creates it."""

    __slots__ = ("_request", "_imprint", "rule", "course")

    def __init__(self, seal, request, rule: str | None = None, course: int | None = None):
        if seal is not _SEAL or not isinstance(request, httpx.Request):
            raise TypeError("CheckedRequest is created only by the policy check")
        self._request = request
        self._imprint = _fingerprint(request)
        self.rule = rule
        self.course = course

    def request(self) -> httpx.Request:
        if _fingerprint(self._request) != self._imprint:
            raise TypeError("request changed after the check")
        return self._request

    @property
    def host(self) -> str:
        return self._request.url.host


@dataclass(frozen=True)
class Allowed:
    rule: R.Rule
    request: CheckedRequest
    a4_destination: str | None = None  # for A3: the only allowed A4 target, bound by the client when sending
    a2_return: str | None = None  # for A2: the only allowed A3 query ReturnUrl, bound by the client when sending (D554)


class _Storage(Exception):
    def __init__(self, error: ErrorCode, severity: int = 0):
        self.error = error
        self.severity = severity


def _parameter(unparsed: bytes, severity: int) -> list[tuple[str, str | None]]:
    if not unparsed:
        return []
    pairs = []
    try:
        for part in unparsed.split(b"&"):
            if not part:
                raise _Storage(ErrorCode.PARAMETER_VALUE, severity)
            name, sep, val = part.partition(b"=")
            pairs.append((
                unquote_plus(name.decode("ascii"), errors="strict"),
                unquote_plus(val.decode("ascii"), errors="strict") if sep else None,
            ))
    except UnicodeError:
        raise _Storage(ErrorCode.PARAMETER_VALUE, severity)
    return pairs


def _without_duplicate_key(pairs):
    object = {}
    for entry_key, val in pairs:
        if entry_key in object:
            raise ValueError("duplicate key")
        object[entry_key] = val
    return object


def _no_constant(name):
    raise ValueError("NaN/Infinity")


def _json_strict(body: bytes):
    """JSON as the server reads it, without ambiguity: no duplicate keys, no NaN/Infinity."""
    return json.loads(body.decode("utf-8"), object_pairs_hook=_without_duplicate_key,
                      parse_constant=_no_constant)


def _json_key(payload):
    if isinstance(payload, dict):
        for k, v in payload.items():
            yield str(k)
            yield from _json_key(v)
    elif isinstance(payload, list):
        for v in payload:
            yield from _json_key(v)


def _prgname(request: httpx.Request, path: str | None, query_raw: bytes) -> str | None:
    if request.url.host != R.HOST_PAUL or path != "/scripts/mgrqispi.dll":
        return None
    try:
        source = request.content if request.method == "POST" else query_raw
        values = [w for n, w in _parameter(source, 0) if n == "PRGNAME"]
    except (_Storage, httpx.RequestNotRead):
        return None
    return values[0] if len(values) == 1 else None


def check(
    request: httpx.Request,
    context: Context,
    *,
    course: int | None = None,
    provenance: Provenance | None = None,
    input_url: str | None = None,
    review: tuple[int, int] | None = None,
    _client=None,
) -> Allowed | Rejected:
    y3_attempt = context._y3_redirect is not None
    try:
        request.content
    except httpx.RequestNotRead:  # Stream: bytes cannot be checked before sending
        context._y3_redirect = None
        return Rejected(None, ErrorCode.BODY_INVALID)
    y3_redirect = context._consume_y3_redirect(_client, request, course, provenance)
    url = request.url
    host = url.host
    path_raw, _, query_raw = url.raw_path.partition(b"?")
    try:
        path = path_raw.decode("ascii")
    except UnicodeDecodeError:
        path = None
    prg = _prgname(request, path, query_raw)
    candidates = [
        r for r in R.RULES
        if path is not None and r.matches_host(host) and r.matches_path(path)
        and (r.prgname is None or prg in r.prgname)
        and (not r.path_any or r.method == request.method)
    ]
    candidate = candidates[0].id if candidates else None
    try:
        if context.aborted is not None:
            raise _Storage(ErrorCode.RUN_HALTED)
        _check_url(url, input_url)
        _check_path(path)
        if not candidates:
            raise _Storage(_without_rule(path, prg))
        # Direct origin must not replace a damaged redirect proof.
        if (y3_attempt or (provenance is not None and provenance.rule == "Y3")) and (candidate != "Y3" or not y3_redirect):
            raise _Storage(ErrorCode.ORIGIN_MISSING)
        for r in candidates:
            if r.blocked is not None:
                raise _Storage(r.blocked)
        matching = [r for r in candidates if r.method == request.method]
        if request.method not in ("GET", "POST") or not matching:
            raise _Storage(ErrorCode.POLICY_METHOD)
    except _Storage as a:
        return Rejected(candidate, a.error)
    rejections = []
    for r in matching:
        try:
            values = _check_rule(r, request, context, course, provenance, path, query_raw, y3_redirect, review)
        except _Storage as a:
            rejections.append((a.severity, r.id, a.error))
            continue
        a4_destination = f"https://{R.HOST_PAUL_DSF}{values[r.binds_a4]}" if r.binds_a4 else None
        a2_return = values[r.binds_return] if r.binds_return else None
        return Allowed(r, CheckedRequest(_SEAL, request, r.id, course), a4_destination, a2_return)
    severity = max(s for s, _, _ in rejections)
    _, rule_id, error = next(a for a in rejections if a[0] == severity)
    return Rejected(rule_id, error)


def _without_rule(path: str, prg: str | None) -> ErrorCode:
    if path in R.FORBIDDEN_PATHS or path.startswith(R.FORBIDDEN_PATH_PREFIXES) or prg in R.FORBIDDEN_PRGNAMES:
        return ErrorCode.POLICY_FORBIDDEN
    if "%" in path:
        return ErrorCode.POLICY_PATH
    return ErrorCode.POLICY_NO_RULE


def _check_url(url: httpx.URL, input_url: str | None) -> None:
    """Policy §1.1. If the URL parser changes the input (capitalization, `..`, IDN, spaces), reject
    when in doubt. A written-out `:443` is equivalent and is treated like the form without a port."""
    if input_url is not None:
        try:
            netloc = urlsplit(input_url).netloc
            expected = input_url
            if netloc.endswith(":443"):
                expected = input_url.replace("//" + netloc, "//" + netloc.removesuffix(":443"), 1)
            if str(httpx.URL(input_url)) != expected:
                raise _Storage(ErrorCode.POLICY_URL)
        except (httpx.InvalidURL, ValueError):
            raise _Storage(ErrorCode.POLICY_URL)
    if url.scheme != "https":
        raise _Storage(ErrorCode.POLICY_SCHEMA)
    if url.port not in (None, 443):
        raise _Storage(ErrorCode.POLICY_PORT)
    if url.userinfo:  # a fragment is never sent and is therefore allowed
        raise _Storage(ErrorCode.POLICY_URL)
    if not R.host_known(url.host):
        raise _Storage(ErrorCode.POLICY_HOST)


def _check_path(path: str | None) -> None:
    """Policy §1.3: no `..`, no `//`, only unreserved characters and percent encoding."""
    if path is None or not path.startswith("/") or not _PATH_CHARS.fullmatch(path) or "//" in path:
        raise _Storage(ErrorCode.POLICY_PATH)
    for segment in path.split("/")[1:]:
        try:
            decoded = unquote(segment, errors="strict")
        except UnicodeError:
            raise _Storage(ErrorCode.POLICY_PATH)
        if segment in (".", "..") or decoded in (".", "..") or any(z in decoded for z in "/\\") \
                or any(ord(z) < 0x20 or ord(z) == 0x7F for z in decoded):
            raise _Storage(ErrorCode.POLICY_PATH)


def _check_rule(r: R.Rule, request, context: Context, course, provenance, path: str, query_raw: bytes,
                  y3_redirect=False, review=None) -> None:
    # Path details of the rule
    if any(path.startswith(a) or path == a.rstrip("/") for a in r.path_exempt):
        raise _Storage(ErrorCode.POLICY_PATH, _PATH)
    if "%" in path and not r.percent_in_path:
        raise _Storage(ErrorCode.POLICY_PATH, _PATH)
    match = r.matches_path(path)
    if r.path_check is not None and not r.path_check(match):
        raise _Storage(ErrorCode.POLICY_PATH, _PATH)
    _check_header(r, request)

    # Parameters (§1.4, §1.5, §1.11)
    query = _parameter(query_raw, _NAMES)
    form, payload = [], None
    body = request.content
    if r.body_kind is None:
        if body:
            raise _Storage(ErrorCode.BODY_INVALID, _HEADER)
    elif r.body_kind == "form":
        form = _parameter(body, _NAMES)
    else:
        try:
            payload = _json_strict(body)
        except (ValueError, UnicodeError):
            raise _Storage(ErrorCode.BODY_INVALID, _HEADER)
    names_q = [n for n, _ in query]
    names_b = [n for n, _ in form] + (list(_json_key(payload)) if payload is not None else [])
    if any(n.lower() == "lang" for n in names_q + names_b):
        raise _Storage(ErrorCode.LANG_INADMISSIBLE, _FORBIDDEN)
    if ("sesskey" in names_q and r.id != "P11") or ("sesskey" in names_b and r.id != "P9"):
        raise _Storage(ErrorCode.SESSKEY_INADMISSIBLE, _FORBIDDEN)
    if not r.id.startswith("Y"):  # Policy §2.6: rule 4 does not apply to Y1–Y3
        for names in ([n for n, _ in query], [n for n, _ in form]):
            if len(names) != len(set(names)):
                raise _Storage(ErrorCode.PARAMETER_DUPLICATE, _NAMES)
        if set(n for n, _ in query) & set(n for n, _ in form) - set(r.query_and_body):
            raise _Storage(ErrorCode.PARAMETER_CONFLICT, _NAMES)
        if r.query is not None:
            _check_schema(r.query, query, r.query_names_pattern)
        if r.body is not None:
            _check_schema(r.body, form, None)
        if any(dict(query).get(n) != dict(form).get(n) for n in r.query_and_body):  # D554: A3, both and equal
            raise _Storage(ErrorCode.PARAMETER_VALUE, _SCHEMA)
    values = dict(query + form)
    for a, b in r.equal:
        if values.get(a) != values.get(b):
            raise _Storage(ErrorCode.PARAMETER_VALUE, _SCHEMA)

    # JSON (§1.7 Batches, Y2)
    if r.json == "p11":
        _check_batch(payload, values.get("info"), context, course)
    elif r.json == "y2":
        if not isinstance(payload, dict) or any(s in k.lower() for k in _json_key(payload) for s in _Y_REGISTRATION):
            raise _Storage(ErrorCode.BODY_INVALID, _JSON)

    for condition in r.conditions:
        _check_condition(condition, r, request, context, course, provenance, values, payload, y3_redirect,
                         review, match)
    return values


def _check_header(r: R.Rule, request: httpx.Request) -> None:
    """Policy §1.8: never cookies to Y, never `Authorization`; `Range` only where the rule allows it."""
    names = {k.lower() for k in request.headers.keys()}
    if request.headers.get_list("host") != [request.url.host]:  # Host only from the URL
        raise _Storage(ErrorCode.HEADER_INADMISSIBLE, _HEADER)
    if any("authorization" in n for n in names):
        raise _Storage(ErrorCode.HEADER_INADMISSIBLE, _HEADER)
    if R.is_y_host(request.url.host):
        if any("cookie" in n for n in names):
            raise _Storage(ErrorCode.HEADER_INADMISSIBLE, _HEADER)
    elif names - _HEADER_DEFAULT - ({"range"} if r.range else set()) - (_HEADER_PAUL if set(r.hosts) <= _HOSTS_PAUL else set()):
        raise _Storage(ErrorCode.HEADER_INADMISSIBLE, _HEADER)
    elif request.headers.get_list("referer") not in ([], *([o] for o in _REFERER_PAUL)):
        raise _Storage(ErrorCode.HEADER_INADMISSIBLE, _HEADER)
    elif any(request.headers.get_list(n) not in ([], *([v] for v in allowed)) for n, allowed in _NAVIGATION_PAUL.items()):
        raise _Storage(ErrorCode.HEADER_INADMISSIBLE, _HEADER)
    if "range" in names and (not r.range or not _RANGE.fullmatch(request.headers["range"])):
        raise _Storage(ErrorCode.HEADER_INADMISSIBLE, _HEADER)
    kind = request.headers.get("content-type", "")
    if r.body_kind == "form" and kind != "application/x-www-form-urlencoded":
        raise _Storage(ErrorCode.BODY_INVALID, _HEADER)
    if r.body_kind == "json" and kind.split(";")[0].strip() != "application/json":
        raise _Storage(ErrorCode.BODY_INVALID, _HEADER)


def _check_schema(schema, pairs, names_pattern: str | None) -> None:
    for name, _ in pairs:
        if name not in schema and not (names_pattern and re.fullmatch(names_pattern, name)):
            raise _Storage(ErrorCode.PARAMETER_UNKNOWN, _SCHEMA)
    present = dict(pairs)
    for name, param in schema.items():
        if param.required and name not in present:
            raise _Storage(ErrorCode.PARAMETER_MISSING, _SCHEMA)
    for name, val in pairs:
        if name in schema and not schema[name].type.matches("" if val is None else val):
            raise _Storage(ErrorCode.PARAMETER_VALUE, _SCHEMA)


def _check_batch(payload, info, context: Context, course) -> None:
    """Policy §1.7: each element on its own; one inadmissible element → send nothing."""
    invalid = _Storage(ErrorCode.BATCH_INVALID, _JSON)
    if not isinstance(payload, list) or not 0 < len(payload) <= _MAX_BATCH:
        raise invalid
    names = []
    for element in payload:
        if not isinstance(element, dict) or set(element) != {"index", "methodname", "args"}:
            raise invalid
        function = R.P11_FUNCTIONS.get(element["methodname"]) if isinstance(element["methodname"], str) else None
        args = element["args"]
        if function is None or not isinstance(args, dict) or type(element["index"]) is not int:
            raise invalid
        if set(args) - set(function.args):
            raise invalid
        for name, (checker, required) in function.args.items():
            if name in args:
                if not checker(args[name]):
                    raise invalid
            elif required:
                raise invalid
        names.append(element["methodname"])
    if sorted(e["index"] for e in payload) != list(range(len(payload))):
        raise invalid
    if info != ",".join(names):
        raise invalid
    for element in payload:  # Policy §1.12: role for course-bound functions
        function = R.P11_FUNCTIONS[element["methodname"]]
        if function.module_from is not None:  # only known modules of this course and type
            course_arg, listing, types = function.module_from
            course_id = element["args"][course_arg]
            if not all(context.course_of_cm(e["id"]) == course_id and context.type_of_cm(e["id"]) in types
                       for e in element["args"][listing]):
                raise _Storage(ErrorCode.COURSE_ATTRIBUTION, _CONDITION)
        if function.before_role:
            continue
        if function.course_arg is not None:
            course_id = element["args"][function.course_arg]
            if course_id != R.SITEID and context.role(course_id) is not Role.STUDENT:
                raise _Storage(ErrorCode.ROLE_MISSING, _CONDITION)
        if function.course_from_call:
            if course is None:
                raise _Storage(ErrorCode.COURSE_ATTRIBUTION, _CONDITION)
            if context.role(course) is not Role.STUDENT:
                raise _Storage(ErrorCode.ROLE_MISSING, _CONDITION)


def _whole(val) -> int | None:
    return int(val) if isinstance(val, str) and val.isdigit() else None


def _check_condition(b, r: R.Rule, request, context: Context, course, provenance, values: dict, payload,
                       y3_redirect=False, review=None, match=None) -> None:
    def no(error: ErrorCode):
        raise _Storage(error, _CONDITION)

    match b:
        case R.OnlyRedirectFrom(rules=sources):
            if provenance is None or provenance.rule not in sources:
                no(ErrorCode.ONLY_AS_REDIRECT)
        case R.CourseId(param=param):
            if course is None or _whole(values.get(param)) != course:
                no(ErrorCode.COURSE_ATTRIBUTION)
        case R.CourseCm(param=param, module=module):
            cmid = _whole(values.get(param))
            if course is None or cmid is None or context.course_of_cm(cmid) != course:
                no(ErrorCode.COURSE_ATTRIBUTION)
            if module is not None and context.type_of_cm(cmid) != module:
                no(ErrorCode.COURSE_ATTRIBUTION)
        case R.CourseSection(param=param):
            section = _whole(values.get(param))
            if course is None or section is None or context.course_of_section(section) != course:
                no(ErrorCode.COURSE_ATTRIBUTION)
        case R.RoleStudent():
            if course is None:
                no(ErrorCode.COURSE_ATTRIBUTION)
            if context.role(course) is not Role.STUDENT:
                no(ErrorCode.ROLE_MISSING)
        case R.OnceBeforeRole():
            role = context.role(course)
            if not (role is Role.STUDENT or (role is None and context.count_sent(r.id, course) == 0)):
                no(ErrorCode.ROLE_MISSING)
        case R.A1Fulfilled(param=param):
            cmid = _whole(values.get(param))
            if cmid is None or not context.a1_fulfilled(cmid):
                no(ErrorCode.A1_MISSING)
        case R.FromAttempts(attempt=attempt, cmid=cmid):
            if not context.attempt_known(course, _whole(values.get(cmid)), _whole(values.get(attempt))):
                no(ErrorCode.ORIGIN_MISSING)
        case R.PreferenceOk():
            if not context.preference_ok:
                no(ErrorCode.FORUM_PREFERENCE)
        case R.BoundA4Destination():
            if context.a4_destination is None or normalize(str(request.url)) != context.a4_destination:
                no(ErrorCode.ORIGIN_MISSING)
        case R.BoundReturnUrl():
            if context.a2_return is None or values.get("ReturnUrl") != context.a2_return:
                no(ErrorCode.ORIGIN_MISSING)
        case R.AtMostOnce():
            if context.count_sent(r.id) > 0:
                no(ErrorCode.LOGIN_LIMIT)
        case R.YtDlpCall():
            call = context.current_call
            if call is None:
                no(ErrorCode.YTDLP_CALL_MISSING)
            video = None
            if r.id == "Y1" and request.url.path == "/watch":
                v = [w for n, w in _parameter(request.url.query, _CONDITION) if n == "v"]
                video = v[0] if len(v) == 1 else ""
            elif r.id == "Y1" and request.url.host == "youtu.be":
                video = request.url.path.removeprefix("/")
            elif r.id == "Y2":
                video = payload.get("videoId")
            if video is not None and video != call.video:
                no(ErrorCode.YTDLP_CALL_MISSING)
        case R.FromOrigin(rules=sources, course_bound=course_bound, ytdlp=ytdlp):
            if r.id == "Y3" and y3_redirect:
                return
            call = context.current_call
            if not any(
                h.rule in (R.ALLOWED_REPLY_RULES if sources is None else sources)
                and (not course_bound or (course is not None and h.course == course))
                and (not ytdlp or (call is not None and h.call == call.id and h.video == call.video))
                for h in context.origins(str(request.url))
            ):
                no(ErrorCode.ORIGIN_MISSING)
        case R.FromReview():
            if review is None or course is None or not context.review_link_known(str(request.url), course, *review):
                no(ErrorCode.ORIGIN_MISSING)
            if match.group("qubaid") is not None:
                usage = context.review_usage(course, *review)
                if usage is None or usage[0] is None or int(match.group("qubaid")) != usage[0] \
                        or int(match.group("slot")) not in usage[1]:
                    no(ErrorCode.ORIGIN_MISSING)
        case R.PaulSession(menu=menu, body_field=body_field):
            session = context.paul_session
            if session is None:
                no(ErrorCode.PAUL_SESSION)
            if body_field is not None and values.get(body_field) != session:
                no(ErrorCode.PAUL_SESSION)
            if menu is not None:
                parts = (values.get("ARGUMENTS") or "").split(",")
                if len(parts) < 2 or parts[0] != f"-N{session}" or parts[1] != f"-N{menu}":
                    no(ErrorCode.PAUL_SESSION)
                extra_ok = all(t == "" or _PAUL_EXTRA.fullmatch(t) for t in parts[2:])
                from_paul = (provenance is not None and provenance.rule.startswith("C")) or any(
                    (h.rule or "").startswith("C") for h in context.origins(str(request.url)))
                if not extra_ok and not from_paul:
                    no(ErrorCode.PAUL_SESSION)
        case _:
            raise TypeError("unbekannte Bedingung")


# request-policy.md §2.7: K1–K5 for the calendar service only (D108). The sync never calls this function and
# `check` above never allows a DAV host; this function allows nothing but the origin of DAV_SERVER.

@dataclass(frozen=True)
class DavRule:
    id: str


def check_dav(request: httpx.Request, rules: R.DavRules) -> Allowed | Rejected:
    try:
        request.content
    except httpx.RequestNotRead:
        return Rejected(None, ErrorCode.BODY_INVALID)
    try:
        rule = _dav_rule(request, rules)
    except _Storage as rejected:
        return Rejected(getattr(rejected, "rule", None), rejected.error)
    return Allowed(DavRule(rule), CheckedRequest(_SEAL, request, rule))


def dav_path_valid(path: str) -> bool:
    """The path rule of request-policy §1.3 for K1–K5, on its own: the calendar service plans no DELETE for a
    foreign resource whose name the check would reject anyway (code review round 1, F4)."""
    try:
        _check_path(path)
    except _Storage:
        return False
    return True


def _dav_rejected(error: ErrorCode, rule: str | None = None) -> _Storage:
    rejected = _Storage(error)
    rejected.rule = rule
    return rejected


def _dav_rule(request: httpx.Request, rules: R.DavRules) -> str:
    url = request.url
    if url.scheme != "https":
        raise _dav_rejected(ErrorCode.POLICY_SCHEMA)
    if url.userinfo:
        raise _dav_rejected(ErrorCode.POLICY_URL)
    if url.host != rules.host:
        raise _dav_rejected(ErrorCode.POLICY_HOST)
    if (url.port or 443) != rules.port:
        raise _dav_rejected(ErrorCode.POLICY_PORT)
    path_raw, question, query = url.raw_path.partition(b"?")
    if question or query:
        raise _dav_rejected(ErrorCode.PARAMETER_UNKNOWN)
    try:
        path = path_raw.decode("ascii")
    except UnicodeDecodeError:
        raise _dav_rejected(ErrorCode.POLICY_PATH) from None
    # Percent encoding only as the server delivered it in a K1 or K3 response (request-policy §2.7)
    if "%" in path and path not in rules.k1_paths and path not in rules.listing and path not in rules.tasks_listing:
        raise _dav_rejected(ErrorCode.POLICY_PATH)
    _check_path(path)
    method = request.method
    names = [k.lower() for k in request.headers.keys()]
    depth = request.headers.get_list("depth")
    if method == "PROPFIND":
        rule = "K3" if depth == ["1"] else "K1"
    else:
        rule = next((r for r, m in R.DAV_METHODS.items() if m == method), None)
    if rule is None:
        raise _dav_rejected(ErrorCode.POLICY_METHOD)
    if any("cookie" in n for n in names) or set(names) - R.DAV_HEADERS or len(names) != len(set(names)):
        raise _dav_rejected(ErrorCode.HEADER_INADMISSIBLE, rule)
    if request.headers.get_list("host") != [url.netloc.decode("ascii")]:
        raise _dav_rejected(ErrorCode.HEADER_INADMISSIBLE, rule)
    if [a.split(" ", 1)[0] for a in request.headers.get_list("authorization")] not in ([], ["Basic"]):
        raise _dav_rejected(ErrorCode.HEADER_INADMISSIBLE, rule)
    if request.headers.get_list("accept-encoding") not in ([], ["identity"]):
        raise _dav_rejected(ErrorCode.HEADER_INADMISSIBLE, rule)
    if depth != ({"K1": ["0"], "K3": ["1"]}.get(rule, [])):
        raise _dav_rejected(ErrorCode.HEADER_INADMISSIBLE, rule)
    if_match, if_none = request.headers.get_list("if-match"), request.headers.get_list("if-none-match")
    body = request.content
    calendar = rules.calendar
    collections = [(c, listing, component) for c, listing, component in (
        (calendar, rules.listing, b"VEVENT"), (rules.tasks, rules.tasks_listing, b"VTODO")) if c is not None]
    if rule == "K1":
        if path not in rules.k1_paths:
            raise _dav_rejected(ErrorCode.ORIGIN_MISSING, rule)
        if body != R.K1_BODY:
            raise _dav_rejected(ErrorCode.BODY_INVALID, rule)
    elif rule == "K2":
        allowed = {calendar: (rules.mkcalendar_allowed, rules.k2_body),
                   rules.tasks: (rules.tasks_mkcalendar_allowed, rules.k2_tasks_body)}
        if path not in allowed or path is None or not allowed[path][0]:
            raise _dav_rejected(ErrorCode.ORIGIN_MISSING, rule)
        if body != allowed[path][1]:
            raise _dav_rejected(ErrorCode.BODY_INVALID, rule)
    elif rule == "K3":
        if path not in [c for c, _, _ in collections]:
            raise _dav_rejected(ErrorCode.ORIGIN_MISSING, rule)
        if body != R.K3_BODY:
            raise _dav_rejected(ErrorCode.BODY_INVALID, rule)
    elif rule == "K4":
        found = [(listing, component) for c, listing, component in collections
                 if path.startswith(c) and R.DAV_ITEM.fullmatch(path[len(c):])]
        if not found:
            raise _dav_rejected(ErrorCode.POLICY_PATH, rule)
        (listing, component), = found
        listed = listing.get(path)
        if listed is not None and listed[1]:
            raise _dav_rejected(ErrorCode.POLICY_PATH, rule)
        conditions = (if_match, if_none)
        if conditions == ([], ["*"]):
            if listed is not None:
                raise _dav_rejected(ErrorCode.HEADER_INADMISSIBLE, rule)
        elif not (if_none == [] and len(if_match) == 1 and listed is not None and listed[0] is not None
                  and if_match[0] == listed[0]):
            raise _dav_rejected(ErrorCode.HEADER_INADMISSIBLE, rule)
        if request.headers.get_list("content-type") != ["text/calendar; charset=utf-8"]:
            raise _dav_rejected(ErrorCode.BODY_INVALID, rule)
        other = b"VTODO" if component == b"VEVENT" else b"VEVENT"
        if (len(body) > R.DAV_MAX_PUT or not body.startswith(b"BEGIN:VCALENDAR\r\n")
                or not body.endswith(b"END:VCALENDAR\r\n") or b"\r\nMETHOD:" in body
                or body.count(b"\r\nBEGIN:" + component + b"\r\n") != 1 or b"\r\nBEGIN:" + other + b"\r\n" in body):
            raise _dav_rejected(ErrorCode.BODY_INVALID, rule)  # exactly one VEVENT resp. VTODO (D324)
    else:  # K5: a direct child of a collection from the last K3 of the same collection
        found = [listing.get(path) for c, listing, _ in collections
                 if path != c and path.startswith(c) and "/" not in path[len(c):].rstrip("/")]
        listed = found[0] if found else None
        if listed is None or listed[1] or listed[0] is None:
            raise _dav_rejected(ErrorCode.ORIGIN_MISSING, rule)
        if if_none or if_match != [listed[0]]:
            raise _dav_rejected(ErrorCode.HEADER_INADMISSIBLE, rule)
        if body:
            raise _dav_rejected(ErrorCode.BODY_INVALID, rule)
    if rule in ("K1", "K2", "K3") and (if_match or if_none):
        raise _dav_rejected(ErrorCode.HEADER_INADMISSIBLE, rule)
    return rule
