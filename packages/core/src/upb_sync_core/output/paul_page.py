"""Value-free fingerprint of a PAUL page for the log field `page` (plan paul-c2-fingerprint, D540).

Only names from the fixed lists below and counts up to 999; everything else of the page becomes `other` or a count.
The lists come from the redacted material (HARs paul_fresh_login_2026-11-10, paul_cal_export,
pruefungsanmeldungen, pages under samples/live-2026-11-08/paul); the text markers are partly unconfirmed guesses.
"""

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

# `<!-- filename: <template>.htm -->` of the Datenlotsen templates, and the body class of the page
TEMPLATES = frozenset(("redirect_startpage_dispatch", "head", "foot", "currentevents", "external_pages", "week",
                       "month", "scheduler_export", "download_printed_files", "exam_registration"))
BODY_CLASSES = frozenset(("redirect", "currentevents", "external_pages", "week", "month", "scheduler_export",
                          "download_printed_files", "exam_registration"))
TITLES = {"Universität Paderborn": "upb", "CampusNet Login": "campusnet_login"}
IDS = frozenset(("sessionId", "wrapper", "logo", "cn_loginForm", "logIn_btn", "forgotPassword_btn", "important-notes",
                 "external-page-container", "pageContainer", "pageContent", "pageFoot", "exportForm", "Username",
                 "Password", "ReturnUrl", "CancelUrl", "RememberLogin", "login-button", "login-loading-modal"))
PROGRAMS = frozenset(("ACTION", "CHANGELANGUAGE", "CREATEACCOUNT", "EXAMREGISTRATION", "EXTERNALPAGES", "LOGINCHECK",
                      "LOGOUT", "LOSTPASS", "MLSSTART", "SCHEDULER", "SCHEDULER_EXPORT", "STARTPAGE_DISPATCH"))
ACTIONS = {"": "self", "/scripts/mgrqispi.dll": "/scripts/mgrqispi.dll",
           "/IdentityServer/Account/Login": "/IdentityServer/Account/Login"}
TYPES = frozenset(("html", "text", "xml", "json", "other", "none"))
SIZES = (("empty", 1), ("below_1k", 1024), ("below_4k", 4096), ("below_16k", 16384), ("below_64k", 65536),
         ("below_256k", 262144))
_TEXT_MARKERS = (("expired_text", r"abgelaufen|expired"),
                 ("denied_text", r"verweigert|denied|keine Berechtigung|nicht berechtigt"),
                 ("maintenance_text", r"Wartungsarbeiten|maintenance"),
                 ("error_text", r"Fehler"),
                 ("not_logged_in_text", r"nicht (?:mehr )?angemeldet|not logged in"))
MARKERS = frozenset(("location_script", "password_input", "session_first", "session_third", "session_anonymous",
                     *(name for name, _ in _TEXT_MARKERS)))
_LOCATION = re.compile(r"(?:window|document)\.location|location\.(?:href|replace|assign)")  # as paul_login._page_kind
_ANONYMOUS = "0" * 14 + "1"
_LISTS = {"templates": TEMPLATES, "ids": IDS, "programs": PROGRAMS, "actions": frozenset(ACTIONS.values())}
_COUNTS = ("other_ids", "forms", "scripts", "iframes", "refresh_metas")
KEYS = ("size", "type", "templates", "body", "title", "ids", "other_ids", "programs", "actions", "markers", "forms",
        "scripts", "iframes", "refresh_metas")
_MAXIMUM = 999


def _known(names, allowed) -> list:
    return sorted({n if n in allowed else "other" for n in names})


def _type(content_type) -> str:
    if not content_type:
        return "none"
    kind = content_type.split(";")[0].strip().lower()
    if kind == "text/html":
        return "html"
    if kind == "text/plain":
        return "text"
    if kind.endswith(("/xml", "+xml")):
        return "xml"
    return "json" if kind == "application/json" else "other"


def _action(form) -> str:
    try:
        target = urlsplit(form.get("action", ""))
    except ValueError:  # PCF-R1: a malformed target (e.g. `https://[x/`) is just another target
        return "other"
    return "other" if target.scheme or target.netloc else ACTIONS.get(target.path, "other")


def fingerprint(text: str, content_type, *, session=None, third=None) -> dict:
    """`session`/`third`: the first and third ARGUMENTS number of C1; only whether they occur, never the value."""
    text = text.encode("utf-8", "replace").decode("utf-8")  # PCF-R1: lone surrogates would stop the parser
    size = len(text.encode("utf-8"))
    soup = BeautifulSoup(text, "html.parser")
    ids = [t.get("id") for t in soup.find_all(id=True)]
    words = soup.get_text(" ")
    programs = re.findall(r"PRGNAME=([A-Za-z0-9_]+)", text)
    programs += [t.get("value", "") for t in soup.select('input[name="PRGNAME"]')]
    body = soup.body.get("class") if soup.body else None
    title = soup.title.get_text(strip=True) if soup.title else None
    markers = [name for name, pattern in _TEXT_MARKERS if re.search(pattern, words, re.I)]
    markers += ["location_script"] if _LOCATION.search(text) else []
    markers += ["password_input"] if soup.select('input[type="password" i]') else []
    for name, number in (("session_first", session), ("session_third", third), ("session_anonymous", _ANONYMOUS)):
        if number and number in text:
            markers.append(name)
    return {
        "size": next((name for name, limit in SIZES if size < limit), "larger"),
        "type": _type(content_type),
        "templates": _known(re.findall(r"filename:\s*([^\s>]+?)\.htm\b", text), TEMPLATES),
        "body": "none" if not body else body[0] if len(body) == 1 and body[0] in BODY_CLASSES else "other",
        "title": "none" if title is None else TITLES.get(title, "other"),
        "ids": sorted({i for i in ids if i in IDS}),
        "other_ids": min(sum(i not in IDS for i in ids), _MAXIMUM),
        "programs": _known(programs, PROGRAMS),
        "actions": sorted({_action(f) for f in soup.find_all("form")}),
        "markers": sorted(set(markers)),
        "forms": min(len(soup.find_all("form")), _MAXIMUM),
        "scripts": min(len(soup.find_all("script")), _MAXIMUM),
        "iframes": min(len(soup.find_all("iframe")), _MAXIMUM),
        "refresh_metas": min(sum(str(m.get("http-equiv", "")).lower() == "refresh"
                                 for m in soup.find_all("meta")), _MAXIMUM),
    }


def _list(value, allowed) -> bool:
    return (isinstance(value, list) and all(isinstance(v, str) and v in allowed for v in value)
            and value == sorted(set(value)))


def valid(page) -> bool:
    """Log checker of `page`: exactly the keys, every value from its fixed list or a count 0–999."""
    if not isinstance(page, dict) or tuple(page) != KEYS:
        return False
    single = {"size": {name for name, _ in SIZES} | {"larger"}, "type": TYPES, "body": BODY_CLASSES | {"other", "none"},
               "title": {*TITLES.values(), "other", "none"}}
    return (all(isinstance(page[k], str) and page[k] in allowed for k, allowed in single.items())  # PCF-R2: str first
            and all(_list(page[k], allowed | {"other"}) for k, allowed in _LISTS.items() if k != "ids")
            and _list(page["ids"], IDS) and _list(page["markers"], MARKERS)
            and all(type(page[k]) is int and 0 <= page[k] <= _MAXIMUM for k in _COUNTS))
