"""Ausgegebene Links nach spec.md §7.1.

Links auf `*.uni-paderborn.de` und `*.upb.de` werden nur kanonisch neu gebildet
(PANDA-Kurs, -Aktivität, -Diskussion, `pluginfile.php` ohne Query); alle anderen
Links dorthin werden zu „[Link entfernt]“. Links auf andere Hosts bleiben, außer
sie enthalten ein Secret.
"""

import re
from urllib.parse import parse_qs, unquote, urlsplit

from panda_sync.secret.register import SecretRegister

REMOVED = "[Link entfernt]"
PANDA = "https://panda.uni-paderborn.de"
_PANDA_HOSTS = {"panda.uni-paderborn.de", "panda.upb.de"}
_UNI_DOMAINS = ("uni-paderborn.de", "upb.de")
_NUMBER = re.compile(r"[0-9]{1,18}")
_MOD_VIEW = re.compile(r"/mod/([a-z]{1,30})/view\.php")
_URL_IN_TEXT = re.compile(r"https?://[^\s<>()\[\]\"'`]+")
_PUNCTUATION = ".,;:!?"


def _is_uni(host: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in _UNI_DOMAINS)


def _single_number(query: str, name: str) -> str | None:
    try:
        values = parse_qs(query, keep_blank_values=True, strict_parsing=False)
    except ValueError:
        return None
    val = values.get(name)
    if not val or len(val) != 1 or not _NUMBER.fullmatch(val[0]):
        return None
    return val[0]


def _panda_canonical(path: str, query: str, register: SecretRegister) -> str | None:
    if path == "/course/view.php":
        n = _single_number(query, "id")
        return f"{PANDA}/course/view.php?id={n}" if n else None
    if m := _MOD_VIEW.fullmatch(path):
        n = _single_number(query, "id")
        return f"{PANDA}/mod/{m.group(1)}/view.php?id={n}" if n else None
    if path == "/mod/forum/discuss.php":
        n = _single_number(query, "d")
        return f"{PANDA}/mod/forum/discuss.php?d={n}" if n else None
    if path.startswith("/pluginfile.php/"):
        segments = unquote(path).split("/")
        if "//" in path or any(s in (".", "..") for s in segments):
            return None
        if register.contains(path) or register.contains(unquote(path)):
            return None
        return PANDA + path
    return None


def canonical(url: str, register: SecretRegister) -> str:
    try:
        teile = urlsplit(url.strip())
        host = (teile.hostname or "").lower().rstrip(".")
        _ = teile.port
    except ValueError:
        return REMOVED
    if teile.scheme.lower() not in ("http", "https") or not host:
        return REMOVED
    if teile.username is not None or teile.password is not None:
        return REMOVED
    if _is_uni(host):
        if host not in _PANDA_HOSTS:
            return REMOVED
        return _panda_canonical(teile.path, teile.query, register) or REMOVED
    return REMOVED if register.contains(url) else url


def replace_links(text: str, register: SecretRegister) -> str:
    """Ersetzt jede URL in Text oder Markdown durch ihre kanonische Form."""

    def replace(m: re.Match) -> str:
        url = m.group(0)
        rest = ""
        while url and url[-1] in _PUNCTUATION:
            url, rest = url[:-1], url[-1] + rest
        return canonical(url, register) + rest

    return _URL_IN_TEXT.sub(replace, text)
