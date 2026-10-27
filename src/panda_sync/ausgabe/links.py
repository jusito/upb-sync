"""Ausgegebene Links nach spec.md §7.1.

Links auf `*.uni-paderborn.de` und `*.upb.de` werden nur kanonisch neu gebildet
(PANDA-Kurs, -Aktivität, -Diskussion, `pluginfile.php` ohne Query); alle anderen
Links dorthin werden zu „[Link entfernt]“. Links auf andere Hosts bleiben, außer
sie enthalten ein Secret.
"""

import re
from urllib.parse import parse_qs, unquote, urlsplit

from panda_sync.geheim.register import SecretRegister

ENTFERNT = "[Link entfernt]"
PANDA = "https://panda.uni-paderborn.de"
_PANDA_HOSTS = {"panda.uni-paderborn.de", "panda.upb.de"}
_UNI_DOMAINS = ("uni-paderborn.de", "upb.de")
_ZAHL = re.compile(r"[0-9]{1,18}")
_MOD_VIEW = re.compile(r"/mod/([a-z]{1,30})/view\.php")
_URL_IM_TEXT = re.compile(r"https?://[^\s<>()\[\]\"'`]+")
_SATZZEICHEN = ".,;:!?"


def _ist_uni(host: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in _UNI_DOMAINS)


def _eine_zahl(query: str, name: str) -> str | None:
    try:
        werte = parse_qs(query, keep_blank_values=True, strict_parsing=False)
    except ValueError:
        return None
    wert = werte.get(name)
    if not wert or len(wert) != 1 or not _ZAHL.fullmatch(wert[0]):
        return None
    return wert[0]


def _panda_kanonisch(pfad: str, query: str, register: SecretRegister) -> str | None:
    if pfad == "/course/view.php":
        n = _eine_zahl(query, "id")
        return f"{PANDA}/course/view.php?id={n}" if n else None
    if m := _MOD_VIEW.fullmatch(pfad):
        n = _eine_zahl(query, "id")
        return f"{PANDA}/mod/{m.group(1)}/view.php?id={n}" if n else None
    if pfad == "/mod/forum/discuss.php":
        n = _eine_zahl(query, "d")
        return f"{PANDA}/mod/forum/discuss.php?d={n}" if n else None
    if pfad.startswith("/pluginfile.php/"):
        segmente = unquote(pfad).split("/")
        if "//" in pfad or any(s in (".", "..") for s in segmente):
            return None
        if register.enthaelt(pfad) or register.enthaelt(unquote(pfad)):
            return None
        return PANDA + pfad
    return None


def kanonisch(url: str, register: SecretRegister) -> str:
    try:
        teile = urlsplit(url.strip())
        host = (teile.hostname or "").lower().rstrip(".")
        _ = teile.port
    except ValueError:
        return ENTFERNT
    if teile.scheme.lower() not in ("http", "https") or not host:
        return ENTFERNT
    if teile.username is not None or teile.password is not None:
        return ENTFERNT
    if _ist_uni(host):
        if host not in _PANDA_HOSTS:
            return ENTFERNT
        return _panda_kanonisch(teile.path, teile.query, register) or ENTFERNT
    return ENTFERNT if register.enthaelt(url) else url


def ersetze_links(text: str, register: SecretRegister) -> str:
    """Ersetzt jede URL in Text oder Markdown durch ihre kanonische Form."""

    def ersetze(m: re.Match) -> str:
        url = m.group(0)
        rest = ""
        while url and url[-1] in _SATZZEICHEN:
            url, rest = url[:-1], url[-1] + rest
        return kanonisch(url, register) + rest

    return _URL_IM_TEXT.sub(ersetze, text)
