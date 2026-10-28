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

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.netz import regeln


class Rolle(StrEnum):
    STUDIEREND = "studierend"
    LEHREND = "lehrend"
    UNKLAR = "unklar"


@dataclass(frozen=True)
class Herkunft:
    """In welcher Antwort ein Link stand."""

    regel: str | None = None
    kurs: int | None = None
    aufruf: int | None = None
    video: str | None = None


@dataclass(frozen=True)
class Ursprung:
    """Weiterleitung: `regel` der Antwort, `art` location|refresh|js, `kette` = Startregel."""

    regel: str
    art: str
    kette: str
    sprung: int


@dataclass(frozen=True)
class Aufruf:
    id: int
    video: str
    kurs: int
    start_url: str


@dataclass(frozen=True, repr=False)
class _Y3Weiterleitung:
    """Nur für den nächsten unveränderten Y3-Request im ausstellenden Client."""

    client: object
    aufruf: Aufruf
    quelle: object
    ziel: str
    ursprung: Ursprung
    headers: tuple[tuple[str, str], ...]


class YtDlpAbgelehnt(Exception):
    """Start eines yt-dlp-Aufrufs nicht erlaubt. Trägt keinen Text."""


_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_PANDA_REGELN = frozenset(f"P{i}" for i in range(1, 14))


def normalisiere(url: str) -> str:
    """Form, in der der Request gesendet wird: `:443` entfällt, ein Fragment wird nie gesendet."""
    return str(httpx.URL(url).copy_with(fragment=None))


def video_id(url: str) -> str | None:
    """Video-ID eines Einzelvideo-Links (`watch?v=`, `/embed/<id>`, `youtu.be/<id>`)."""
    try:
        teile = urlsplit(url)
    except ValueError:
        return None
    host = (teile.hostname or "").lower()
    if teile.scheme != "https" or host not in regeln.HOSTS_YOUTUBE:
        return None
    if host == "youtu.be":
        kandidat = teile.path.removeprefix("/")
    elif teile.path == "/watch":
        werte = parse_qs(teile.query).get("v", [])
        kandidat = werte[0] if len(werte) == 1 else ""
    elif teile.path.startswith("/embed/"):
        kandidat = teile.path.removeprefix("/embed/")
    else:
        return None
    return kandidat if _VIDEO_ID.fullmatch(kandidat) else None


def _ist_falsch(wert) -> bool:
    return wert is None or wert is False or wert in (0, "0", "")


class Kontext:
    def __init__(self) -> None:
        self._rollen: dict[int, Rolle] = {}
        self._cm: dict[int, int] = {}
        self._cm_typ: dict[int, str] = {}
        self._a1: set[int] = set()
        self._praeferenz_ok = False
        self._links: dict[str, set[Herkunft]] = {}
        self._paul_sitzung: str | None = None
        self._a4_ziel: str | None = None
        self._aufruf: Aufruf | None = None
        self._aufruf_ids = itertools.count(1)
        self._abbruch: Fehler | None = None
        self._gesendet: Counter = Counter()
        self._y3_antworten = WeakKeyDictionary()
        self._y3_weiterleitung: _Y3Weiterleitung | None = None

    def _verbrauche_y3_weiterleitung(self, client, request, kurs, ursprung) -> bool:
        nachweis, self._y3_weiterleitung = self._y3_weiterleitung, None
        return bool(nachweis is not None and nachweis.client is client
                    and nachweis.aufruf == self._aufruf and ursprung == nachweis.ursprung
                    and not nachweis.quelle.geschlossen
                    and (kurs is None or kurs == nachweis.aufruf.kurs)
                    and request.method == "GET" and not request.content
                    and str(request.url) == nachweis.ziel
                    and tuple((n, v) for n, v in request.headers.items() if n != "host") == nachweis.headers)

    # Rolle und Kursbindung
    def setze_rolle(self, kurs: int, rolle: Rolle) -> None:
        self._rollen[kurs] = Rolle(rolle)

    def rolle(self, kurs: int | None) -> Rolle | None:
        return self._rollen.get(kurs) if kurs is not None else None

    def ordne_cm_zu(self, cmid: int, kurs: int, typ: str | None = None) -> None:
        """Adapterfakt aus `core_courseformat_get_state`: Modul, Kurs und technischer Typ (`module`)."""
        self._cm[cmid] = kurs
        if typ is not None:
            self._cm_typ[cmid] = typ
        else:
            self._cm_typ.pop(cmid, None)

    def kurs_von_cm(self, cmid: int) -> int | None:
        return self._cm.get(cmid)

    def typ_von_cm(self, cmid: int) -> str | None:
        return self._cm_typ.get(cmid)

    def setze_a1(self, cmid: int) -> None:
        self._a1.add(cmid)

    def a1_erfuellt(self, cmid: int) -> bool:
        return cmid in self._a1

    # P6-Sperrbedingung, request-policy.md §3.2
    def setze_praeferenzen(self, useexperimentalui, displaymode) -> None:
        ux_aus = _ist_falsch(useexperimentalui)
        dm_ok = displaymode is None or str(displaymode) != "4"
        self._praeferenz_ok = ux_aus and dm_ok

    @property
    def praeferenz_ok(self) -> bool:
        return self._praeferenz_ok

    # Herkunft von Links
    def merke_link(self, url: str, herkunft: Herkunft) -> None:
        self._links.setdefault(normalisiere(url), set()).add(herkunft)

    def herkuenfte(self, url: str) -> tuple[Herkunft, ...]:
        try:
            return tuple(self._links.get(normalisiere(url), ()))
        except httpx.InvalidURL:
            return ()

    # PAUL
    def setze_paul_sitzung(self, nummer: str) -> None:
        if not re.fullmatch(r"[0-9]{15}", nummer):
            raise ValueError("Sitzungsnummer muss 15 Ziffern haben")
        self._paul_sitzung = nummer

    @property
    def paul_sitzung(self) -> str | None:
        return self._paul_sitzung

    # PAUL-Login: A4 ist genau die ReturnUrl, die A3 gesendet hat (Policy §2.3)
    def binde_a4(self, url: str) -> None:
        self._a4_ziel = normalisiere(url)

    @property
    def a4_ziel(self) -> str | None:
        return self._a4_ziel

    # yt-dlp
    def starte_ytdlp(self, start_url: str, kurs: int) -> Aufruf:
        if self._aufruf is not None or self._abbruch is not None:
            raise YtDlpAbgelehnt
        video = video_id(start_url)
        if video is None or self.rolle(kurs) is not Rolle.STUDIEREND:
            raise YtDlpAbgelehnt
        if not any(h.kurs == kurs and h.regel in _PANDA_REGELN for h in self.herkuenfte(start_url)):
            raise YtDlpAbgelehnt
        self._aufruf = Aufruf(next(self._aufruf_ids), video, kurs, f"https://www.youtube.com/watch?v={video}")
        return self._aufruf

    def beende_ytdlp(self, aufruf: Aufruf) -> None:
        for url in list(self._links):
            rest = {h for h in self._links[url] if h.aufruf != aufruf.id}
            if rest:
                self._links[url] = rest
            else:
                del self._links[url]
        if self._aufruf == aufruf:
            self._aufruf = None
            self._y3_antworten.clear()
            self._y3_weiterleitung = None

    @property
    def aktueller_aufruf(self) -> Aufruf | None:
        return self._aufruf

    # Abbruch (D35, N-18)
    def abbrechen(self, fehler: Fehler) -> None:
        if self._abbruch is None:
            self._abbruch = Fehler(fehler)

    @property
    def abgebrochen(self) -> Fehler | None:
        return self._abbruch

    # Gesendete Requests (Login-Zähler, P13 je Kurs)
    def vermerke(self, regel_id: str, kurs: int | None) -> None:
        self._gesendet[(regel_id, None)] += 1
        if kurs is not None:
            self._gesendet[(regel_id, kurs)] += 1

    def anzahl_gesendet(self, regel_id: str, kurs: int | None = None) -> int:
        return self._gesendet[(regel_id, kurs)]
