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

from panda_sync.storage.storage import STATE, Storage
from panda_sync.output.errors import ErrorCode

VERSION = 1
FILE = "state.json"
MAX_RUNS = 100
_SHA256 = re.compile(r"[0-9a-f]{64}")
_PART_FIELDS = frozenset({"quellidentitaet", "quellpfad", "ziel", "etag", "gesamt", "laenge",
                         "vollstaendig", "version", "sha256", "format_id"})
_TRACK_FIELDS = frozenset({"format_id", "groesse", "last_modified", "etag", "quellidentitaet"})
_VERSION_FIELDS = frozenset({"groesse", "last_modified", "etag"})
_KEY = re.compile(r"[0-9a-f]{16}")
_EPOCH = re.compile(r"[0-9a-f]{32}")
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{6})?Z")
SOURCE_CONTENT_PATH = re.compile(r"vimp/m[1-9][0-9]*|youtube/[A-Za-z0-9_-]{11}")
_JOB_FIELDS = frozenset({"eingaben", "quellinhalt_sha256", "quellpfad", "version", "quellidentitaet", "spuren",
                             "audio", "dauer", "kurs", "cmid", "kopien", "seit"})
_COPY_FIELDS = frozenset({"ziel", "kurs", "cmid"})
_ERROR_CODES = frozenset(f.value for f in ErrorCode)
SERVICE_FILE = "kodierdienst.json"


def _check_identity(val):
    if val is not None and (not isinstance(val, str) or not _SHA256.fullmatch(val)):
        raise ValueError("quellidentitaet")


def timestamp(zeit: datetime) -> str:
    return zeit.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def from_timestamp(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _check(condition, was):
    if not condition:
        raise ValueError(was)


def _is_time(w) -> bool:
    if not isinstance(w, str) or _TIME.fullmatch(w) is None:
        return False
    try:
        datetime.fromisoformat(w)
    except ValueError:
        return False
    return True


def _is_id(w) -> bool:
    return type(w) is int and w > 0


def _is_key(w) -> bool:
    return isinstance(w, str) and _KEY.fullmatch(w) is not None


def _is_sha(w) -> bool:
    return isinstance(w, str) and _SHA256.fullmatch(w) is not None


def _is_text(w) -> bool:
    return w is None or isinstance(w, str)


def is_data_path(w) -> bool:
    """Relativer Pfad unter `data/` ohne leere, `.`- oder `..`-Bestandteile."""
    if not isinstance(w, str) or "\x00" in w:
        return False
    teile = w.split("/")
    return len(teile) >= 2 and teile[0] == "data" and all(t not in ("", ".", "..") for t in teile)


def _check_job(entry_key, a):
    _check(_is_key(entry_key) and isinstance(a, dict) and set(a) == _JOB_FIELDS, "Auftrag-Schema")
    e = a["eingaben"]
    _check(isinstance(e, list) and 1 <= len(e) <= 2 and len(set(e)) == len(e)
            and all(_is_key(k) for k in e) and e[0] == entry_key, "Auftrag-Eingaben")
    _check(_is_sha(a["quellinhalt_sha256"]), "Auftrag-Quellinhalt")
    _check(isinstance(a["quellpfad"], str) and not any(z in a["quellpfad"] for z in "?#"), "Quellpfad ohne Query")
    v = a["version"]
    _check(isinstance(v, dict) and set(v) == _VERSION_FIELDS and _is_text(v["etag"])
            and _is_text(v["last_modified"]) and (v["groesse"] is None or (type(v["groesse"]) is int and v["groesse"] >= 0)),
            "Auftrag-Version")
    _check_identity(a["quellidentitaet"])
    _check(isinstance(a["spuren"], list), "Spur-Schema")
    for track in a["spuren"]:
        _check(isinstance(track, dict) and not set(track) - _TRACK_FIELDS, "Spur-Schema")
        _check_identity(track.get("quellidentitaet"))
    _check(a["audio"] in (None, "copy", "aac"), "Auftrag-Audio")
    d = a["dauer"]
    _check(d is None or (type(d) in (int, float) and math.isfinite(d) and d >= 0), "Auftrag-Dauer")
    _check(_is_id(a["kurs"]) and (a["cmid"] is None or _is_id(a["cmid"])), "Auftrag-IDs")
    _check(isinstance(a["kopien"], list), "Auftrag-Kopien")
    for k in a["kopien"]:
        _check(isinstance(k, dict) and set(k) == _COPY_FIELDS and is_data_path(k["ziel"]) and _is_id(k["kurs"])
                and (k["cmid"] is None or _is_id(k["cmid"])), "Auftrag-Kopien")
    _check(_is_time(a["seit"]), "Auftrag-Zeit")


def _check_encoding(kodierung):
    _check(isinstance(kodierung, dict), "Auftrag-Schema")
    for entry_key, a in kodierung.items():
        _check_job(entry_key, a)


def _check_reports(reports):
    _check(isinstance(reports, dict), "Marke-Schema")
    for kurs, marker in reports.items():
        _check(isinstance(kurs, str) and re.fullmatch(r"[1-9][0-9]*", kurs) is not None and isinstance(marker, dict)
                and set(marker) == {"epoche", "nr"} and isinstance(marker["epoche"], str)
                and _EPOCH.fullmatch(marker["epoche"]) is not None
                and type(marker["nr"]) is int and marker["nr"] >= 0, "Marke-Schema")


def _check_parts(teile):
    for part in teile.values():
        if not isinstance(part, dict) or set(part) - _PART_FIELDS:
            raise ValueError("Teil-Schema")
        _check_identity(part.get("quellidentitaet"))
        if "quellpfad" in part and any(z in part["quellpfad"] for z in "?#"):
            raise ValueError("Quellpfad ohne Query")
        if "version" in part and (not isinstance(part["version"], dict) or set(part["version"]) - _VERSION_FIELDS):
            raise ValueError("Teil-Version")


@dataclass
class FileEntry:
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
        _check_identity(self.quellidentitaet)
        if self.quellinhalt_sha256 is not None and (
            not isinstance(self.quellinhalt_sha256, str)
            or not _SHA256.fullmatch(self.quellinhalt_sha256)
            or self.kodiert is not True
            or SOURCE_CONTENT_PATH.fullmatch(self.quellpfad) is None
        ):
            raise ValueError("quellinhalt_sha256")
        for track in self.spuren:
            if not isinstance(track, dict) or set(track) - _TRACK_FIELDS:
                raise ValueError("Spur-Schema")
            _check_identity(track.get("quellidentitaet"))
        if not _SHA256.fullmatch(self.sha256):
            raise ValueError("sha256")


@dataclass
class Run:
    zeit: str
    exit_code: int


@dataclass
class State:
    dateien: list[FileEntry] = field(default_factory=list)
    teile: dict[str, dict] = field(default_factory=dict)
    kurse: dict[str, dict] = field(default_factory=dict)
    abrufe: dict[str, dict] = field(default_factory=dict)
    health: dict[str, float] = field(default_factory=dict)
    zurueckgestellt: list[str] = field(default_factory=list)
    laeufe: list[Run] = field(default_factory=list)
    kodierung: dict[str, dict] = field(default_factory=dict)
    kodiermeldungen: dict[str, dict] = field(default_factory=dict)


_FIELDS = {f.name for f in fields(State)}


def load(storage: Storage) -> State:
    path = storage.root / STATE / FILE
    if not path.exists():
        return State()
    with open(path, encoding="utf-8") as file:
        unparsed = json.load(file)
    if not isinstance(unparsed, dict) or unparsed.get("version") != VERSION or set(unparsed) - _FIELDS - {"version"}:
        raise ValueError("State-Schema")
    _check_parts(unparsed.get("teile", {}))
    _check_encoding(unparsed.get("kodierung", {}))
    _check_reports(unparsed.get("kodiermeldungen", {}))
    return State(
        dateien=[FileEntry(**d) for d in unparsed.get("dateien", [])],
        teile=dict(unparsed.get("teile", {})),
        kurse=dict(unparsed.get("kurse", {})),
        abrufe=dict(unparsed.get("abrufe", {})),
        health=dict(unparsed.get("health", {})),
        zurueckgestellt=list(unparsed.get("zurueckgestellt", [])),
        laeufe=[Run(**l) for l in unparsed.get("laeufe", [])],
        kodierung=dict(unparsed.get("kodierung", {})),
        kodiermeldungen=dict(unparsed.get("kodiermeldungen", {})),
    )


def save(storage: Storage, state: State) -> None:
    for entry in state.dateien:
        entry.__post_init__()  # Einträge/Spuren sind während des Laufs veränderlich.
    _check_parts(state.teile)
    _check_encoding(state.kodierung)
    _check_reports(state.kodiermeldungen)
    payload = {"version": VERSION, **asdict(state)}
    for entry in payload["dateien"]:
        if entry["quellinhalt_sha256"] is None:
            del entry["quellinhalt_sha256"]
    for empty in ("kodierung", "kodiermeldungen"):  # fehlt, wenn leer: Format von 131b068 bleibt bytegleich
        if not payload[empty]:
            del payload[empty]
    storage.write_json(storage.root / STATE / FILE, payload)


def record_run(storage: Storage, *, exit_code: int, zeit: str | None = None) -> None:
    state = load(storage)
    zeit = zeit or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    state.laeufe = [*state.laeufe, Run(zeit=zeit, exit_code=exit_code)][-MAX_RUNS:]
    save(storage, state)


# Dienststand state/kodierdienst.json: schreibt nur der Kodierdienst, der Sync liest ihn (Plan §4.3).

_SERVICE_FIELDS = frozenset({"version", "epoche", "naechste_nr", "herzschlag", "versuch", "fehlschlaege",
                            "verworfen", "wiederholungen"})


def newer_service_state() -> dict:
    return {"version": 1, "epoche": secrets.token_hex(16), "naechste_nr": 1, "herzschlag": None, "versuch": None,
            "fehlschlaege": {}, "verworfen": [], "wiederholungen": {}}


def _is_message(m, fields) -> bool:
    return (isinstance(m, dict) and set(m) == fields and _is_id(m["nr"]) and _is_id(m["kurs"])
            and (m["cmid"] is None or _is_id(m["cmid"])) and m["fehler"] in _ERROR_CODES)


def check_service_state(d) -> None:
    _check(isinstance(d, dict) and set(d) == _SERVICE_FIELDS and d["version"] == 1 and isinstance(d["epoche"], str)
            and _EPOCH.fullmatch(d["epoche"]) is not None and _is_id(d["naechste_nr"])
            and (d["herzschlag"] is None or _is_time(d["herzschlag"])), "Dienststand")
    v = d["versuch"]
    _check(v is None or (isinstance(v, dict) and set(v) == {"auftrag", "quellinhalt_sha256", "beginn", "abbruch"}
                          and _is_key(v["auftrag"]) and _is_sha(v["quellinhalt_sha256"])
                          and _is_time(v["beginn"]) and (v["abbruch"] is None or _is_time(v["abbruch"]))),
            "Dienststand-Versuch")
    _check(isinstance(d["fehlschlaege"], dict) and all(
        _is_key(k) and isinstance(f, dict) and set(f) == {"quellinhalt_sha256", "seit", "anzahl"}
        and _is_sha(f["quellinhalt_sha256"]) and _is_time(f["seit"]) and _is_id(f["anzahl"])
        for k, f in d["fehlschlaege"].items()), "Dienststand-Fehlschlaege")
    _check(isinstance(d["verworfen"], list) and all(
        _is_message(m, {"nr", "auftrag", "kurs", "cmid", "fehler", "zeit"}) and _is_key(m["auftrag"])
        and _is_time(m["zeit"]) for m in d["verworfen"]), "Dienststand-Verworfen")
    _check(isinstance(d["wiederholungen"], dict) and all(
        _is_key(k) and _is_message(m, {"nr", "kurs", "cmid", "fehler", "anzahl", "zuletzt"})
        and _is_id(m["anzahl"]) and _is_time(m["zuletzt"]) for k, m in d["wiederholungen"].items()),
        "Dienststand-Wiederholungen")


def load_service_state(storage: Storage) -> dict | None:
    """Fehlend oder ungültig → None; der Sync wertet das wie fehlend, der Dienst beginnt neu."""
    try:
        with open(storage.root / STATE / SERVICE_FILE, encoding="utf-8") as file:
            payload = json.load(file)
        check_service_state(payload)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return payload


def save_service_state(storage: Storage, payload: dict) -> None:
    check_service_state(payload)
    storage.write_json(storage.root / STATE / SERVICE_FILE, payload)
