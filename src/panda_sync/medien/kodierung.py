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

from panda_sync.ablage import state as zustand
from panda_sync.ablage.ablage import SecretInAusgabe
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.lauf import Bereich, Zustand
from panda_sync.medien.download import sha256

BEREICH = "panda:kodierung"
STILL = timedelta(minutes=15)


def _jetzt() -> datetime:
    return datetime.now(UTC)


def quellinhalt(quellpfad: str, hashes: list[str]) -> str:
    """ViMP und direkte Videos: SHA-256 der einen Rohdatei; YouTube: Digest über alle Spuren in Reihenfolge."""
    if quellpfad.startswith("youtube/"):
        kanonisch = json.dumps(["youtube-quellinhalt-v1", list(hashes)], ensure_ascii=True, separators=(",", ":"))
        return hashlib.sha256(kanonisch.encode("ascii")).hexdigest()
    return hashes[0]


def _teil(lader, k: str) -> Path:
    return lader.ablage.wurzel / "state" / "teile" / f"{k}.teil"


def _rel(lader, ziel: Path) -> str:
    return str(ziel.relative_to(lader.ablage.wurzel))


def eingaben_gueltig(lader, auftrag: dict) -> bool:
    for k in auftrag["eingaben"]:
        t = lader.state.teile.get(k) or {}
        teil = _teil(lader, k)
        try:
            if not (t.get("vollstaendig") is True and not teil.is_symlink() and teil.is_file()
                    and teil.stat().st_size == t.get("laenge") and sha256(teil) == t.get("sha256")):
                return False
        except OSError:
            return False
    return True


def _entferne(lader, k: str) -> None:
    """Auftrag und Eingabe-`teile` in einem State-Commit entfernen, Rohdateien erst danach löschen."""
    s = zustand.lade(lader.ablage)
    auftrag = s.kodierung.pop(k, None)
    if auftrag is None:
        return
    for e in auftrag["eingaben"]:
        s.teile.pop(e, None)
    zustand.speichere(lader.ablage, s)
    lader.state = s
    for e in auftrag["eingaben"]:
        lader.ablage.loesche_teil(_teil(lader, e))


def pruefe_auftrag(lader, k: str) -> None:
    """Cachetreffer eines offenen Auftrags: Secretprüfung nur lesend; ein Treffer entfernt den Auftrag."""
    try:
        for e in lader.state.kodierung[k]["eingaben"]:
            lader.ablage.pruefe_teil(_teil(lader, e))
    except SecretInAusgabe:
        _entferne(lader, k)
        raise


def bestaetige_bytegleich(lader, downloads, ziel: Path, spuren) -> bool:
    """YouTube (§7.1, D61): bestätigter, intakter Eintrag mit gleichem Quellinhalt → kein Auftrag.

    Die neuen Spurdaten werden übernommen, das Ziel bleibt (Bytes und mtime). Mit offenem Auftrag für das Ziel
    entscheidet `reihe_ein`, damit kein älterer Auftrag die bestätigte Fassung später überschreibt.
    """
    alt = lader.eintrag(ziel)
    if alt is None or not alt.kodiert or lader.offener_auftrag(ziel, kopien=True) is not None:
        return False
    r = downloads[0]
    inhalt = quellinhalt(r.quellpfad, [lader.state.teile[d.schluessel]["sha256"] for d in downloads])
    if alt.quellpfad != r.quellpfad or alt.quellinhalt_sha256 != inhalt or not lader.intakt(ziel, alt):
        return False
    lader._speichere(datei=replace(alt, **{k: r.version[k] for k in ("etag", "groesse", "last_modified")},
                                   spuren=[dict(s) for s in spuren], quellidentitaet=r.quellidentitaet))
    for d in downloads:
        lader.entferne(d)
    return True


def reihe_ein(lader, downloads, ziel: Path, *, kurs: int, cmid: int | None, audio: str | None = None,
              dauer=None, spuren=()) -> str:
    """Auftrag nach vollständigem, geprüftem Download speichern oder einen offenen umstellen (§4.4, §7.1)."""
    eingaben = [r.schluessel for r in downloads]
    inhalt = quellinhalt(downloads[0].quellpfad, [lader.state.teile[k]["sha256"] for k in eingaben])
    # Auch ein Auftrag, der das Ziel als Kopie führt, ist derselbe Auftrag (MZ-R1: umgekehrte Linkreihenfolge).
    offen = lader.offener_auftrag(ziel, kopien=True)
    if offen is not None:
        alt_k, alt = offen
        if alt["eingaben"] == eingaben:
            return alt_k
        if alt["quellinhalt_sha256"] == inhalt and eingaben_gueltig(lader, alt):
            # Gleicher Quellinhalt: neue Rohdateien verwerfen, der Auftrag bleibt samt `seit`.
            for r in downloads:
                lader.entferne(r)
            return alt_k
    gleich = offen is not None and offen[1]["quellinhalt_sha256"] == inhalt
    if type(dauer) not in (int, float) or not math.isfinite(dauer) or dauer < 0:
        dauer = None
    r = downloads[0]
    kopien = []
    if offen is not None:
        # Das neue Hauptziel verlässt die Kopien, ein bisheriges anderes Hauptziel wird Kopie.
        rel = _rel(lader, ziel)
        # Ein kaputter Auftrag ohne Teil-Eintrag hat kein bekanntes Hauptziel; er wird nur ersetzt (§7.1, MZ-R8).
        haupt = (lader.state.teile.get(offen[1]["eingaben"][0]) or {}).get("ziel")
        kopien = [dict(k) for k in offen[1]["kopien"] if k["ziel"] != rel]
        if haupt is not None and haupt != rel:
            kopien.append({"ziel": haupt, "kurs": offen[1]["kurs"], "cmid": offen[1]["cmid"]})
    auftrag = {
        "eingaben": eingaben,
        "quellinhalt_sha256": inhalt,
        "quellpfad": r.quellpfad,
        "version": {k: r.version[k] for k in ("etag", "groesse", "last_modified")},
        "quellidentitaet": r.quellidentitaet,
        "spuren": [dict(s) for s in spuren],
        "audio": audio,
        "dauer": dauer,
        "kurs": kurs,
        "cmid": cmid,
        "kopien": kopien,
        "seit": offen[1]["seit"] if gleich else zustand.zeitstempel(_jetzt()),
    }
    s = zustand.lade(lader.ablage)
    alte = []
    if offen is not None:
        s.kodierung.pop(offen[0], None)
        alte = [e for e in offen[1]["eingaben"] if e not in eingaben]
        for e in alte:
            s.teile.pop(e, None)
    s.kodierung[eingaben[0]] = auftrag
    zustand.speichere(lader.ablage, s)  # ein Commit: neuer Auftrag, alter Auftrag und alte teile weg
    lader.state = s
    for e in alte:
        lader.ablage.loesche_teil(_teil(lader, e))
    return eingaben[0]


def ergaenze_kopie(lader, k: str, ziel: Path, kurs: int, cmid: int | None) -> bool:
    """Weiteres Ziel derselben offenen YouTube-Quelle; False, wenn dort schon ein intakter gleicher Eintrag liegt."""
    auftrag = lader.state.kodierung[k]
    eintrag = lader.eintrag(ziel)
    if (eintrag is not None and eintrag.quellinhalt_sha256 == auftrag["quellinhalt_sha256"]
            and lader.intakt(ziel, eintrag)):
        return False
    rel = _rel(lader, ziel)
    if rel == lader.state.teile[auftrag["eingaben"][0]]["ziel"] or any(x["ziel"] == rel for x in auftrag["kopien"]):
        return True
    s = zustand.lade(lader.ablage)
    s.kodierung[k]["kopien"].append({"ziel": rel, "kurs": kurs, "cmid": cmid})
    zustand.speichere(lader.ablage, s)
    lader.state = s
    return True


def _ids(m) -> list[int]:
    return [i for i in (m["kurs"], m["cmid"]) if i is not None]


def kodierstand(u, kurse, *, pilot: bool = False) -> Bereich:
    """Warteschlange, Dienststand und Gemeldet-Marke für die ausgewerteten Kurse (Plan §4.3a, §7.3)."""
    kurse = set(kurse)
    s = zustand.lade(u.ablage)
    stand = zustand.lade_dienststand(u.ablage)
    if stand is None:
        dienst = "dienst_fehlt"
    elif stand["herzschlag"] is not None and _jetzt() - zustand.aus_zeitstempel(stand["herzschlag"]) <= STILL:
        dienst = "dienst_aktiv"
    else:
        dienst = "dienst_still"
    offen = [a for a in s.kodierung.values()
             if not pilot or a["kurs"] in kurse or any(k["kurs"] in kurse for k in a["kopien"])]
    meldungen = [] if stand is None else sorted(
        [("verworfen", m) for m in stand["verworfen"]] + [("wiederholung", m) for m in stand["wiederholungen"].values()],
        key=lambda paar: paar[1]["nr"])

    def ungemeldet(m):
        marke = s.kodiermeldungen.get(str(m["kurs"]))
        return m["kurs"] in kurse and (marke is None or marke["epoche"] != stand["epoche"] or m["nr"] > marke["nr"])

    neu = [(art, m) for art, m in meldungen if ungemeldet(m)]
    verworfen = [m for art, m in neu if art == "verworfen"]
    u.log.ereignis(quelle="panda", schritt="kodierung_stand", kennzahl="auftraege", wert=len(offen),
                   anzahl=len(verworfen), vergleich=dienst)
    for art, m in neu:
        u.log.ereignis(stufe="fehler" if art == "verworfen" else "warnung", quelle="panda",
                       schritt="kodierung_meldung", ids=_ids(m), vergleich=m["fehler"],
                       fehler=Fehler.AUFTRAG_VERWORFEN if art == "verworfen" else Fehler.AUFTRAG_WIEDERHOLUNG)
    if not u.dry_run and stand is not None:
        marken = {}
        for _, m in meldungen:
            if m["kurs"] in kurse:
                marken[str(m["kurs"])] = max(marken.get(str(m["kurs"]), 0), m["nr"])
        neue = {kurs: {"epoche": stand["epoche"], "nr": nr} for kurs, nr in marken.items()}
        if any(s.kodiermeldungen.get(kurs) != marke for kurs, marke in neue.items()):
            s.kodiermeldungen.update(neue)
            zustand.speichere(u.ablage, s)
    if verworfen:
        return Bereich(BEREICH, Zustand.UNVOLLSTAENDIG, Fehler(verworfen[0]["fehler"]))
    if offen and dienst != "dienst_aktiv":
        fehler = Fehler.KODIERDIENST_FEHLT if dienst == "dienst_fehlt" else Fehler.KODIERDIENST_STILL
        return Bereich(BEREICH, Zustand.UNVOLLSTAENDIG, fehler)
    return Bereich(BEREICH, Zustand.VOLLSTAENDIG)
