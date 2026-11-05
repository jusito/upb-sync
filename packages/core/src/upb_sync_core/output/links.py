"""Emitted links according to spec.md §7.1.

Links to `*.uni-paderborn.de` and `*.upb.de` are only rebuilt canonically
(PANDA course, activity, discussion, `pluginfile.php` without query); all other
links there become „[Link entfernt]“. Links to other hosts stay unless
they contain a secret.
"""

import re
from urllib.parse import parse_qs, unquote, urlsplit

from upb_sync_core.secret.register import SecretRegister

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
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").lower().rstrip(".")
        _ = parts.port
    except ValueError:
        return REMOVED
    if parts.scheme.lower() not in ("http", "https") or not host:
        return REMOVED
    if parts.username is not None or parts.password is not None:
        return REMOVED
    if _is_uni(host):
        if host not in _PANDA_HOSTS:
            return REMOVED
        return _panda_canonical(parts.path, parts.query, register) or REMOVED
    return REMOVED if register.contains(url) else url


def replace_links(text: str, register: SecretRegister) -> str:
    """Replaces every URL in text or Markdown with its canonical form."""

    def replace(m: re.Match) -> str:
        url = m.group(0)
        rest = ""
        while url and url[-1] in _PUNCTUATION:
            url, rest = url[:-1], url[-1] + rest
        return canonical(url, register) + rest

    return _URL_IN_TEXT.sub(replace, text)
