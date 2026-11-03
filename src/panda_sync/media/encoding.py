"""Kodieraufträge: Quellinhalt, Einreihen, Umstellen und Kodierstand (Plan Medien-zweistufig §4, §7).

Der Sync speichert nach vollständigem, geprüftem Download einen dauerhaften Auftrag und startet nie `ffmpeg`.
Rohdateien eines gespeicherten Auftrags werden weder verändert noch gelöscht, solange er auf sie verweist;
den Verweis lösen hier nur Umstellung und Verwerfen nach Secret-Treffer, jeweils in einem State-Commit.
"""

import hashlib
import json
import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from panda_sync.storage import state as status
from panda_sync.storage.storage import SecretInOutput
from panda_sync.output.errors import ErrorCode
from panda_sync.run import Area, AreaStatus
from panda_sync.media.download import sha256

AREA = "panda:kodierung"
SILENT = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(UTC)


def source_content(quellpfad: str, hashes: list[str]) -> str:
    """ViMP und direkte Videos: SHA-256 der einen Rohdatei; YouTube: Digest über alle Spuren in Reihenfolge."""
    if quellpfad.startswith("youtube/"):
        canonical = json.dumps(["youtube-quellinhalt-v1", list(hashes)], ensure_ascii=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("ascii")).hexdigest()
    return hashes[0]


def _part(loader, k: str) -> Path:
    return loader.storage.root / "state" / "teile" / f"{k}.teil"


def _rel(loader, destination: Path) -> str:
    return str(destination.relative_to(loader.storage.root))


def inputs_valid(loader, job: dict) -> bool:
    for k in job["eingaben"]:
        t = loader.state.teile.get(k) or {}
        part = _part(loader, k)
        try:
            if not (t.get("vollstaendig") is True and not part.is_symlink() and part.is_file()
                    and part.stat().st_size == t.get("laenge") and sha256(part) == t.get("sha256")):
                return False
        except OSError:
            return False
    return True


def _remove(loader, k: str) -> None:
    """Auftrag und Eingabe-`teile` in einem State-Commit entfernen, Rohdateien erst danach löschen."""
    s = status.load(loader.storage)
    job = s.kodierung.pop(k, None)
    if job is None:
        return
    for e in job["eingaben"]:
        s.teile.pop(e, None)
    status.save(loader.storage, s)
    loader.state = s
    for e in job["eingaben"]:
        loader.storage.delete_part(_part(loader, e))


def check_job(loader, k: str) -> None:
    """Cachetreffer eines offenen Auftrags: Secretprüfung nur lesend; ein Treffer entfernt den Auftrag."""
    try:
        for e in loader.state.kodierung[k]["eingaben"]:
            loader.storage.check_part(_part(loader, e))
    except SecretInOutput:
        _remove(loader, k)
        raise


def confirm_byte_identical(loader, downloads, destination: Path, spuren) -> bool:
    """YouTube (§7.1, D61): bestätigter, intakter Eintrag mit gleichem Quellinhalt → kein Auftrag.

    Die neuen Spurdaten werden übernommen, das Ziel bleibt (Bytes und mtime). Mit offenem Auftrag für das Ziel
    entscheidet `reihe_ein`, damit kein älterer Auftrag die bestätigte Fassung später überschreibt.
    """
    old = loader.entry(destination)
    if old is None or not old.kodiert or loader.open_job(destination, copies=True) is not None:
        return False
    r = downloads[0]
    content = source_content(r.quellpfad, [loader.state.teile[d.entry_key]["sha256"] for d in downloads])
    if old.quellpfad != r.quellpfad or old.quellinhalt_sha256 != content or not loader.intact(destination, old):
        return False
    loader._save(file=replace(old, **{k: r.version[k] for k in ("etag", "groesse", "last_modified")},
                                   spuren=[dict(s) for s in spuren], quellidentitaet=r.quellidentitaet))
    for d in downloads:
        loader.remove(d)
    return True


def enqueue(loader, downloads, destination: Path, *, kurs: int, cmid: int | None, audio: str | None = None,
              duration=None, spuren=()) -> str:
    """Auftrag nach vollständigem, geprüftem Download speichern oder einen offenen umstellen (§4.4, §7.1)."""
    inputs = [r.entry_key for r in downloads]
    content = source_content(downloads[0].quellpfad, [loader.state.teile[k]["sha256"] for k in inputs])
    # Auch ein Auftrag, der das Ziel als Kopie führt, ist derselbe Auftrag (MZ-R1: umgekehrte Linkreihenfolge).
    open = loader.open_job(destination, copies=True)
    if open is not None:
        old_k, old = open
        if old["eingaben"] == inputs:
            return old_k
        if old["quellinhalt_sha256"] == content and inputs_valid(loader, old):
            # Gleicher Quellinhalt: neue Rohdateien verwerfen, der Auftrag bleibt samt `seit`.
            for r in downloads:
                loader.remove(r)
            return old_k
    equal = open is not None and open[1]["quellinhalt_sha256"] == content
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
        duration = None
    r = downloads[0]
    copies = []
    if open is not None:
        # Das neue Hauptziel verlässt die Kopien, ein bisheriges anderes Hauptziel wird Kopie.
        rel = _rel(loader, destination)
        # Ein kaputter Auftrag ohne Teil-Eintrag hat kein bekanntes Hauptziel; er wird nur ersetzt (§7.1, MZ-R8).
        main = (loader.state.teile.get(open[1]["eingaben"][0]) or {}).get("ziel")
        copies = [dict(k) for k in open[1]["kopien"] if k["ziel"] != rel]
        if main is not None and main != rel:
            copies.append({"ziel": main, "kurs": open[1]["kurs"], "cmid": open[1]["cmid"]})
    job = {
        "eingaben": inputs,
        "quellinhalt_sha256": content,
        "quellpfad": r.quellpfad,
        "version": {k: r.version[k] for k in ("etag", "groesse", "last_modified")},
        "quellidentitaet": r.quellidentitaet,
        "spuren": [dict(s) for s in spuren],
        "audio": audio,
        "dauer": duration,
        "kurs": kurs,
        "cmid": cmid,
        "kopien": copies,
        "seit": open[1]["seit"] if equal else status.timestamp(_now()),
    }
    s = status.load(loader.storage)
    old_items = []
    if open is not None:
        s.kodierung.pop(open[0], None)
        old_items = [e for e in open[1]["eingaben"] if e not in inputs]
        for e in old_items:
            s.teile.pop(e, None)
    s.kodierung[inputs[0]] = job
    status.save(loader.storage, s)  # ein Commit: neuer Auftrag, alter Auftrag und alte teile weg
    loader.state = s
    for e in old_items:
        loader.storage.delete_part(_part(loader, e))
    return inputs[0]


def add_copy(loader, k: str, destination: Path, kurs: int, cmid: int | None) -> bool:
    """Weiteres Ziel derselben offenen YouTube-Quelle; False, wenn dort schon ein intakter gleicher Eintrag liegt."""
    job = loader.state.kodierung[k]
    entry = loader.entry(destination)
    if (entry is not None and entry.quellinhalt_sha256 == job["quellinhalt_sha256"]
            and loader.intact(destination, entry)):
        return False
    rel = _rel(loader, destination)
    if rel == loader.state.teile[job["eingaben"][0]]["ziel"] or any(x["ziel"] == rel for x in job["kopien"]):
        return True
    s = status.load(loader.storage)
    s.kodierung[k]["kopien"].append({"ziel": rel, "kurs": kurs, "cmid": cmid})
    status.save(loader.storage, s)
    loader.state = s
    return True


def _ids(m) -> list[int]:
    return [i for i in (m["kurs"], m["cmid"]) if i is not None]


def encoding_state(u, kurse, *, pilot: bool = False) -> Area:
    """Warteschlange, Dienststand und Gemeldet-Marke für die ausgewerteten Kurse (Plan §4.3a, §7.3)."""
    kurse = set(kurse)
    s = status.load(u.storage)
    state_now = status.load_service_state(u.storage)
    if state_now is None:
        service = "dienst_fehlt"
    elif state_now["herzschlag"] is not None and _now() - status.from_timestamp(state_now["herzschlag"]) <= SILENT:
        service = "dienst_aktiv"
    else:
        service = "dienst_still"
    open = [a for a in s.kodierung.values()
             if not pilot or a["kurs"] in kurse or any(k["kurs"] in kurse for k in a["kopien"])]
    reports = [] if state_now is None else sorted(
        [("verworfen", m) for m in state_now["verworfen"]] + [("wiederholung", m) for m in state_now["wiederholungen"].values()],
        key=lambda pair: pair[1]["nr"])

    def unreported(m):
        marker = s.kodiermeldungen.get(str(m["kurs"]))
        return m["kurs"] in kurse and (marker is None or marker["epoche"] != state_now["epoche"] or m["nr"] > marker["nr"])

    new = [(kind, m) for kind, m in reports if unreported(m)]
    discarded = [m for kind, m in new if kind == "verworfen"]
    u.log.event(quelle="panda", schritt="kodierung_stand", kennzahl="auftraege", wert=len(open),
                   anzahl=len(discarded), vergleich=service)
    for kind, m in new:
        u.log.event(stufe="fehler" if kind == "verworfen" else "warnung", quelle="panda",
                       schritt="kodierung_meldung", ids=_ids(m), vergleich=m["fehler"],
                       fehler=ErrorCode.JOB_DISCARDED if kind == "verworfen" else ErrorCode.JOB_RETRY)
    if not u.dry_run and state_now is not None:
        markers = {}
        for _, m in reports:
            if m["kurs"] in kurse:
                markers[str(m["kurs"])] = max(markers.get(str(m["kurs"]), 0), m["nr"])
        new_items = {kurs: {"epoche": state_now["epoche"], "nr": nr} for kurs, nr in markers.items()}
        if any(s.kodiermeldungen.get(kurs) != marker for kurs, marker in new_items.items()):
            s.kodiermeldungen.update(new_items)
            status.save(u.storage, s)
    if discarded:
        return Area(AREA, AreaStatus.INCOMPLETE, ErrorCode(discarded[0]["fehler"]))
    if open and service != "dienst_aktiv":
        error = ErrorCode.ENCODING_SERVICE_MISSING if service == "dienst_fehlt" else ErrorCode.ENCODING_SERVICE_SILENT
        return Area(AREA, AreaStatus.INCOMPLETE, error)
    return Area(AREA, AreaStatus.COMPLETE)
