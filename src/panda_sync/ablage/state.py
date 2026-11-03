"""State-Schema (Notizen §4) und atomares Schreiben über die Ablage.

Nur diese Felder: je Datei Quellpfad ohne Query, ETag, Größe, Last-Modified,
SHA-256 und lokaler Pfad; Quell-IDs mit Semesterzuordnung (`kurse`);
Abrufzeiten und Intervalle je Teilquelle (`abrufe`); Health-Kennzahlen und
zurückgestellte Löschungen; Zeit und Exit-Code der letzten Läufe.
A schreibt selbst nur `laeufe`. Dazu die Kodier-Warteschlange `kodierung`, die Gemeldet-Marke
`kodiermeldungen` und der Dienststand `state/kodierdienst.json` (Plan Medien-zweistufig §4).
"""

import json
import math
import re
import secrets
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime

from panda_sync.ablage.ablage import STATE, Ablage
from panda_sync.ausgabe.fehler import Fehler

VERSION = 1
DATEI = "state.json"
MAX_LAEUFE = 100
_SHA256 = re.compile(r"[0-9a-f]{64}")
_TEIL_FELDER = frozenset({"quellidentitaet", "quellpfad", "ziel", "etag", "gesamt", "laenge",
                         "vollstaendig", "version", "sha256", "format_id"})
_SPUR_FELDER = frozenset({"format_id", "groesse", "last_modified", "etag", "quellidentitaet"})
_VERSION_FELDER = frozenset({"groesse", "last_modified", "etag"})
_SCHLUESSEL = re.compile(r"[0-9a-f]{16}")
_EPOCHE = re.compile(r"[0-9a-f]{32}")
_ZEIT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{6})?Z")
_QUELLINHALT_PFAD = re.compile(r"vimp/m[1-9][0-9]*|youtube/[A-Za-z0-9_-]{11}")
_AUFTRAG_FELDER = frozenset({"eingaben", "quellinhalt_sha256", "quellpfad", "version", "quellidentitaet", "spuren",
                             "audio", "dauer", "kurs", "cmid", "kopien", "seit"})
_KOPIE_FELDER = frozenset({"ziel", "kurs", "cmid"})
_FEHLERCODES = frozenset(f.value for f in Fehler)
DIENST_DATEI = "kodierdienst.json"


def _pruefe_identitaet(wert):
    if wert is not None and (not isinstance(wert, str) or not _SHA256.fullmatch(wert)):
        raise ValueError("quellidentitaet")


def zeitstempel(zeit: datetime) -> str:
    return zeit.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def aus_zeitstempel(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _pruefe(bedingung, was):
    if not bedingung:
        raise ValueError(was)


def _ist_zeit(w) -> bool:
    if not isinstance(w, str) or _ZEIT.fullmatch(w) is None:
        return False
    try:
        datetime.fromisoformat(w)
    except ValueError:
        return False
    return True


def _ist_id(w) -> bool:
    return type(w) is int and w > 0


def _ist_schluessel(w) -> bool:
    return isinstance(w, str) and _SCHLUESSEL.fullmatch(w) is not None


def _ist_sha(w) -> bool:
    return isinstance(w, str) and _SHA256.fullmatch(w) is not None


def _ist_text(w) -> bool:
    return w is None or isinstance(w, str)


def ist_datenpfad(w) -> bool:
    """Relativer Pfad unter `data/` ohne leere, `.`- oder `..`-Bestandteile."""
    if not isinstance(w, str) or "\x00" in w:
        return False
    teile = w.split("/")
    return len(teile) >= 2 and teile[0] == "data" and all(t not in ("", ".", "..") for t in teile)


def _pruefe_auftrag(schluessel, a):
    _pruefe(_ist_schluessel(schluessel) and isinstance(a, dict) and set(a) == _AUFTRAG_FELDER, "Auftrag-Schema")
    e = a["eingaben"]
    _pruefe(isinstance(e, list) and 1 <= len(e) <= 2 and len(set(e)) == len(e)
            and all(_ist_schluessel(k) for k in e) and e[0] == schluessel, "Auftrag-Eingaben")
    _pruefe(_ist_sha(a["quellinhalt_sha256"]), "Auftrag-Quellinhalt")
    _pruefe(isinstance(a["quellpfad"], str) and not any(z in a["quellpfad"] for z in "?#"), "Quellpfad ohne Query")
    v = a["version"]
    _pruefe(isinstance(v, dict) and set(v) == _VERSION_FELDER and _ist_text(v["etag"])
            and _ist_text(v["last_modified"]) and (v["groesse"] is None or (type(v["groesse"]) is int and v["groesse"] >= 0)),
            "Auftrag-Version")
    _pruefe_identitaet(a["quellidentitaet"])
    _pruefe(isinstance(a["spuren"], list), "Spur-Schema")
    for spur in a["spuren"]:
        _pruefe(isinstance(spur, dict) and not set(spur) - _SPUR_FELDER, "Spur-Schema")
        _pruefe_identitaet(spur.get("quellidentitaet"))
    _pruefe(a["audio"] in (None, "copy", "aac"), "Auftrag-Audio")
    d = a["dauer"]
    _pruefe(d is None or (type(d) in (int, float) and math.isfinite(d) and d >= 0), "Auftrag-Dauer")
    _pruefe(_ist_id(a["kurs"]) and (a["cmid"] is None or _ist_id(a["cmid"])), "Auftrag-IDs")
    _pruefe(isinstance(a["kopien"], list), "Auftrag-Kopien")
    for k in a["kopien"]:
        _pruefe(isinstance(k, dict) and set(k) == _KOPIE_FELDER and ist_datenpfad(k["ziel"]) and _ist_id(k["kurs"])
                and (k["cmid"] is None or _ist_id(k["cmid"])), "Auftrag-Kopien")
    _pruefe(_ist_zeit(a["seit"]), "Auftrag-Zeit")


def _pruefe_kodierung(kodierung):
    _pruefe(isinstance(kodierung, dict), "Auftrag-Schema")
    for schluessel, a in kodierung.items():
        _pruefe_auftrag(schluessel, a)


def _pruefe_meldungen(meldungen):
    _pruefe(isinstance(meldungen, dict), "Marke-Schema")
    for kurs, marke in meldungen.items():
        _pruefe(isinstance(kurs, str) and re.fullmatch(r"[1-9][0-9]*", kurs) is not None and isinstance(marke, dict)
                and set(marke) == {"epoche", "nr"} and isinstance(marke["epoche"], str)
                and _EPOCHE.fullmatch(marke["epoche"]) is not None
                and type(marke["nr"]) is int and marke["nr"] >= 0, "Marke-Schema")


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
            or _QUELLINHALT_PFAD.fullmatch(self.quellpfad) is None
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
    kodierung: dict[str, dict] = field(default_factory=dict)
    kodiermeldungen: dict[str, dict] = field(default_factory=dict)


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
    _pruefe_kodierung(roh.get("kodierung", {}))
    _pruefe_meldungen(roh.get("kodiermeldungen", {}))
    return State(
        dateien=[DateiEintrag(**d) for d in roh.get("dateien", [])],
        teile=dict(roh.get("teile", {})),
        kurse=dict(roh.get("kurse", {})),
        abrufe=dict(roh.get("abrufe", {})),
        health=dict(roh.get("health", {})),
        zurueckgestellt=list(roh.get("zurueckgestellt", [])),
        laeufe=[Lauf(**l) for l in roh.get("laeufe", [])],
        kodierung=dict(roh.get("kodierung", {})),
        kodiermeldungen=dict(roh.get("kodiermeldungen", {})),
    )


def speichere(ablage: Ablage, state: State) -> None:
    for eintrag in state.dateien:
        eintrag.__post_init__()  # Einträge/Spuren sind während des Laufs veränderlich.
    _pruefe_teile(state.teile)
    _pruefe_kodierung(state.kodierung)
    _pruefe_meldungen(state.kodiermeldungen)
    daten = {"version": VERSION, **asdict(state)}
    for eintrag in daten["dateien"]:
        if eintrag["quellinhalt_sha256"] is None:
            del eintrag["quellinhalt_sha256"]
    for leer in ("kodierung", "kodiermeldungen"):  # fehlt, wenn leer: Format von 131b068 bleibt bytegleich
        if not daten[leer]:
            del daten[leer]
    ablage.schreibe_json(ablage.wurzel / STATE / DATEI, daten)


def vermerke_lauf(ablage: Ablage, *, exit_code: int, zeit: str | None = None) -> None:
    state = lade(ablage)
    zeit = zeit or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    state.laeufe = [*state.laeufe, Lauf(zeit=zeit, exit_code=exit_code)][-MAX_LAEUFE:]
    speichere(ablage, state)


# Dienststand state/kodierdienst.json: schreibt nur der Kodierdienst, der Sync liest ihn (Plan §4.3).

_DIENST_FELDER = frozenset({"version", "epoche", "naechste_nr", "herzschlag", "versuch", "fehlschlaege",
                            "verworfen", "wiederholungen"})


def neuer_dienststand() -> dict:
    return {"version": 1, "epoche": secrets.token_hex(16), "naechste_nr": 1, "herzschlag": None, "versuch": None,
            "fehlschlaege": {}, "verworfen": [], "wiederholungen": {}}


def _ist_meldung(m, felder) -> bool:
    return (isinstance(m, dict) and set(m) == felder and _ist_id(m["nr"]) and _ist_id(m["kurs"])
            and (m["cmid"] is None or _ist_id(m["cmid"])) and m["fehler"] in _FEHLERCODES)


def pruefe_dienststand(d) -> None:
    _pruefe(isinstance(d, dict) and set(d) == _DIENST_FELDER and d["version"] == 1 and isinstance(d["epoche"], str)
            and _EPOCHE.fullmatch(d["epoche"]) is not None and _ist_id(d["naechste_nr"])
            and (d["herzschlag"] is None or _ist_zeit(d["herzschlag"])), "Dienststand")
    v = d["versuch"]
    _pruefe(v is None or (isinstance(v, dict) and set(v) == {"auftrag", "quellinhalt_sha256", "beginn", "abbruch"}
                          and _ist_schluessel(v["auftrag"]) and _ist_sha(v["quellinhalt_sha256"])
                          and _ist_zeit(v["beginn"]) and (v["abbruch"] is None or _ist_zeit(v["abbruch"]))),
            "Dienststand-Versuch")
    _pruefe(isinstance(d["fehlschlaege"], dict) and all(
        _ist_schluessel(k) and isinstance(f, dict) and set(f) == {"quellinhalt_sha256", "seit", "anzahl"}
        and _ist_sha(f["quellinhalt_sha256"]) and _ist_zeit(f["seit"]) and _ist_id(f["anzahl"])
        for k, f in d["fehlschlaege"].items()), "Dienststand-Fehlschlaege")
    _pruefe(isinstance(d["verworfen"], list) and all(
        _ist_meldung(m, {"nr", "auftrag", "kurs", "cmid", "fehler", "zeit"}) and _ist_schluessel(m["auftrag"])
        and _ist_zeit(m["zeit"]) for m in d["verworfen"]), "Dienststand-Verworfen")
    _pruefe(isinstance(d["wiederholungen"], dict) and all(
        _ist_schluessel(k) and _ist_meldung(m, {"nr", "kurs", "cmid", "fehler", "anzahl", "zuletzt"})
        and _ist_id(m["anzahl"]) and _ist_zeit(m["zuletzt"]) for k, m in d["wiederholungen"].items()),
        "Dienststand-Wiederholungen")


def lade_dienststand(ablage: Ablage) -> dict | None:
    """Fehlend oder ungültig → None; der Sync wertet das wie fehlend, der Dienst beginnt neu."""
    try:
        with open(ablage.wurzel / STATE / DIENST_DATEI, encoding="utf-8") as datei:
            daten = json.load(datei)
        pruefe_dienststand(daten)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return daten


def speichere_dienststand(ablage: Ablage, daten: dict) -> None:
    pruefe_dienststand(daten)
    ablage.schreibe_json(ablage.wurzel / STATE / DIENST_DATEI, daten)
