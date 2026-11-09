from urllib.parse import parse_qs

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
def test_sesskey_no_string_is_never_registered(panda, net, sesskey):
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


# SCH12 (plan scheduler §5.2; D194): a refused login is login_refused, the cause stays open.

REFUSED = PANDA + "/login/index.php?loginredirect=1"


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("location", [REFUSED, "/login/index.php?loginredirect=1", "/login/index.php", PANDA + "/login/index.php"])
def test_p2_redirect_to_the_login_page_is_refused_without_follow_up(panda, net, status, location):
    u, r = panda
    r.login_reply = Route(status=status, header={"Location": location})
    with pytest.raises(PandaError) as e:
        Session(u).login()
    assert e.value.error == ErrorCode.LOGIN_REFUSED
    assert u.context.aborted == ErrorCode.LOGIN_REFUSED
    assert len(net.server.requests) == 2  # P1 and P2, the redirect is never followed
    assert "loginredirect" not in "".join(f.read_text() for f in net.log_dir.iterdir())  # Location never logged


def _moodle(r, credentials, cause):
    """Moodle 4.5 answers wrong password, invalid logintoken and a failed LDAP bind alike (D194)."""
    def reply(request):
        form = parse_qs(request.body.decode())
        valid = (form.get("logintoken") == [r.secrets["LOGINTOKEN"]] and form.get("password") == [credentials[1]]
                 and cause != "ldap_down")
        return Route(status=303, header={"Location": PANDA + ("/login/index.php?testsession=999001" if valid else
                                                              "/login/index.php?loginredirect=1")})
    return reply


@pytest.mark.parametrize("cause", ["wrong_password", "invalid_logintoken", "ldap_down"])
def test_every_refusal_cause_gives_the_same_code_never_wrong_credentials(panda, net, cause):
    u, r = panda
    right = u.credentials.user_password if cause != "wrong_password" else "another-password"
    if cause == "invalid_logintoken":
        r.login_form = r.login_form.replace("<LOGINTOKEN>", "0" * 24)
    r.server.routes[("POST", HOST, "/login/index.php")] = _moodle(r, (u.credentials.user, right), cause)
    with pytest.raises(PandaError) as e:
        Session(u).login()
    assert e.value.error == ErrorCode.LOGIN_REFUSED
    assert not any(c.value in ("credentials_wrong", "credentials_rejected") for c in ErrorCode)
    assert len(net.server.requests) == 2


def test_moodle_mock_accepts_the_right_login(panda, net):
    u, r = panda
    r.server.routes[("POST", HOST, "/login/index.php")] = _moodle(
        r, (u.credentials.user, u.credentials.user_password), "none")
    Session(u).login()
    assert u.context.aborted is None


@pytest.mark.parametrize("reply", [
    Route(status=303, header={"Location": PANDA + "/login/other.php"}),
    Route(status=303, header={"Location": PANDA + "/my/index.php?x=1"}),
    Route(status=303, header={"Location": "https://www.uni-paderborn.de/login/index.php"}),
    Route(status=303, header={"Location": "https://evil.example.org/login/index.php"}),
    Route(status=500), Route(status=503), Route(status=303),
])
def test_other_p2_answers_stay_login_failed(panda, net, reply):
    u, r = panda
    r.login_reply = reply
    with pytest.raises(PandaError) as e:
        Session(u).login()
    assert e.value.error == ErrorCode.LOGIN_FAILED


@pytest.mark.parametrize("body", ['<p>Wartung</p>', '', '<form id="other"></form>'])
def test_p2_unknown_page_stays_login_failed(panda, net, body):
    u, r = panda
    r.login_reply = r.html(page("login", content=body))
    with pytest.raises(PandaError) as e:
        Session(u).login()
    assert e.value.error == ErrorCode.LOGIN_FAILED


def test_p1_error_stays_login_failed(panda, net):
    u, r = panda
    r.server.routes[("GET", HOST, "/login/index.php")] = lambda request: Route(status=503)
    with pytest.raises(PandaError) as e:
        Session(u).login()
    assert e.value.error == ErrorCode.LOGIN_FAILED


# D470 (plan login-backoff): the child reports attempt, acceptance and refusal to the scheduler

@pytest.fixture
def notes(monkeypatch):
    import os
    from upb_sync import login_report
    read, write = os.pipe()
    monkeypatch.setenv(login_report.VARIABLE, str(write))
    os.set_blocking(read, False)

    def lines():
        try:
            return os.read(read, 4096).decode().splitlines()
        except BlockingIOError:
            return []
    yield lines
    os.close(read)
    os.close(write)


def test_login_reports_attempt_before_p2_and_accepted_at_the_end(panda, net, notes):
    u, r = panda
    sent = []
    original = u.client.send

    def send(method, url, **kwargs):
        sent.append((method, notes()))
        return original(method, url, **kwargs)
    u.client.send = send
    Session(u).login()
    assert sent[0] == ("GET", []) and sent[1] == ("POST", ["attempt panda"])  # noted before the credentials leave
    assert notes() == ["accepted panda"]


@pytest.mark.parametrize("reply", ["refused", "expired"])
def test_refused_and_expired_login_report_refused(panda, net, notes, reply):
    u, r = panda
    r.login_reply = (Route(status=303, header={"Location": REFUSED}) if reply == "refused" else
                     r.html(page("login", content='<div class="confirmation">Ihr Kennwort ist abgelaufen.</div>')))
    with pytest.raises(PandaError):
        Session(u).login()
    assert notes() == ["attempt panda", "refused panda"]


def test_failed_login_reports_only_the_attempt(panda, net, notes):
    u, r = panda
    r.login_reply = Route(status=503)
    with pytest.raises(PandaError):
        Session(u).login()
    assert notes() == ["attempt panda"]


def test_unknown_login_form_reports_nothing(panda, net, notes):
    u, r = panda
    r.login_form = r.login_form.replace('</form>', '<input name="rememberusername"></form>')
    with pytest.raises(PandaError):
        Session(u).login()
    assert notes() == []
