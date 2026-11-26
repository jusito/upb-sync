"""CS9 (plan calendar-sync §9, request-policy §2.7; D108): the DAV rule set K1–K5, disjoint from the sync's.

Every rejection sends nothing (Δ0: the counting transport sees no call).
"""

import io
import json
import ssl

import httpx
import pytest

from upb_sync_core.net import policy, rules
from upb_sync_core.net.client import DavClient, PolicyClient, PolicyRejected
from upb_sync_core.net.context import Context
from upb_sync_core.net.transport import Transport
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister

HOST, PORT = "dav.example.org", 8443
ORIGIN = f"https://{HOST}:{PORT}"
CAL = "/upb-sync/upb-sync/"
ITEM = CAL + "0123456789abcdef0123456789abcdef.ics"
K2_BODY = b"<fixed mkcalendar body/>"
BODY = b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:x\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
TASKS = "/upb-sync/upb-sync-tasks/"
TASK = TASKS + "fedcba9876543210fedcba9876543210.ics"
K2_TASKS_BODY = b"<fixed mkcalendar body of the task list/>"
TODO = b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTODO\r\nUID:x\r\nEND:VTODO\r\nEND:VCALENDAR\r\n"
HEAD = {"Authorization": "Basic c3ludGhldGljOnBhc3M=", "Accept-Encoding": "identity", "User-Agent": "x"}


def dav_rules():
    r = rules.DavRules(HOST, PORT, "/dav/", K2_BODY, K2_TASKS_BODY)
    r.learn_k1("/upb-sync/")
    r.learn_calendar(CAL)
    r.learn_listing({ITEM: ('"e1"', False), CAL + "foreign.ics": ('"e2"', False), CAL + "sub/": ('"e3"', True),
                     CAL + "noetag.ics": (None, False)})
    r.learn_tasks(TASKS)
    r.learn_listing({TASK: ('"t1"', False), TASKS + "own-of-the-user.ics": ('"t2"', False)}, tasks=True)
    return r


def request(method, path, *, depth=None, body=b"", origin=ORIGIN, **headers):
    head = {**HEAD, **({"Depth": depth} if depth is not None else {}), **headers}
    return httpx.Request(method, origin + path, content=body, headers=head)


ALLOWED = [
    ("K1", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY)),
    ("K1", request("PROPFIND", "/.well-known/caldav", depth="0", body=rules.K1_BODY)),
    ("K1", request("PROPFIND", "/upb-sync/", depth="0", body=rules.K1_BODY)),
    ("K1", request("PROPFIND", CAL, depth="0", body=rules.K1_BODY)),
    ("K3", request("PROPFIND", CAL, depth="1", body=rules.K3_BODY)),
    ("K4", request("PUT", CAL + "fedcba9876543210fedcba9876543210.ics", body=BODY,
                   **{"If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"})),
    ("K4", request("PUT", ITEM, body=BODY, **{"If-Match": '"e1"', "Content-Type": "text/calendar; charset=utf-8"})),
    ("K5", request("DELETE", ITEM, **{"If-Match": '"e1"'})),
    ("K5", request("DELETE", CAL + "foreign.ics", **{"If-Match": '"e2"'})),
    # CC21 (plan calendar-confirmation §6.6, D324): the task list <auf> with the same rules
    ("K1", request("PROPFIND", TASKS, depth="0", body=rules.K1_BODY)),
    ("K3", request("PROPFIND", TASKS, depth="1", body=rules.K3_BODY)),
    ("K4", request("PUT", TASKS + "0123456789abcdef0123456789abcdef.ics", body=TODO,
                   **{"If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"})),
    ("K4", request("PUT", TASK, body=TODO, **{"If-Match": '"t1"', "Content-Type": "text/calendar; charset=utf-8"})),
    ("K5", request("DELETE", TASK, **{"If-Match": '"t1"'})),
    ("K5", request("DELETE", TASKS + "own-of-the-user.ics", **{"If-Match": '"t2"'})),
    # KC1 (plan keep-checkmarks, D592): read an own task of the last K3 of the task list
    ("K6", request("GET", TASK)),
]


@pytest.mark.parametrize("rule, req", ALLOWED, ids=[f"{r}-{i}" for i, (r, _) in enumerate(ALLOWED)])
def test_k1_to_k5_allowed(rule, req):
    result = policy.check_dav(req, dav_rules())
    assert isinstance(result, policy.Allowed) and result.rule.id == rule and result.request.rule == rule


def test_k2_only_after_k1_404_on_exactly_the_calendar():
    r = dav_rules()
    req = request("MKCALENDAR", CAL, body=K2_BODY)
    assert policy.check_dav(req, r) == policy.Rejected("K2", policy.ErrorCode.ORIGIN_MISSING)
    r.calendar_missing()
    assert policy.check_dav(req, r).rule.id == "K2"
    assert policy.check_dav(request("MKCALENDAR", "/upb-sync/other/", body=K2_BODY), r).error.value == "origin_missing"
    assert policy.check_dav(request("MKCALENDAR", CAL, body=b"<other/>"), r).error.value == "body_invalid"
    r.begin_discovery()
    r.learn_calendar(CAL)
    assert isinstance(policy.check_dav(req, r), policy.Rejected)


def test_k2_on_the_task_list_only_after_k1_404_on_exactly_it_with_its_own_body_cc21():
    r = dav_rules()
    req = request("MKCALENDAR", TASKS, body=K2_TASKS_BODY)
    assert policy.check_dav(req, r) == policy.Rejected("K2", policy.ErrorCode.ORIGIN_MISSING)
    r.calendar_missing()
    assert policy.check_dav(req, r) == policy.Rejected("K2", policy.ErrorCode.ORIGIN_MISSING)
    r.tasks_missing()
    assert policy.check_dav(req, r).rule.id == "K2"
    assert policy.check_dav(request("MKCALENDAR", TASKS, body=K2_BODY), r).error.value == "body_invalid"
    assert policy.check_dav(request("MKCALENDAR", CAL, body=K2_TASKS_BODY), r).error.value == "body_invalid"
    assert policy.check_dav(request("MKCALENDAR", "/upb-sync/", body=K2_TASKS_BODY), r).error.value == "origin_missing"
    r.begin_discovery()
    r.learn_tasks(TASKS)
    assert isinstance(policy.check_dav(req, r), policy.Rejected)


def test_listing_of_one_collection_never_allows_the_other_cc21():
    r = dav_rules()
    r.learn_listing({CAL + "a.ics": ('"x"', False)})  # a new K3 of the calendar keeps the task listing
    assert policy.check_dav(request("DELETE", TASK, **{"If-Match": '"t1"'}), r).rule.id == "K5"
    assert isinstance(policy.check_dav(request("DELETE", ITEM, **{"If-Match": '"e1"'}), r), policy.Rejected)


OTHER = "0123456789abcdef0123456789abcde0.ics"
REJECTED = [
    ("other host", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, origin=f"https://evil.example.org:{PORT}"),
     "policy_host"),
    ("other port", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, origin=f"https://{HOST}"), "policy_port"),
    ("http", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, origin=f"http://{HOST}:{PORT}"), "policy_schema"),
    ("userinfo", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, origin=f"https://u:p@{HOST}:{PORT}"),
     "policy_url"),
    ("query", request("PROPFIND", "/dav/?a=1", depth="0", body=rules.K1_BODY), "parameter_unknown"),
    ("GET outside the task list", request("GET", "/dav/"), "origin_missing"),
    ("POST", request("POST", "/dav/", body=b"x"), "policy_method"),
    ("PROPPATCH", request("PROPPATCH", CAL, body=b"x"), "policy_method"),
    ("unknown K1 path", request("PROPFIND", "/elsewhere/", depth="0", body=rules.K1_BODY), "origin_missing"),
    ("double slash", request("PROPFIND", "//dav/", depth="0", body=rules.K1_BODY), None),
    ("percent not learned", request("PROPFIND", "/d%61v/", depth="0", body=rules.K1_BODY), "policy_path"),
    ("K1 other body", request("PROPFIND", "/dav/", depth="0", body=b"<x/>"), "body_invalid"),
    ("K1 depth infinity", request("PROPFIND", "/dav/", depth="infinity", body=rules.K1_BODY), "header_inadmissible"),
    ("K1 without depth", request("PROPFIND", "/dav/", body=rules.K1_BODY), "header_inadmissible"),
    ("K3 other path", request("PROPFIND", "/upb-sync/", depth="1", body=rules.K3_BODY), "origin_missing"),
    ("K3 other body", request("PROPFIND", CAL, depth="1", body=rules.K1_BODY), "body_invalid"),
    ("unknown header", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, **{"X-Extra": "1"}),
     "header_inadmissible"),
    ("cookie", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, Cookie="a=b"), "header_inadmissible"),
    ("bearer", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, Authorization="Bearer x"),
     "header_inadmissible"),
    ("gzip", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, **{"Accept-Encoding": "gzip"}),
     "header_inadmissible"),
    ("PUT without condition", request("PUT", CAL + OTHER, body=BODY, **{"Content-Type": "text/calendar; charset=utf-8"}),
     "header_inadmissible"),
    ("PUT with two conditions", request("PUT", ITEM, body=BODY, **{"If-Match": '"e1"', "If-None-Match": "*",
                                                               "Content-Type": "text/calendar; charset=utf-8"}),
     "header_inadmissible"),
    ("PUT If-Match other etag", request("PUT", ITEM, body=BODY, **{"If-Match": '"old"',
                                                               "Content-Type": "text/calendar; charset=utf-8"}),
     "header_inadmissible"),
    ("PUT If-None-Match on a listed item", request("PUT", ITEM, body=BODY, **{
        "If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}), "header_inadmissible"),
    ("PUT If-Match not listed", request("PUT", CAL + OTHER, body=BODY, **{
        "If-Match": '"e1"', "Content-Type": "text/calendar; charset=utf-8"}), "header_inadmissible"),
    ("PUT body over 64 KiB", request("PUT", CAL + OTHER, body=b"BEGIN:VCALENDAR\r\n" + b"x" * 65536 + b"END:VCALENDAR\r\n",
                                     **{"If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}),
     "body_invalid"),
    ("PUT with METHOD", request("PUT", CAL + OTHER, body=b"BEGIN:VCALENDAR\r\nMETHOD:PUBLISH\r\nEND:VCALENDAR\r\n",
                                **{"If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}),
     "body_invalid"),
    ("PUT other content type", request("PUT", CAL + OTHER, body=BODY, **{"If-None-Match": "*",
                                                                       "Content-Type": "text/plain"}), "body_invalid"),
    ("PUT other name", request("PUT", CAL + "foreign.ics", body=BODY, **{
        "If-Match": '"e2"', "Content-Type": "text/calendar; charset=utf-8"}), "policy_path"),
    ("PUT outside the calendar", request("PUT", "/upb-sync/" + OTHER, body=BODY, **{
        "If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}), "policy_path"),
    ("DELETE calendar", request("DELETE", CAL, **{"If-Match": '"e1"'}), "origin_missing"),
    ("DELETE collection", request("DELETE", CAL + "sub/", **{"If-Match": '"e3"'}), "origin_missing"),
    ("DELETE not listed", request("DELETE", CAL + OTHER, **{"If-Match": '"e1"'}), "origin_missing"),
    ("DELETE without etag in list", request("DELETE", CAL + "noetag.ics", **{"If-Match": '"x"'}), "origin_missing"),
    ("DELETE without If-Match", request("DELETE", ITEM), "header_inadmissible"),
    ("DELETE other etag", request("DELETE", ITEM, **{"If-Match": '"e2"'}), "header_inadmissible"),
    ("DELETE If-None-Match", request("DELETE", ITEM, **{"If-None-Match": "*"}), "header_inadmissible"),
    ("PROPFIND with condition", request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, **{"If-Match": '"e1"'}),
     "header_inadmissible"),
    # CC21: the task list
    ("K3 on the home", request("PROPFIND", "/upb-sync/", depth="1", body=rules.K3_BODY), "origin_missing"),
    ("K3 on another collection", request("PROPFIND", "/upb-sync/other/", depth="1", body=rules.K3_BODY),
     "origin_missing"),
    ("PUT VTODO into the calendar", request("PUT", CAL + OTHER, body=TODO, **{
        "If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}), "body_invalid"),
    ("PUT VEVENT into the task list", request("PUT", TASKS + OTHER, body=BODY, **{
        "If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}), "body_invalid"),
    ("PUT two VTODO", request("PUT", TASKS + OTHER, body=TODO.replace(b"END:VCALENDAR", b"BEGIN:VTODO\r\nEND:VTODO\r\nEND:VCALENDAR"),
                              **{"If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}), "body_invalid"),
    ("PUT VTODO and VEVENT", request("PUT", TASKS + OTHER, body=TODO.replace(b"END:VCALENDAR", b"BEGIN:VEVENT\r\nEND:VEVENT\r\nEND:VCALENDAR"),
                                     **{"If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}), "body_invalid"),
    ("PUT without component", request("PUT", CAL + OTHER, body=b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n",
                                      **{"If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}), "body_invalid"),
    ("PUT task with the etag of the calendar", request("PUT", TASK, body=TODO, **{
        "If-Match": '"e1"', "Content-Type": "text/calendar; charset=utf-8"}), "header_inadmissible"),
    ("PUT into a sub collection of the task list", request("PUT", TASKS + "sub/" + OTHER, body=TODO, **{
        "If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"}), "policy_path"),
    ("DELETE task list", request("DELETE", TASKS, **{"If-Match": '"t1"'}), "origin_missing"),
    ("DELETE task not listed", request("DELETE", TASKS + OTHER, **{"If-Match": '"t1"'}), "origin_missing"),
    ("DELETE task with the calendar listing", request("DELETE", TASKS + "foreign.ics", **{"If-Match": '"e2"'}),
     "origin_missing"),
    ("DELETE child of another collection", request("DELETE", "/upb-sync/other/x.ics", **{"If-Match": '"e1"'}),
     "origin_missing"),
    ("REPORT", request("REPORT", TASKS, depth="1", body=b"<x/>"), "policy_method"),
    # KC1 (D592): K6 reads only an own task of the last K3 of the task list, with no condition and no body
    ("K6 on an event of the calendar", request("GET", ITEM), "origin_missing"),
    ("K6 on the task list", request("GET", TASKS), "origin_missing"),
    ("K6 on a task not listed", request("GET", TASKS + OTHER), "origin_missing"),
    ("K6 on a foreign name of the task list", request("GET", TASKS + "own-of-the-user.ics"), "policy_path"),
    ("K6 with If-Match", request("GET", TASK, **{"If-Match": '"t1"'}), "header_inadmissible"),
    ("K6 with Depth", request("GET", TASK, depth="0"), "header_inadmissible"),
    ("K6 with a body", request("GET", TASK, body=b"x"), "body_invalid"),
    ("K6 with a query", request("GET", TASK + "?a=1"), "parameter_unknown"),
    ("MKCALENDAR on the home", request("MKCALENDAR", "/upb-sync/", body=K2_TASKS_BODY), "origin_missing"),
]


@pytest.mark.parametrize("label, req, error", REJECTED, ids=[r[0] for r in REJECTED])
def test_rejected(label, req, error):
    result = policy.check_dav(req, dav_rules())
    assert isinstance(result, policy.Rejected), label
    if error is not None:
        assert result.error.value == error, label


@pytest.mark.parametrize("host", sorted(rules.HOSTS_EXACT) + ["rr1.googlevideo.com"])
def test_every_sync_host_rejected_by_the_calendar_client(host):
    req = request("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY, origin=f"https://{host}:{PORT}")
    assert policy.check_dav(req, dav_rules()).error.value == "policy_host"
    assert policy.check_dav(httpx.Request("GET", f"https://{host}/"), dav_rules()).error.value in (
        "policy_host", "policy_port")


def test_dav_host_rejected_by_the_sync_client():
    for method in ("GET", "POST", "PUT", "DELETE"):
        result = policy.check(httpx.Request(method, f"https://{HOST}/dav/"), Context())
        assert isinstance(result, policy.Rejected) and result.error.value in ("policy_host", "policy_method")
    assert not any(r.id.startswith("K") for r in rules.RULES)
    assert not rules.host_known(HOST)


class Counting(httpx.BaseTransport):
    def __init__(self, respond):
        self.requests = []
        self._respond = respond

    def handle_request(self, request):
        self.requests.append(request)
        return self._respond(request)


@pytest.fixture
def client(tmp_path):
    register = SecretRegister()
    register.remember("c3ludGhldGljOnBhc3M=")
    log = Log.open_in(tmp_path / "logs", register, strict=True, stderr=io.StringIO())

    def make(respond, r=None):
        transport = Counting(respond)
        return DavClient(r or dav_rules(), log, Transport(transport), "Basic c3ludGhldGljOnBhc3M="), transport

    yield make, tmp_path / "logs"
    log.close()


def lines(directory):
    (file,) = directory.iterdir()
    return [json.loads(z) for z in file.read_text(encoding="utf-8").splitlines()]


def test_client_logs_rule_method_fixed_host_status_and_never_a_path(client):
    make, logs = client
    c, t = make(lambda req: httpx.Response(207, content=b"<multistatus/>", headers={"Set-Cookie": "s=abcdefgh"}))
    reply = c.send("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY)
    assert reply.status == 207 and reply.body == b"<multistatus/>" and "set-cookie" not in reply.headers
    (sent,) = t.requests
    assert sent.headers["authorization"].startswith("Basic ") and "cookie" not in sent.headers
    assert sent.headers["accept-encoding"] == "identity" and sent.headers["depth"] == "0"
    (line,) = lines(logs)
    assert {k: line[k] for k in ("rule", "method", "host", "status", "bytes")} == {
        "rule": "K1", "method": "PROPFIND", "host": "dav", "status": 207, "bytes": 14}
    text = (logs.iterdir().__next__()).read_text()
    assert HOST not in text and "/dav/" not in text and "c3ludGhldGljOnBhc3M" not in text


def test_client_rejection_sends_nothing_and_logs_the_rule(client):
    make, logs = client
    c, t = make(lambda req: httpx.Response(200))
    with pytest.raises(PolicyRejected) as rejected:
        c.send("DELETE", CAL, headers={"If-Match": '"e1"'})
    assert rejected.value.rule == "K5" and t.requests == []
    (line,) = lines(logs)
    assert line["error"] == "origin_missing" and line["host"] == "dav" and line["rule"] == "K5"


@pytest.mark.parametrize("path", ["/dav/../upb-sync/", "/dav/./", "dav/", "/dav/#x", "/d\u00e4v/"])
def test_client_rejects_a_path_the_url_parser_would_change(client, path):
    make, _ = client
    c, t = make(lambda req: httpx.Response(207))
    with pytest.raises(PolicyRejected) as rejected:
        c.send("PROPFIND", path, depth="0", body=rules.K1_BODY)
    assert rejected.value.error.value in ("policy_url", "policy_path") and t.requests == []


def test_k1_follows_same_origin_redirects_with_method_body_and_depth(client):
    make, logs = client
    hops = {"/.well-known/caldav": "/principals/", "/principals/": f"{ORIGIN}/upb-sync/"}

    def respond(req):
        target = hops.get(req.url.path)
        return httpx.Response(301, headers={"Location": target}) if target else httpx.Response(207, content=b"<m/>")

    c, t = make(respond)
    reply = c.send("PROPFIND", "/.well-known/caldav", depth="0", body=rules.K1_BODY)
    assert reply.status == 207 and reply.path == "/upb-sync/"
    assert [(r.method, r.url.path, r.headers["depth"], r.content) for r in t.requests] == [
        ("PROPFIND", p, "0", rules.K1_BODY) for p in ("/.well-known/caldav", "/principals/", "/upb-sync/")]


@pytest.mark.parametrize("location", ["https://evil.example.org/x/", f"http://{HOST}:{PORT}/x/",
                                      f"https://{HOST}/x/", "/x/?a=1"])
def test_k1_redirect_to_another_origin_not_followed(client, location):
    make, _ = client
    c, t = make(lambda req: httpx.Response(302, headers={"Location": location}))
    with pytest.raises(PolicyRejected) as rejected:
        c.send("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY)
    assert rejected.value.error.value == "redirect_destination_rejected" and len(t.requests) == 1


def test_k1_redirects_at_most_five(client):
    make, _ = client
    n = iter(range(100))
    c, t = make(lambda req: httpx.Response(307, headers={"Location": f"/hop{next(n)}/"}))
    with pytest.raises(PolicyRejected) as rejected:
        c.send("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY)
    assert rejected.value.error.value == "redirect_limit" and len(t.requests) == 6


@pytest.mark.parametrize("method, path, kw", [
    ("PUT", ITEM, {"body": BODY, "headers": {"If-Match": '"e1"', "Content-Type": "text/calendar; charset=utf-8"}}),
    ("DELETE", ITEM, {"headers": {"If-Match": '"e1"'}}),
    ("PROPFIND", CAL, {"depth": "1", "body": rules.K3_BODY}),
    ("GET", TASK, {}),
])
def test_k3_to_k5_never_follow(client, method, path, kw):
    make, _ = client
    c, t = make(lambda req: httpx.Response(301, headers={"Location": CAL}))
    with pytest.raises(PolicyRejected) as rejected:
        c.send(method, path, **kw)
    assert rejected.value.error.value == "redirect_destination_rejected" and len(t.requests) == 1


def test_response_limits(client):
    make, _ = client
    from upb_sync_core.net.client import ResponseTooLarge
    c, _ = make(lambda req: httpx.Response(200, content=b"x" * (64 * 1024 + 1)))
    with pytest.raises(ResponseTooLarge):
        c.send("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY)
    c, _ = make(lambda req: httpx.Response(207, content=b"x" * (64 * 1024 + 1)))
    assert len(c.send("PROPFIND", "/dav/", depth="0", body=rules.K1_BODY).body) == 64 * 1024 + 1


def test_transport_verifies_certificates_and_ignores_the_environment(monkeypatch):
    """No proxy and no TLS settings from the environment, certificate check always on (D109)."""
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("SSL_CERT_FILE", "/nonexistent")
    base = Transport()._base
    context = base._pool._ssl_context
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True
    assert base._pool.__class__.__name__ == "ConnectionPool"  # not a proxy pool


# CT15 (plan calendar-tweaks §2 B6, §6.2): reminders inside the one VTODO pass K4; a VEVENT beside it still does not

ALARM = b"BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER;VALUE=DATE-TIME:20261115T070000Z\r\nDESCRIPTION:x\r\nEND:VALARM\r\n"
TODO_ALARMS = TODO.replace(b"END:VTODO", ALARM * 3 + b"END:VTODO")


def test_k4_admits_a_vtodo_with_three_valarm_ct15():
    for req in (request("PUT", TASK, body=TODO_ALARMS, **{"If-Match": '"t1"', "Content-Type": "text/calendar; charset=utf-8"}),
                request("PUT", TASKS + OTHER, body=TODO_ALARMS,
                        **{"If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"})):
        result = policy.check_dav(req, dav_rules())
        assert isinstance(result, policy.Allowed) and result.rule.id == "K4"
    mixed = TODO_ALARMS.replace(b"END:VCALENDAR", b"BEGIN:VEVENT\r\nEND:VEVENT\r\nEND:VCALENDAR")
    result = policy.check_dav(request("PUT", TASK, body=mixed, **{"If-Match": '"t1"',
                                                                 "Content-Type": "text/calendar; charset=utf-8"}),
                              dav_rules())
    assert isinstance(result, policy.Rejected) and result.error.value == "body_invalid"
