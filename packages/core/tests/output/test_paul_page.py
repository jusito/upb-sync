"""Value-free fingerprint of a PAUL page (plan paul-c2-fingerprint, D540): only fixed names and small counts."""

import io
import json
import secrets
from pathlib import Path

import pytest

from upb_sync_core.output.log import Log, LogFieldInadmissible
from upb_sync_core.output.paul_page import fingerprint, valid
from upb_sync_core.secret.register import SecretRegister

FIXTURES = Path(__file__).resolve().parents[4] / "tests/fixtures/paul"


def _session():
    return "".join(secrets.choice("123456789") for _ in range(15))


def _fixture(name, session):
    return (FIXTURES / name).read_text(encoding="utf-8").replace("{{SESSIONNO}}", session)


def test_dispatch_page_as_observed():
    """Structure of redirect_startpage_dispatch.htm (redacted HAR paul_fresh_login_2026-11-10 #54)."""
    session, third = _session(), _session()
    page = fingerprint(_fixture("dispatch.html", session), "text/html", session=session, third=third)
    assert valid(page)
    assert page == {"size": "below_4k", "type": "html", "templates": ["redirect_startpage_dispatch"],
                    "body": "redirect", "title": "none", "ids": ["sessionId", "wrapper"], "other_ids": 0,
                    "programs": ["MLSSTART"], "actions": [], "markers": ["location_script", "session_first"],
                    "forms": 0, "scripts": 1, "iframes": 0, "refresh_metas": 0}


def test_start_page_without_session_id():
    session = _session()
    page = fingerprint(_fixture("mlsstart.html", session), "text/html; charset=utf-8", session=session,
                       third="0" * 15)
    assert (page["templates"], page["body"], page["programs"], page["markers"]) == (
        ["currentevents"], "currentevents", ["STARTPAGE_DISPATCH"], ["session_first"])


def test_login_form_page():
    page = fingerprint(_fixture("login.html", _session()), "text/html")
    assert page["actions"] == ["self"] and page["markers"] == ["password_input"] and page["forms"] == 1
    assert page["title"] == "campusnet_login" and page["other_ids"] == 0
    assert page["ids"] == ["CancelUrl", "Password", "RememberLogin", "ReturnUrl", "Username", "login-button"]


def test_c1_reply_without_session_markers():
    page = fingerprint("<html>  <header>\r\n\r\n</header>    <body> </body>  </html>\r\n\r\n", "text/html")
    assert page == {"size": "below_1k", "type": "html", "templates": [], "body": "none", "title": "none",
                    "ids": [], "other_ids": 0, "programs": [], "actions": [], "markers": [], "forms": 0,
                    "scripts": 0, "iframes": 0, "refresh_metas": 0}


@pytest.mark.parametrize("length,size", [(0, "empty"), (1023, "below_1k"), (1024, "below_4k"), (4096, "below_16k"),
                                         (70000, "below_256k"), (300000, "larger")])
def test_size_class(length, size):
    assert fingerprint("x" * length, None)["size"] == size


@pytest.mark.parametrize("content_type,kind", [(None, "none"), ("text/html", "html"), ("TEXT/HTML; charset=x", "html"),
                                               ("text/plain", "text"), ("application/xhtml+xml", "xml"),
                                               ("application/json", "json"), ("image/png", "other")])
def test_content_type(content_type, kind):
    assert fingerprint("", content_type)["type"] == kind


@pytest.mark.parametrize("text,marker", [
    ("<p>Ihre Sitzung ist abgelaufen.</p>", "expired_text"),
    ("<p>Zugriff verweigert</p>", "denied_text"),
    ("<p>Aufgrund von Wartungsarbeiten</p>", "maintenance_text"),
    ("<p>Es ist ein Fehler aufgetreten</p>", "error_text"),
    ("<p>Sie sind nicht angemeldet</p>", "not_logged_in_text"),
    ("<p>000000000000001</p>", "session_anonymous"),
    ('<input type="password" name="pw">', "password_input"),
    ("<script>document.location='x'</script>", "location_script")])
def test_markers(text, marker):
    assert marker in fingerprint(text, "text/html", session="1" * 15, third="2" * 15)["markers"]


def test_session_markers_compare_without_the_value():
    session, third = _session(), _session()
    page = fingerprint(f"<a href='/scripts/mgrqispi.dll?PRGNAME=MLSSTART&ARGUMENTS=-N{third},-N000434,'>x</a>",
                       "text/html", session=session, third=third)
    assert page["markers"] == ["session_third"]


NAME, OTHER_NAME = "Mustermann", "Erika"


def _personal_page(session, query):
    return (f"<!-- filename: {NAME.lower()}.htm --><html><head><title>{NAME} {session}</title></head>"
            f"<body class='{NAME.lower()} x{session}'><div id='{NAME}'>{OTHER_NAME} {NAME}</div>"
            f"<div id='sessionId-{session}'>{session}</div><span id='link{session}'></span>"
            f"<form action='/scripts/{NAME}.dll?{query}' method='post'><input name='u' value='{NAME}'></form>"
            f"<form action='https://evil.example/{session}'></form>"
            f"<a href='/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME={NAME.upper()}&{query}'>{NAME}</a>"
            f"<input name='PRGNAME' value='{OTHER_NAME.upper()}_{session}'><iframe src='/{NAME}'></iframe>"
            f"<meta http-equiv='refresh' content='0; URL=/x?{query}'></body></html>")


def test_personal_text_never_reaches_the_log():
    session, third = _session(), _session()
    query = f"ARGUMENTS=-N{session},-N000434,-N{third}&code={secrets.token_urlsafe(12)}"
    page = fingerprint(_personal_page(session, query), "text/html", session=session, third=third)
    assert valid(page)
    assert (page["templates"], page["body"], page["title"], page["ids"], page["programs"], page["actions"]) == (
        ["other"], "other", "other", [], ["other"], ["other"])
    assert page["other_ids"] == 3 and page["forms"] == 2 and page["iframes"] == 1 and page["refresh_metas"] == 1
    assert {"session_first", "session_third"} <= set(page["markers"])
    register, stderr = SecretRegister(), io.StringIO()
    log = Log.only_stderr(register, strict=True, stderr=stderr)
    log.event(source="paul", step="paul_page", comparison="c2_session_id_missing", page=page)
    text = stderr.getvalue() + json.dumps(page, ensure_ascii=False)
    for value in (NAME, NAME.lower(), NAME.upper(), OTHER_NAME, OTHER_NAME.upper(), session, third, query,
                  "ARGUMENTS", "evil", "code="):
        assert value not in text, value
    assert "page={" in stderr.getvalue()


@pytest.mark.parametrize("change", [
    {"title": "Mustermann"}, {"templates": ["mustermann"]}, {"ids": ["Mustermann"]}, {"programs": ["MUSTERMANN"]},
    {"actions": ["/x"]}, {"markers": ["x"]}, {"forms": -1}, {"forms": 1000}, {"forms": True}, {"size": "1234"},
    {"ids": ["wrapper", "sessionId"]}, {"ids": ["wrapper", "wrapper"]}, {"extra": 1}, "drop"])
def test_log_rejects_anything_outside_the_lists(change):
    page = fingerprint("", "text/html")
    if change == "drop":
        page.pop("forms")
    else:
        page.update(change)
    assert not valid(page)
    log = Log.only_stderr(SecretRegister(), strict=True, stderr=io.StringIO())
    with pytest.raises(LogFieldInadmissible):
        log.event(step="paul_page", page=page)
    assert not valid("text") and not valid(None)


# Review round 1 (PCF-R1): the fingerprint is total; a malformed page never replaces the failed check.
@pytest.mark.parametrize("action", ["https://[invalid/", "http://[::1", "//[x", "https://a:99999999/", "[", ":"])
def test_malformed_form_target_is_other(action):
    page = fingerprint(f'<form action="{action}"></form>', "text/html")
    assert valid(page) and page["actions"] == ["other"]


_PIECES = ("<", ">", "</", "<!", "<![CDATA[", "<!--", "-->", "<?", "&", "&#", "&#x110000;", "&#0;", "&amp", "\x00",
           "\ud800", "�", "'", '"', "=", " ", "\n", "form", "action", "id", "class", "title", "body", "meta",
           "http-equiv", "refresh", "input", "type", "password", "PRGNAME=", "filename:", ".htm", "https://[", "//",
           "?", "#", "script", "iframe", "sessionId", "value", "name", "Fehler", "0" * 14 + "1", "[", "]", ":")


def test_fingerprint_never_raises_on_malformed_input():
    import random
    chance = random.Random(540)
    for _ in range(3000):
        text = "".join(chance.choice(_PIECES) for _ in range(chance.randrange(0, 60)))
        page = fingerprint(text, chance.choice((None, "", ";", "text/html", "x/y+xml; a=b", "\x00")),
                           session=chance.choice((None, "", "1" * 15)), third=chance.choice((None, "2" * 15)))
        assert valid(page), text


# Review round 1 (PCF-R2): wrong types of single values are rejected, not raised.
@pytest.mark.parametrize("key", ["size", "type", "body", "title"])
@pytest.mark.parametrize("wrong", [[], {}, ["html"], None, 1])
def test_checker_rejects_wrong_single_value_types(key, wrong):
    page = fingerprint("", "text/html")
    page[key] = wrong
    assert valid(page) is False
    log = Log.only_stderr(SecretRegister(), strict=True, stderr=io.StringIO())
    with pytest.raises(LogFieldInadmissible):
        log.event(step="paul_page", page=page)


@pytest.mark.parametrize("key", ["templates", "ids", "programs", "actions", "markers"])
@pytest.mark.parametrize("wrong", [[[]], [{}], "other", None, [1]])
def test_checker_rejects_wrong_list_items(key, wrong):
    page = fingerprint("", "text/html")
    page[key] = wrong
    assert valid(page) is False
