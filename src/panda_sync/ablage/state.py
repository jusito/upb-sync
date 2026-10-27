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


@dataclass
class DateiEintrag:
    quellpfad: str
    etag: str | None
    groesse: int | None
    last_modified: str | None
    sha256: str
    lokaler_pfad: str

    def __post_init__(self) -> None:
        if "?" in self.quellpfad or "#" in self.quellpfad:
            raise ValueError("Quellpfad ohne Query")
        if not _SHA256.fullmatch(self.sha256):
            raise ValueError("sha256")


@dataclass
class Lauf:
    zeit: str
    exit_code: int


@dataclass
class State:
    dateien: list[DateiEintrag] = field(default_factory=list)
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
    return State(
        dateien=[DateiEintrag(**d) for d in roh.get("dateien", [])],
        kurse=dict(roh.get("kurse", {})),
        abrufe=dict(roh.get("abrufe", {})),
        health=dict(roh.get("health", {})),
        zurueckgestellt=list(roh.get("zurueckgestellt", [])),
        laeufe=[Lauf(**l) for l in roh.get("laeufe", [])],
    )


def speichere(ablage: Ablage, state: State) -> None:
    daten = {"version": VERSION, **asdict(state)}
    ablage.schreibe(ablage.wurzel / STATE / DATEI, json.dumps(daten, ensure_ascii=False, indent=1, sort_keys=True))


def vermerke_lauf(ablage: Ablage, *, exit_code: int, zeit: str | None = None) -> None:
    state = lade(ablage)
    zeit = zeit or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    state.laeufe = [*state.laeufe, Lauf(zeit=zeit, exit_code=exit_code)][-MAX_LAEUFE:]
    speichere(ablage, state)
