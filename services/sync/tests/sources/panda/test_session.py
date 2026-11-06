import pytest

from helpers.panda_routes import HOST, PANDA, page
from helpers.testserver import Route
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.session import Session


def test_login_once_and_secrets(panda, net):
    u, r = panda
    s = Session(u)
    s.login()
    assert s.profile_timezone == "Europa/Berlin"
    assert s.sesskey == r.secrets["SESSKEY"]
    assert all(u.register.contains(r.secrets[k]) for k in ("SESSKEY", "LOGINTOKEN"))
    assert sum(a.method == "POST" and a.path == "/login/index.php" for a in net.server.requests) == 1
    assert not any(a.path == "/my/" for a in net.server.requests)
    with pytest.raises(PandaError):
        s.login()
    assert sum(a.method == "POST" and a.path == "/login/index.php" for a in net.server.requests) == 1


@pytest.mark.parametrize("body,error", [
    ('<div class="confirmation">Your password has expired. Please change it now.</div>', ErrorCode.PASSWORD_EXPIRED),
    ('<div class="confirmation">Ihr Kennwort ist abgelaufen.</div>', ErrorCode.PASSWORD_EXPIRED),
    ('<form id="login"><div class="loginerrors">Fehler</div></form>', ErrorCode.LOGIN_FAILED),
    ('<p>Unbekannt</p>', ErrorCode.LOGIN_FAILED),
])
def test_p2_abort_without_follow_up_request(panda, net, body, error):
    u, r = panda
    r.login_reply = r.html(page("login", content=body))
    with pytest.raises(PandaError) as e:
        Session(u).login()
    assert e.value.error == error
    assert u.context.aborted == error
    assert len(net.server.requests) == 2


@pytest.mark.parametrize("text", ["Your password will expire in 3 days.", "Ihr Kennwort läuft in 3 Tagen ab."])
def test_p2_warning_goes_further(panda, net, text):
    u, r = panda
    r.login_reply = r.html(page("login", content=f'<div class="confirmation">{text}</div>'))
    Session(u).login()
    assert u.context.aborted is None
    assert net.server.requests[-1].path == "/my/courses.php"
    assert any(x.get("error") == "password_expiring" for x in net.log_lines())


def test_unknown_login_field_stops_before_p2(panda, net):
    u, r = panda
    r.login_form = r.login_form.replace('</form>', '<input name="rememberusername"></form>')
    with pytest.raises(PandaError) as e:
        Session(u).login()
    assert e.value.error == ErrorCode.LOGIN_FORM_UNKNOWN
    assert len(net.server.requests) == 1


def test_login_timeout_no_retry(panda, net, monkeypatch):
    u, r = panda
    r.login_reply = Route(delay=0.1)
    monkeypatch.setattr("upb_sync_core.net.client.DEFAULT_TIMEOUT", {"connect": .03, "read": .03, "write": .03, "pool": .03})
    with pytest.raises(PandaError) as e:
        Session(u).login()
    assert e.value.error == ErrorCode.LOGIN_FAILED
    assert len(net.server.requests) == 2


@pytest.mark.parametrize("reply", [{"error": True, "exception": {"errorcode": "servicerequireslogin"}},
                                    {"error": True, "exception": {"errorcode": "invalidsesskey"}}])
def test_ajax_session_loss(panda, net, reply):
    u, r = panda
    s = Session(u)
    s.login()
    r.functions["core_courseformat_get_state"] = reply
    with pytest.raises(PandaError) as e:
        s.ajax([("core_courseformat_get_state", {"courseid": 980001})])
    assert e.value.error == ErrorCode.SESSION_LOST
    assert u.context.aborted == ErrorCode.SESSION_LOST


def test_calendar_only_redirect_export_token_not_returned(panda, net):
    u, r = panda
    s = Session(u)
    s.login()
    payload = s.calendar_ics()
    assert payload.startswith(b"BEGIN:VCALENDAR")
    assert u.register.contains(r.secrets["AUTHTOKEN"])
    assert r.secrets["AUTHTOKEN"].encode() not in payload
    assert [a.method for a in net.server.requests[-3:]] == ["GET", "POST", "GET"]
    assert [x["rule"] for x in net.log_lines() if x.get("status")][-3:] == ["P8", "P9", "P10"]


def test_session_lost_redirect_not_followed(panda, net):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.set_role(980001, "student")
    net.server.route("GET", HOST, "/course/view.php", status=303, header={"Location": PANDA+"/login/index.php"})
    before = len(net.server.requests)
    with pytest.raises(PandaError) as e:
        s.page("/course/view.php?id=980001", "course", course=980001)
    assert e.value.error == ErrorCode.SESSION_LOST
    assert len(net.server.requests) == before+1


def test_unknown_export_token_stops_before_p10(panda, net):
    u,r=panda
    s=Session(u)
    s.login()
    net.server.route('POST',HOST,'/calendar/export.php',status=303,
                      header={'Location':PANDA+'/calendar/export_execute.php?userid=999001&authtoken=x&preset_what=all&preset_time=custom'})
    before=len(net.server.requests)
    with pytest.raises(PandaError):
        s.calendar_ics()
    assert len(net.server.requests)==before+2


@pytest.mark.parametrize("sesskey", ["[116, 111, 107, 237, 160, 189, 237, 184, 128]", "9", "1.5", "true", "null",
                                     '{"a": 1}'])
def test_sesskey_that_is_no_string_is_never_registered(panda, net, sesskey):
    """Review json-surrogate-check JSR-1: `M.cfg` is JSON; a sesskey that is no string ends the login and never
    reaches the register (as bytes it could avoid the JSON view's surrogate pair decoding)."""
    u, r = panda
    r.my = r.my.replace('"<SESSKEY>"', sesskey)
    remembered = []
    remember = u.register.remember
    u.register.remember = lambda val: (remembered.append(val), remember(val))[1]
    with pytest.raises(PandaError) as e:
        Session(u).login()
    assert e.value.error == ErrorCode.LOGIN_FAILED
    assert all(type(val) is str for val in remembered)
