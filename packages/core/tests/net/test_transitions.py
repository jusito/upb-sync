"""Redirects per policy §1.6 (T-02): Location, refresh, JS; chain, final destination, read only."""

import pytest

from helpers.policy_cases import A, A3_FORM, A3_URL, C, P, P7_URL, P9_FORM, SESSION, W, paul
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.client import ChainEnded, DestinationRejected, DestinationReadOnly
from upb_sync_core.net.response import Reply

PANDA = "panda.uni-paderborn.de"


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_allowed_destination_is_sent(net, status):
    path = P7_URL.split(PANDA)[1]
    net.server.route("GET", PANDA, "/mod/resource/view.php", status=status, header={"Location": path})
    with net.client.send("GET", f"{P}/mod/resource/view.php?id=101&redirect=1", course=1) as reply:
        result = net.client.redirect(reply, course=1)
    assert isinstance(result, Reply)
    result.close()
    assert result.rule == "P7"
    assert net.server.requests[-1].method == "GET"
    assert net.server.requests[-1].path == path


def test_303_after_post_is_get_without_body(net, monkeypatch):
    import secrets

    token = secrets.token_hex(20)
    destination = f"/calendar/export_execute.php?userid=7&authtoken={token}&preset_what=all&preset_time=custom"
    net.server.route("POST", PANDA, "/calendar/export.php", status=303, header={"Location": f"{P}{destination}"})
    with net.client.send("POST", f"{P}/calendar/export.php", form=P9_FORM) as reply:
        result = net.client.redirect(reply)
    assert isinstance(result, Reply), result
    result.close()
    last = net.server.requests[-1]
    assert (last.method, last.body, last.path) == ("GET", b"", destination)


@pytest.mark.parametrize(
    "location",
    ["/login/logout.php", "https://example.org/", "https://panda.upb.de/my/courses.php", "/course/view.php?id=2"],
)
def test_forbidden_destination_not_fetched(net, location):
    net.server.route("GET", PANDA, "/course/view.php", status=302, header={"Location": location})
    with net.client.send("GET", f"{P}/course/view.php?id=1", course=1) as reply:
        before = net.state_now()
        result = net.client.redirect(reply, course=1)
    assert result == DestinationRejected(ErrorCode.REDIRECT_DESTINATION_REJECTED)
    assert net.state_now() == before


def test_307_on_p2_rejected(net):
    net.server.route("POST", PANDA, "/login/index.php", status=307, header={"Location": "/login/index.php"})
    form = {"username": "nutzer", "password": "<PASSWORT>", "logintoken": "t0ken"}
    with net.client.send("POST", f"{P}/login/index.php", form=form) as reply:
        before = net.state_now()
        result = net.client.redirect(reply)
    assert isinstance(result, DestinationRejected)
    assert net.state_now() == before


def test_chain_of_six_hops(net):
    path = "/zv/3-3/studienorganisation/termine/"
    net.server.route("GET", "www.uni-paderborn.de", path, status=302, header={"Location": path})
    reply = net.client.send("GET", f"{W}{path}")
    for _ in range(5):
        next = net.client.redirect(reply)
        reply.close()
        assert isinstance(next, Reply)
        reply = next
    before = net.state_now()
    result = net.client.redirect(reply)
    reply.close()
    assert result == DestinationRejected(ErrorCode.REDIRECT_LIMIT)
    assert net.state_now() == before
    assert len(net.server.requests) == 6
    assert net.log_lines()[-1]["error"] == ErrorCode.REDIRECT_LIMIT


def test_p2_chain_ends_before_my(net):
    net.server.route("POST", PANDA, "/login/index.php", status=303, header={"Location": f"{P}/login/index.php?testsession=12"})
    net.server.route("GET", PANDA, "/login/index.php?testsession=12", status=303, header={"Location": f"{P}/my/"})
    form = {"username": "nutzer", "password": "<PASSWORT>", "logintoken": "t0ken"}
    with net.client.send("POST", f"{P}/login/index.php", form=form) as reply:
        with net.client.redirect(reply) as test:
            assert test.rule == "P1"
            before = net.state_now()
            finish = net.client.redirect(test)
    assert finish == ChainEnded("P2")
    assert net.state_now() == before
    assert all("error" not in z for z in net.log_lines())


def test_p5_url_destination_only_read(net):
    net.server.route("GET", PANDA, "/mod/url/view.php", status=303, header={"Location": "https://example.org/x"})
    with net.client.send("GET", f"{P}/mod/url/view.php?id=104", course=1) as reply:
        before = net.state_now()
        result = net.client.redirect(reply, course=1)
    assert result == DestinationReadOnly("https://example.org/x")
    assert net.state_now() == before
    assert all("error" not in z for z in net.log_lines())


def test_paul_refresh_and_js(net):
    net.context.set_paul_session(SESSION)
    with net.client.send("GET", paul("MLSSTART", "000434")) as start:
        refresh = net.client.destination(paul("STARTPAGE_DISPATCH", "000434"), kind="refresh", from_=start)
        assert isinstance(refresh, Reply)
        with refresh:
            js = net.client.destination(paul("MLSSTART", "000434"), kind="js", from_=refresh)
            assert isinstance(js, Reply)
            js.close()
            before = net.state_now()
            for destination in (
                f"{C}?APPNAME=CampusNet&PRGNAME=LOGOUT&ARGUMENTS=-N{SESSION},-N000434",
                "https://example.org/x",
            ):
                assert net.client.destination(destination, kind="js", from_=refresh) == DestinationRejected(ErrorCode.REDIRECT_DESTINATION_REJECTED)
            assert net.state_now() == before


@pytest.mark.parametrize("attachment, allowed", [("", True), ("&fremd=1", False), ("&client_id=ClassicWeb", False)])
def test_a4_only_exact_the_returnurl_from_a3(net, attachment, allowed):
    destination = A3_FORM["ReturnUrl"] + attachment
    net.server.route("POST", "paul-dsf.uni-paderborn.de", "/IdentityServer/Account/Login", status=302,
                      header={"Location": destination})
    with net.client.send("POST", A3_URL, form=A3_FORM) as reply:  # D554: to the A2 URL with its query ReturnUrl
        before = net.state_now()
        result = net.client.redirect(reply)
    if allowed:
        assert isinstance(result, Reply) and result.rule == "A4"
        result.close()
        assert net.server.requests[-1].path == destination
    else:
        assert result == DestinationRejected(ErrorCode.REDIRECT_DESTINATION_REJECTED)
        assert net.state_now() == before
