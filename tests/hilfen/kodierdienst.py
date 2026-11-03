"""Kodierdienst im Testprozess: arbeitet alle offenen Aufträge ab wie der laufende Dienst (Plan §6)."""

import io
from dataclasses import dataclass
from pathlib import Path

from panda_sync.ablage.state import lade, lade_dienststand
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister
from panda_sync.medien.kodierdienst import Dienst


@dataclass
class Ergebnis:
    dateien: set[Path]  # Ziele und Kopien der übernommenen Aufträge
    verworfen: list[str]  # Fehlercodes neu verworfener Aufträge


def kodiere_auftraege(ablage) -> Ergebnis:
    wurzel = ablage.wurzel
    vorher = lade(ablage)
    bisher = len((lade_dienststand(ablage) or {}).get("verworfen", []))
    log = Log.nur_stderr(SecretRegister(), streng=True, stderr=io.StringIO())
    dienst = Dienst(wurzel, log, warte=lambda sekunden: None)
    dienst.starte(herzschlag=False)
    try:
        while dienst.takt() == 0:
            pass
    finally:
        dienst.beende()
    nachher = lade(ablage)
    kodiert = {e.lokaler_pfad for e in nachher.dateien if e.kodiert}
    dateien = set()
    for k, a in vorher.kodierung.items():
        if k not in nachher.kodierung:
            ziele = [vorher.teile[k]["ziel"], *(x["ziel"] for x in a["kopien"])]
            dateien |= {wurzel / z for z in ziele if z in kodiert}
    return Ergebnis(dateien, [m["fehler"] for m in lade_dienststand(ablage)["verworfen"][bisher:]])
