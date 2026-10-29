"""State-Schema (Notizen §4) und atomares Schreiben über die Ablage.

Nur diese Felder: je Datei Quellpfad ohne Query, ETag, Größe, Last-Modified,
SHA-256 und lokaler Pfad; Quell-IDs mit Semesterzuordnung (`kurse`);
Abrufzeiten und Intervalle je Teilquelle (`abrufe`); Health-Kennzahlen und
zurückgestellte Löschungen; Zeit und Exit-Code der letzten Läufe.
A schreibt selbst nur `laeufe`.
"""

import json
import re
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime

from panda_sync.ablage.ablage import STATE, Ablage

VERSION = 1
DATEI = "state.json"
MAX_LAEUFE = 100
_SHA256 = re.compile(r"[0-9a-f]{64}")
_TEIL_FELDER = frozenset({"quellidentitaet", "quellpfad", "ziel", "etag", "gesamt", "laenge",
                         "vollstaendig", "version", "sha256", "format_id"})
_SPUR_FELDER = frozenset({"format_id", "groesse", "last_modified", "etag", "quellidentitaet"})
_VERSION_FELDER = frozenset({"groesse", "last_modified", "etag"})


def _pruefe_identitaet(wert):
    if wert is not None and (not isinstance(wert, str) or not _SHA256.fullmatch(wert)):
        raise ValueError("quellidentitaet")


def _pruefe_teile(teile):
    for teil in teile.values():
        if not isinstance(teil, dict) or set(teil) - _TEIL_FELDER:
            raise ValueError("Teil-Schema")
        _pruefe_identitaet(teil.get("quellidentitaet"))
        if "quellpfad" in teil and any(z in teil["quellpfad"] for z in "?#"):
            raise ValueError("Quellpfad ohne Query")
        if "version" in teil and (not isinstance(teil["version"], dict) or set(teil["version"]) - _VERSION_FELDER):
            raise ValueError("Teil-Version")


@dataclass
class DateiEintrag:
    quellpfad: str
    etag: str | None
    groesse: int | None
    last_modified: str | None
    sha256: str
    lokaler_pfad: str

    kodiert: bool = False
    spuren: list[dict] = field(default_factory=list)
    quellidentitaet: str | None = None
    quellinhalt_sha256: str | None = None

    def __post_init__(self) -> None:
        if "?" in self.quellpfad or "#" in self.quellpfad:
            raise ValueError("Quellpfad ohne Query")
        _pruefe_identitaet(self.quellidentitaet)
        if self.quellinhalt_sha256 is not None and (
            not isinstance(self.quellinhalt_sha256, str)
            or not _SHA256.fullmatch(self.quellinhalt_sha256)
            or self.kodiert is not True
            or re.fullmatch(r"vimp/m[1-9][0-9]*", self.quellpfad) is None
        ):
            raise ValueError("quellinhalt_sha256")
        for spur in self.spuren:
            if not isinstance(spur, dict) or set(spur) - _SPUR_FELDER:
                raise ValueError("Spur-Schema")
            _pruefe_identitaet(spur.get("quellidentitaet"))
        if not _SHA256.fullmatch(self.sha256):
            raise ValueError("sha256")


@dataclass
class Lauf:
    zeit: str
    exit_code: int


@dataclass
class State:
    dateien: list[DateiEintrag] = field(default_factory=list)
    teile: dict[str, dict] = field(default_factory=dict)
    kurse: dict[str, dict] = field(default_factory=dict)
    abrufe: dict[str, dict] = field(default_factory=dict)
    health: dict[str, float] = field(default_factory=dict)
    zurueckgestellt: list[str] = field(default_factory=list)
    laeufe: list[Lauf] = field(default_factory=list)


_FELDER = {f.name for f in fields(State)}


def lade(ablage: Ablage) -> State:
    pfad = ablage.wurzel / STATE / DATEI
    if not pfad.exists():
        return State()
    with open(pfad, encoding="utf-8") as datei:
        roh = json.load(datei)
    if not isinstance(roh, dict) or roh.get("version") != VERSION or set(roh) - _FELDER - {"version"}:
        raise ValueError("State-Schema")
    _pruefe_teile(roh.get("teile", {}))
    return State(
        dateien=[DateiEintrag(**d) for d in roh.get("dateien", [])],
        teile=dict(roh.get("teile", {})),
        kurse=dict(roh.get("kurse", {})),
        abrufe=dict(roh.get("abrufe", {})),
        health=dict(roh.get("health", {})),
        zurueckgestellt=list(roh.get("zurueckgestellt", [])),
        laeufe=[Lauf(**l) for l in roh.get("laeufe", [])],
    )


def speichere(ablage: Ablage, state: State) -> None:
    for eintrag in state.dateien:
        eintrag.__post_init__()  # Einträge/Spuren sind während des Laufs veränderlich.
    _pruefe_teile(state.teile)
    daten = {"version": VERSION, **asdict(state)}
    for eintrag in daten["dateien"]:
        if eintrag["quellinhalt_sha256"] is None:
            del eintrag["quellinhalt_sha256"]
    ablage.schreibe_json(ablage.wurzel / STATE / DATEI, daten)


def vermerke_lauf(ablage: Ablage, *, exit_code: int, zeit: str | None = None) -> None:
    state = lade(ablage)
    zeit = zeit or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    state.laeufe = [*state.laeufe, Lauf(zeit=zeit, exit_code=exit_code)][-MAX_LAEUFE:]
    speichere(ablage, state)
