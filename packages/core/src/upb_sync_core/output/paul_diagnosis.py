"""Scrubbed copy of PAUL's anonymous C2 page as a local diagnosis file (plan paul-c2-denied, D555).

Only for the page PAUL answers for the anonymous session without ours; the caller decides that by the D540
fingerprint. The scrub keeps visible text and structure and removes every value that could identify a session:
long digit runs (except the public anonymous sessions), values of hidden inputs and token-like fields or attributes,
the content of `#sessionId`, token-like query values and token-like string literals in scripts. The secret register
checks the result once more; a hit writes nothing.
"""

import os
import re
import stat
from pathlib import Path

from bs4 import BeautifulSoup

KEEP = 5  # newest diagnosis files kept
FOLDER = "paul"
PREFIX = "c2-anonymous-"
REMOVED = "[removed]"
_ANONYMOUS = ("0" * 14 + "1", "0" * 14 + "2")  # public anonymous sessions of PAUL (index.htm: de, en)
_RUN = re.compile(r"[0-9a-f]{16}")
_DIGITS = re.compile(r"[0-9]{8,}")
_TOKEN_NAME = re.compile(r"session|token|csrf|xsrf|nonce|state|secret|key|code|cnsc|verification|ticket", re.I)
_QUERY = re.compile(r"([?&;]|&amp;)([A-Za-z_.\-]*(?:session|token|csrf|nonce|state|code|key|ticket)[A-Za-z_.\-]*)="
                    r"[^&\"'\s<>#]*", re.I)
_LITERAL = re.compile(r"""(["'])((?:(?!\1).){0,2000}?)\1""", re.S)
_TOKEN_LIKE = re.compile(r"[A-Za-z0-9+/_=\-]{16,}")


def _digits(text: str) -> str:
    return _DIGITS.sub(lambda m: m.group(0) if m.group(0) in _ANONYMOUS else REMOVED, text)


def _literal(match: re.Match) -> str:
    body = match.group(2)
    if _DIGITS.search(body) and not all(d in _ANONYMOUS for d in _DIGITS.findall(body)) or _TOKEN_LIKE.search(body):
        return match.group(1) + REMOVED + match.group(1)
    return match.group(0)


def scrub(text: str) -> str:
    soup = BeautifulSoup(text.encode("utf-8", "replace").decode("utf-8"), "html.parser")
    for tag in soup.find_all(True):
        hidden = tag.name == "input" and str(tag.get("type", "")).lower() == "hidden"
        token_field = tag.name in ("input", "textarea", "select", "option") and _TOKEN_NAME.search(str(tag.get("name", "")))
        for name in list(tag.attrs):
            if name == "value" and (hidden or token_field):
                tag[name] = REMOVED
            elif name not in ("id", "class", "name", "type") and _TOKEN_NAME.search(name):
                tag[name] = REMOVED
        if tag.get("id") == "sessionId":
            tag.string = REMOVED
    for script in soup.find_all("script"):
        if script.string:
            script.string = _LITERAL.sub(_literal, script.string)
    return _digits(_QUERY.sub(lambda m: f"{m.group(1)}{m.group(2)}={REMOVED}", str(soup)))


def _rotate(folder: Path) -> None:
    files = [p for p in folder.iterdir() if p.name.startswith(PREFIX) and p.suffix == ".html" and not p.is_symlink()]
    files.sort(key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)
    for old in files[KEEP:]:
        old.unlink()


def keep_anonymous_page(logs: Path, run, text: str, register) -> Path | None:
    """Writes `logs/paul/c2-anonymous-<run>.html` (0600, folder 0700) once per run; None when nothing was written."""
    if not isinstance(run, str) or not _RUN.fullmatch(run):
        return None
    content = scrub(text)
    if register.contains(content):
        return None
    folder = Path(logs) / FOLDER
    try:
        os.makedirs(folder.parent, exist_ok=True)
        try:
            os.mkdir(folder, 0o700)
        except FileExistsError:
            pass
        if not stat.S_ISDIR(os.lstat(folder).st_mode):  # a symlink or a file in its place: write nothing
            return None
        path = folder / f"{PREFIX}{run}.html"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError:
        return None
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(content)
    _rotate(folder)
    return path
