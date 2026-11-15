"""PolicyClient with test transport: every case from plan §4 a second time, cookies, response, timeouts."""

import secrets

import httpx

import pytest

from helpers.policy_cases import CASES, P, P7_URL, V1_URL, YT_LINK, Case
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.client import ReplyWithheld, NetError, PolicyRejected
from upb_sync_core.net.response import ResponseTooLarge


def _send(net, case: Case):
    if case.preparation is not None:
        case.preparation(net.context)
    headers = {**case.headers, "Content-Type": "application/json"} if case.unparsed is not None else case.headers
    return net.client.send(
        case.method, case.url, form=case.form, json=case.json, content=case.unparsed, headers=headers,
        course=case.course, provenance=case.provenance, review=case.review,
    )


@pytest.mark.parametrize("case", CASES, ids=str)
def test_case_through_the_client(net, case):
    before = net.state_now()
    if case.allowed:
        with _send(net, case) as reply:
            assert reply.status == 200
            assert reply.rule == case.rule
        assert net.state_now() == (before[0] + 1, before[1] + 1)
        sent = net.server.requests[-1]
        assert sent.method == case.method
        assert sent.host == httpx.URL(case.url).host
    else:
        with pytest.raises(PolicyRejected) as info:
            _send(net, case)
        assert info.value.error == case.error
        assert net.state_now() == before, "Transportdelta muss 0 sein"
    (line,) = net.log_lines()
    assert line.get("rule") == case.rule
    if not case.allowed:
        assert line["error"] == case.error


def test_cookies_only_to_setting_host(net):
    secret = secrets.token_hex(12)
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php",
                      header={"Set-Cookie": f"MoodleSessionupblms={secret}; path=/; HttpOnly; Secure"})
    with net.client.send("GET", f"{P}/my/courses.php") as reply:
        assert "set-cookie" not in reply.head
    assert net.register.contains(secret)
    with net.client.send("GET", f"{P}/course/view.php?id=1", course=1):
        pass
    assert net.server.requests[-1].header.get("Cookie") == f"MoodleSessionupblms={secret}"
    with net.client.send("GET", V1_URL, course=1):
        pass
    assert "Cookie" not in net.server.requests[-1].header
    call = net.context.start_ytdlp(YT_LINK, course=1)
    with net.client.send("GET", call.start_url):
        pass
    assert "Cookie" not in net.server.requests[-1].header


def test_cookie_of_y_host_is_not_saved(net):
    net.server.route("GET", "www.youtube.com", "/watch", header={"Set-Cookie": "VISITOR=abcdef123456"})
    call = net.context.start_ytdlp(YT_LINK, course=1)
    with net.client.send("GET", call.start_url):
        pass
    with net.client.send("GET", call.start_url):
        pass
    assert "Cookie" not in net.server.requests[-1].header


def test_reply_content_stream_and_close(net):
    net.server.route("GET", "panda.uni-paderborn.de", P7_URL.split("panda.uni-paderborn.de")[1], body=b"x" * 200_000)
    with net.client.send("GET", P7_URL, course=1) as reply:
        parts = list(reply.stream(chunk=64 * 1024))
    assert sum(len(t) for t in parts) == 200_000
    assert reply.closed
    with net.client.send("GET", P7_URL, course=1) as reply:
        with pytest.raises(ResponseTooLarge):
            reply.content(max_bytes=1000)
    with net.client.send("GET", P7_URL, course=1) as reply:
        assert reply.content(max_bytes=300_000) == b"x" * 200_000


def test_range_header(net):
    with net.client.send("GET", P7_URL, course=1, range=(100, None)):
        pass
    assert net.server.requests[-1].header["Range"] == "bytes=100-"


def test_timeout_is_net_error_without_url(net):
    net.server.route("POST", "panda.uni-paderborn.de", "/login/index.php", delay=0.5)
    form = {"username": "nutzer", "password": "<PASSWORT>", "logintoken": secrets.token_hex(8)}
    with pytest.raises(NetError) as info:
        net.client.send("POST", f"{P}/login/index.php", form=form, timeout=0.1)
    error = info.value
    assert error.kind == "timeout"
    assert "uni-paderborn" not in str(error) + repr(error) + repr(error.args)
    assert error.__cause__ is None and error.__context__ is None
    line = net.log_lines()[-1]
    assert line["error"] == ErrorCode.NET_TIMEOUT
    assert line["rule"] == "P2"
    # N-18, T-26: no second login, not even after a timeout
    before = net.state_now()
    with pytest.raises(PolicyRejected) as info:
        net.client.send("POST", f"{P}/login/index.php", form=form)
    assert info.value.error == ErrorCode.LOGIN_LIMIT
    assert net.state_now() == before


def test_rejected_carries_no_url(net):
    secret = secrets.token_hex(10)
    with pytest.raises(PolicyRejected) as info:
        net.client.send("GET", f"{P}/course/view.php?id=1&sesskey={secret}", course=1)
    assert secret not in str(info.value) + repr(info.value) + repr(info.value.args)


def test_invalid_url_is_rejected(net):
    before = net.state_now()
    with pytest.raises(PolicyRejected):
        net.client.send("GET", "https://panda.uni-paderborn.de:99999/x")
    assert net.state_now() == before


@pytest.mark.parametrize("val", ["1", "ab", "x9z"])
def test_short_cookie_value_aborts_run_before_release(net, val):
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php",
                      header={"Set-Cookie": f"flag={val}; path=/"}, body=f"Inhalt {val}".encode())
    with pytest.raises(ReplyWithheld) as info:
        net.client.send("GET", f"{P}/my/courses.php")
    assert info.value.error == ErrorCode.SECRET_TOO_SHORT
    assert val not in str(info.value) + repr(info.value.args)
    assert net.context.aborted == ErrorCode.SECRET_TOO_SHORT
    assert any(z.get("error") == ErrorCode.SECRET_TOO_SHORT for z in net.log_lines())
    before = net.state_now()
    with pytest.raises(PolicyRejected) as info:
        net.client.send("GET", f"{P}/my/courses.php")
    assert info.value.error == ErrorCode.RUN_HALTED
    assert net.state_now() == before


def test_empty_cookie_value_deletes_without_abort(net):
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php",
                      header={"Set-Cookie": "MoodleSessionupblms=; Max-Age=0; path=/"})
    with net.client.send("GET", f"{P}/my/courses.php"):
        pass
    assert net.context.aborted is None



def test_php_deletion_placeholder_is_no_secret_d371(net):
    """Field run 2026-11-08: Moodle deletes `MOODLEID1_` at every login with PHP's placeholder value `deleted`
    (`lib/sessionlib.php` set_moodle_cookie, `setcookie(…, '', time() - HOURSECS)`). Registered as a secret, it filtered
    every `step=deleted` line of the deletion phase and every text with that word."""
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php", header={
        "Set-Cookie": "MOODLEID1_=deleted; expires=Thu, 01 Jan 1970 00:00:01 GMT; Max-Age=0; path=/"})
    with net.client.send("GET", f"{P}/my/courses.php"):
        pass
    assert not net.register.contains("deleted")
    net.log.event(step="deleted", source="panda", ids=[61860], comparison="course", count=3)
    assert net.log_lines()[-1]["step"] == "deleted"


@pytest.mark.parametrize("cookie", ["MOODLEID1_=deleted; path=/", "flag=geheimwert; Max-Age=0; path=/"])
def test_other_cookie_values_stay_secrets_d371(net, cookie):
    """Only the placeholder of a deleting cookie is exempt; the same word as a live value, or another value of a
    deleting cookie, stays a secret."""
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php", header={"Set-Cookie": cookie})
    with net.client.send("GET", f"{P}/my/courses.php"):
        pass
    assert net.register.contains(cookie.split(";")[0].split("=")[1])

@pytest.mark.parametrize("location", ["/mod/quiz/attempt.php?attempt=5&cmid=109", "/mod/quiz/view.php?id=109",
                                      "/course/view.php?id=1", "/login/index.php"])
def test_p12_redirect_is_never_followed(net, location):
    """D141, request-policy §2.1 P12: a 3xx ends the review fetch; the client sends no follow-up request,
    even when the caller asks for one, and checks no target."""
    net.server.route("GET", "panda.uni-paderborn.de", "/mod/quiz/review.php", status=303,
                     header={"Location": P + location})
    with net.client.send("GET", f"{P}/mod/quiz/review.php?attempt=5&cmid=109&showall=1", course=1) as reply:
        assert reply.status == 303 and reply.rule == "P12"
        before = net.state_now()
        assert net.client.redirect(reply, course=1).error == ErrorCode.REDIRECT_DESTINATION_REJECTED
        assert net.client.destination(P + location, kind="refresh", from_=reply, course=1).error == \
            ErrorCode.REDIRECT_DESTINATION_REJECTED
        assert net.state_now() == before
    assert [r.path.split("?")[0] for r in net.server.requests] == ["/mod/quiz/review.php"]
    assert not any(location.split("?")[0] in str(line) for line in net.log_lines())


@pytest.mark.parametrize("path", ["/course/view.php?id=1", "/course/section.php?id=501"])
def test_p4_redirect_is_never_followed_mc13(net, path):
    """Plan moodle-coverage §4.1, §8 (D240): a 3xx of P4 is the result; no follow-up request, no target check."""
    location = f"{P}/mod/forum/view.php?id=107"
    net.server.route("GET", "panda.uni-paderborn.de", path.split("?")[0], status=303, header={"Location": location})
    with net.client.send("GET", f"{P}{path}", course=1) as reply:
        assert reply.status == 303 and reply.rule == "P4"
        before = net.state_now()
        assert net.client.redirect(reply, course=1).error == ErrorCode.REDIRECT_DESTINATION_REJECTED
        assert net.state_now() == before
    assert [r.path.split("?")[0] for r in net.server.requests] == [path.split("?")[0]]


# H4 (plan deletion §4.3, D285; DEL13): what counts as a failed request

@pytest.mark.parametrize("status, failed", [(200, 0), (404, 0), (403, 0), (429, 1), (500, 1), (503, 1)])
def test_status_counts_as_failed_request_del13(net, status, failed):
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php", status=status)
    with net.client.send("GET", f"{P}/my/courses.php"):
        pass
    assert net.context.request_failures(None) == (failed, 1)


def test_net_error_counts_and_policy_rejection_does_not_del13(net):
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php", delay=.2)
    with pytest.raises(NetError):
        net.client.send("GET", f"{P}/my/courses.php", timeout={"connect": .05, "read": .05, "write": .05, "pool": .05})
    with pytest.raises(PolicyRejected):
        net.client.send("GET", "https://example.org/")
    assert net.context.request_failures(None) == (1, 1)


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ConnectTimeout])
def test_connect_error_skips_further_requests_to_the_host_d373(net, monkeypatch, failure):
    """Field run 2026-11-08: twelve V1 requests in a row ended with `connect_error` after 1–2 ms. After three connect
    errors in a row, the run sends nothing more to that host; every other host stays reachable. A timeout while
    connecting is a slow host, not an unreachable one: the next request is sent."""
    from upb_sync_core.net.response import NetError

    sent = []
    handle = net.redirected.handle_request

    def unreachable(request):
        if request.url.host == "videos.uni-paderborn.de":
            sent.append(request.url.host)
            raise failure("synthetic")
        return handle(request)

    monkeypatch.setattr(net.redirected, "handle_request", unreachable)
    for _ in range(5):
        with pytest.raises(NetError):
            net.client.send("GET", V1_URL, course=1)
    with net.client.send("GET", f"{P}/my/courses.php") as reply:
        assert reply.status == 200
    skipped = [z for z in net.log_lines() if z.get("step") == "net_skipped"]
    if failure is httpx.ConnectError:
        assert sent == ["videos.uni-paderborn.de"] * 3
        assert len(skipped) == 2 and all(z["comparison"] == "host_unreachable" and z["ids"] == [1] for z in skipped)
    else:
        assert len(sent) == 5 and not skipped


def test_a_reply_between_connect_errors_resets_the_count_d373(net, monkeypatch):
    from upb_sync_core.net.response import NetError

    sent, fail = [], iter([True, True, False, True, True, False])
    handle = net.redirected.handle_request

    def flaky(request):
        if request.url.host == "panda.uni-paderborn.de":
            sent.append(1)
            if next(fail):
                raise httpx.ConnectError("synthetic")
        return handle(request)

    monkeypatch.setattr(net.redirected, "handle_request", flaky)
    for failing in (True, True, False, True, True, False):
        if failing:
            with pytest.raises(NetError):
                net.client.send("GET", f"{P}/my/courses.php")
        else:
            with net.client.send("GET", f"{P}/my/courses.php"):
                pass
    assert len(sent) == 6


# Plan paul-c2-denied (D556): PAUL's C1 answers `Set-Cookie: cnsc =<value>; HttpOnly; secure`. RFC 6265 §5.2 trims
# whitespace around the cookie name, the value and every attribute name and value; we stored `cnsc ` and sent `cnsc =…`.
@pytest.mark.parametrize("line", ["cnsc =VALUE; HttpOnly; secure", "cnsc= VALUE", " cnsc = VALUE ;HttpOnly",
                                  "cnsc\t=\tVALUE\t; path=/", "cnsc=VALUE"])
def test_set_cookie_name_and_value_are_trimmed_paul_c2_denied(net, line):
    value = secrets.token_hex(16)
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php", header={"Set-Cookie": line.replace("VALUE", value)})
    with net.client.send("GET", f"{P}/my/courses.php"):
        pass
    with net.client.send("GET", f"{P}/course/view.php?id=1", course=1):
        pass
    assert net.server.requests[-1].header.get("Cookie") == f"cnsc={value}"
    assert net.register.contains(value)


@pytest.mark.parametrize("deletion", ["flag = ; path=/", "flag=; Max-Age = 0", "flag = x1y2z3w4 ; max-age= 0 "])
def test_deletion_with_whitespace_removes_the_cookie_paul_c2_denied(net, deletion):
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php", header={"Set-Cookie": "flag=geheimwert; path=/"})
    with net.client.send("GET", f"{P}/my/courses.php"):
        pass
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php", header={"Set-Cookie": deletion})
    with net.client.send("GET", f"{P}/my/courses.php"):
        pass
    with net.client.send("GET", f"{P}/course/view.php?id=1", course=1):
        pass
    assert "Cookie" not in net.server.requests[-1].header


def test_php_deletion_placeholder_with_whitespace_is_no_secret_paul_c2_denied(net):
    net.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php", header={
        "Set-Cookie": "MOODLEID1_ = deleted ; expires=Thu, 01 Jan 1970 00:00:01 GMT; Max-Age = 0; path=/"})
    with net.client.send("GET", f"{P}/my/courses.php"):
        pass
    assert not net.register.contains("deleted") and net.context.aborted is None
    with net.client.send("GET", f"{P}/course/view.php?id=1", course=1):
        pass
    assert "Cookie" not in net.server.requests[-1].header
