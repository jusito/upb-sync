"""Laufzustand, gegen den die Policy ihre Bedingungen auswertet (Plan §2.2).

Der Kontext hält nur Fakten, die die Adapter liefern (Rolle, A1, Präferenzen,
Herkunft von Links, PAUL-Sitzung, yt-dlp-Aufruf) und was der Client gesendet
hat. Er berechnet die P6-Sperrbedingung (Policy §3.2), startet yt-dlp-Aufrufe
und verbraucht clientgebundene Y3-Redirectnachweise gegen den tatsächlichen Request.
"""

import itertools
import re
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import parse_qs, urlsplit
from weakref import WeakKeyDictionary

import httpx

from panda_sync.output.errors import ErrorCode
from panda_sync.net import rules


class Role(StrEnum):
    STUDENT = "studierend"
    TEACHING = "lehrend"
    UNCLEAR = "unklar"


@dataclass(frozen=True)
class Origin:
    """In welcher Antwort ein Link stand."""

    rule: str | None = None
    kurs: int | None = None
    call: int | None = None
    video: str | None = None


@dataclass(frozen=True)
class Provenance:
    """Weiterleitung: `regel` der Antwort, `art` location|refresh|js, `kette` = Startregel."""

    rule: str
    kind: str
    chain: str
    hop: int


@dataclass(frozen=True)
class Call:
    id: int
    video: str
    kurs: int
    start_url: str


@dataclass(frozen=True, repr=False)
class _Y3Redirect:
    """Nur für den nächsten unveränderten Y3-Request im ausstellenden Client."""

    client: object
    call: Call
    quelle: object
    destination: str
    provenance: Provenance
    headers: tuple[tuple[str, str], ...]


class YtDlpRejected(Exception):
    """Start eines yt-dlp-Aufrufs nicht erlaubt. Trägt keinen Text."""


_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_PANDA_RULES = frozenset(f"P{i}" for i in range(1, 14))


def normalize(url: str) -> str:
    """Form, in der der Request gesendet wird: `:443` entfällt, ein Fragment wird nie gesendet."""
    return str(httpx.URL(url).copy_with(fragment=None))


def video_id(url: str) -> str | None:
    """Video-ID eines Einzelvideo-Links (`watch?v=`, `/embed/<id>`, `youtu.be/<id>`)."""
    try:
        teile = urlsplit(url)
    except ValueError:
        return None
    host = (teile.hostname or "").lower()
    if teile.scheme != "https" or host not in rules.HOSTS_YOUTUBE:
        return None
    if host == "youtu.be":
        candidate = teile.path.removeprefix("/")
    elif teile.path == "/watch":
        values = parse_qs(teile.query).get("v", [])
        candidate = values[0] if len(values) == 1 else ""
    elif teile.path.startswith("/embed/"):
        candidate = teile.path.removeprefix("/embed/")
    else:
        return None
    return candidate if _VIDEO_ID.fullmatch(candidate) else None


def _is_false(val) -> bool:
    return val is None or val is False or val in (0, "0", "")


class Context:
    def __init__(self) -> None:
        self._roles: dict[int, Role] = {}
        self._cm: dict[int, int] = {}
        self._cm_type: dict[int, str] = {}
        self._a1: set[int] = set()
        self._preference_ok = False
        self._links: dict[str, set[Origin]] = {}
        self._paul_session: str | None = None
        self._a4_destination: str | None = None
        self._call: Call | None = None
        self._call_ids = itertools.count(1)
        self._abort: ErrorCode | None = None
        self._sent: Counter = Counter()
        self._y3_replies = WeakKeyDictionary()
        self._y3_redirect: _Y3Redirect | None = None

    def _consume_y3_redirect(self, client, request, kurs, provenance) -> bool:
        proof, self._y3_redirect = self._y3_redirect, None
        return bool(proof is not None and proof.client is client
                    and proof.call == self._call and provenance == proof.provenance
                    and not proof.quelle.closed
                    and (kurs is None or kurs == proof.call.kurs)
                    and request.method == "GET" and not request.content
                    and str(request.url) == proof.destination
                    and tuple((n, v) for n, v in request.headers.items() if n != "host") == proof.headers)

    # Rolle und Kursbindung
    def set_role(self, kurs: int, role: Role) -> None:
        self._roles[kurs] = Role(role)

    def role(self, kurs: int | None) -> Role | None:
        return self._roles.get(kurs) if kurs is not None else None

    def assign_cm(self, cmid: int, kurs: int, typ: str | None = None) -> None:
        """Adapterfakt aus `core_courseformat_get_state`: Modul, Kurs und technischer Typ (`module`)."""
        self._cm[cmid] = kurs
        if typ is not None:
            self._cm_type[cmid] = typ
        else:
            self._cm_type.pop(cmid, None)

    def course_of_cm(self, cmid: int) -> int | None:
        return self._cm.get(cmid)

    def type_of_cm(self, cmid: int) -> str | None:
        return self._cm_type.get(cmid)

    def set_a1(self, cmid: int) -> None:
        self._a1.add(cmid)

    def a1_fulfilled(self, cmid: int) -> bool:
        return cmid in self._a1

    # P6-Sperrbedingung, request-policy.md §3.2
    def set_preferences(self, useexperimentalui, displaymode) -> None:
        ux_from = _is_false(useexperimentalui)
        dm_ok = displaymode is None or str(displaymode) != "4"
        self._preference_ok = ux_from and dm_ok

    @property
    def preference_ok(self) -> bool:
        return self._preference_ok

    # Herkunft von Links
    def remember_link(self, url: str, herkunft: Origin) -> None:
        self._links.setdefault(normalize(url), set()).add(herkunft)

    def origins(self, url: str) -> tuple[Origin, ...]:
        try:
            return tuple(self._links.get(normalize(url), ()))
        except httpx.InvalidURL:
            return ()

    # PAUL
    def set_paul_session(self, number: str) -> None:
        if not re.fullmatch(r"[0-9]{15}", number):
            raise ValueError("Sitzungsnummer muss 15 Ziffern haben")
        self._paul_session = number

    @property
    def paul_session(self) -> str | None:
        return self._paul_session

    # PAUL-Login: A4 ist genau die ReturnUrl, die A3 gesendet hat (Policy §2.3)
    def bind_a4(self, url: str) -> None:
        self._a4_destination = normalize(url)

    @property
    def a4_destination(self) -> str | None:
        return self._a4_destination

    # yt-dlp
    def start_ytdlp(self, start_url: str, kurs: int) -> Call:
        if self._call is not None or self._abort is not None:
            raise YtDlpRejected
        video = video_id(start_url)
        if video is None or self.role(kurs) is not Role.STUDENT:
            raise YtDlpRejected
        if not any(h.kurs == kurs and h.rule in _PANDA_RULES for h in self.origins(start_url)):
            raise YtDlpRejected
        self._call = Call(next(self._call_ids), video, kurs, f"https://www.youtube.com/watch?v={video}")
        return self._call

    def stop_ytdlp(self, call: Call) -> None:
        for url in list(self._links):
            rest = {h for h in self._links[url] if h.call != call.id}
            if rest:
                self._links[url] = rest
            else:
                del self._links[url]
        if self._call == call:
            self._call = None
            self._y3_replies.clear()
            self._y3_redirect = None

    @property
    def current_call(self) -> Call | None:
        return self._call

    # Abbruch (D35, N-18)
    def abort(self, error: ErrorCode) -> None:
        if self._abort is None:
            self._abort = ErrorCode(error)

    @property
    def aborted(self) -> ErrorCode | None:
        return self._abort

    # Gesendete Requests (Login-Zähler, P13 je Kurs)
    def record(self, rule_id: str, kurs: int | None) -> None:
        self._sent[(rule_id, None)] += 1
        if kurs is not None:
            self._sent[(rule_id, kurs)] += 1

    def count_sent(self, rule_id: str, kurs: int | None = None) -> int:
        return self._sent[(rule_id, kurs)]
