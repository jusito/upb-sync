"""Einstieg `panda-sync`: Quellenauswahl, Lauf, Exit-Code, oberster Fehlerfang.

stdout bleibt leer außer bei `--help`. Fehler gehen nur als Code und `ort` ins
Log, nie als Text (spec.md §7.1). Ungültiger Aufruf und fehlendes Secret enden
mit 4 (Plan A-2), weil argparse' eigene 2 „zurückgestellt“ hieße.
"""

import argparse
import os
import re
import sys
import threading
import warnings
from pathlib import Path

from panda_sync.ablage import sperre, state
from panda_sync.ablage.ablage import Ablage
from panda_sync.ausgabe.fehler import Fehler, ort_von
from panda_sync.ausgabe.log import Log, entzaehme_bibliotheken, installiere_fehlerkanaele, zaehme_bibliotheken
from panda_sync.ausgabe.pilotbericht import protokolliere_bereiche
from panda_sync.geheim.register import SecretRegister
from panda_sync.geheim.zugang import STANDARD_PFAD, ZugangFehlt
from panda_sync.geheim.zugang import lade as lade_zugang
from panda_sync.lauf import EXIT_AUFRUF, EXIT_FEHLER, Bereich, Zustand, exit_code
from panda_sync.netz.client import PolicyClient
from panda_sync.netz.kontext import Kontext
from panda_sync.netz.transport import Transport
from panda_sync.quellen.basis import Umgebung
from panda_sync.quellen.panda import PandaQuelle
from panda_sync.quellen.paul import PaulQuelle
from panda_sync.quellen.uni_web import UniWebQuelle

QUELLEN = {"panda": PandaQuelle, "paul": PaulQuelle, "uni-web": UniWebQuelle}
SCHREIBBAR = ("data", "abgaben", "logs", "state")
LESBAR = ("config",)

EPILOG = """\
Umgebung:
  PANDA_ROOT          Wurzel mit data/, abgaben/, logs/, state/, config/ (Standard: .)
  PANDA_LAUF_ID       optionale technische Log-ID (16 kleine Hexziffern)
  PANDA_ZUGANG_DATEI  Secret-Datei mit benutzer=… und passwort=… (Standard: /run/secrets/uni_zugang)

Exit-Codes:
  0  alle Bereiche vollständig
  1  Fehler oder ein Bereich unvollständig
  2  vollständig, aber Löschungen zurückgestellt
  4  ungültiger Aufruf, fehlendes Secret, Verzeichnisse nicht vorbereitet
     oder Ablagesperre länger als 10 min belegt
"""


class _AufrufFehler(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # Nachricht kann Eingaben des Aufrufs enthalten: nie ausgeben
        raise _AufrufFehler


def _kurs_id(wert: str) -> int:
    if re.fullmatch(r"[1-9][0-9]*", wert) is None:
        raise _AufrufFehler
    return int(wert)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="panda-sync",
        description="Spiegelt PANDA, PAUL und Uni-Web einseitig in die lokale Ablage.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("--quelle", choices=list(QUELLEN), help="nur diese Quelle (Standard: alle)")
    parser.add_argument("--kurs", type=_kurs_id, help="positive Kurs-ID, nur mit --quelle panda")
    parser.add_argument("--dry-run", action="store_true", help="geplante Änderungen nur loggen, nichts schreiben")
    return parser


def main(argv: list[str] | None = None) -> int:
    register = SecretRegister()
    try:
        argumente = _parser().parse_args(argv)
        lauf_id = os.environ.get("PANDA_LAUF_ID")
        if lauf_id is not None and re.fullmatch(r"[0-9a-f]{16}", lauf_id) is None:
            raise _AufrufFehler
        if argumente.kurs is not None and argumente.quelle != "panda":
            raise _AufrufFehler
    except _AufrufFehler:
        Log.nur_stderr(register, streng=False).ereignis(stufe="fehler", fehler=Fehler.UNGUELTIGER_AUFRUF)
        return EXIT_AUFRUF
    except SystemExit as ende:  # --help
        return ende.code if isinstance(ende.code, int) else EXIT_AUFRUF

    wurzel = Path(os.environ.get("PANDA_ROOT", ".")).absolute()
    if not _verzeichnisse_bereit(wurzel, register):
        return EXIT_AUFRUF
    # Nie zwei Syncs zugleich; der Kodierdienst nimmt sie nur für einen Commit (Plan Medien-zweistufig §5).
    try:
        ablagesperre = sperre.nimm(wurzel)
    except sperre.Gesperrt:
        Log.nur_stderr(register, streng=False).ereignis(stufe="fehler", fehler=Fehler.ABLAGE_GESPERRT)
        return EXIT_AUFRUF
    except OSError:
        Log.nur_stderr(register, streng=False).ereignis(
            stufe="fehler", fehler=Fehler.INTERNER_FEHLER, ort="panda_sync.cli:main"
        )
        return EXIT_FEHLER
    try:
        return _mit_sperre(argumente, wurzel, register, lauf_id)
    finally:
        ablagesperre.freigeben()


def _mit_sperre(argumente, wurzel: Path, register: SecretRegister, lauf_id: str | None) -> int:
    try:
        log = Log.oeffne(wurzel / "logs", register, streng=False, lauf=lauf_id)
    except OSError:
        Log.nur_stderr(register, streng=False).ereignis(
            stufe="fehler", fehler=Fehler.INTERNER_FEHLER, ort="panda_sync.cli:main"
        )
        return EXIT_FEHLER

    alte_kanaele = (sys.excepthook, threading.excepthook, warnings.showwarning)
    try:
        installiere_fehlerkanaele(log)
        zaehme_bibliotheken(log)
        return _lauf(argumente, wurzel, register, log)
    except BaseException as ausnahme:
        log.ereignis(stufe="fehler", fehler=Fehler.INTERNER_FEHLER, ort=ort_von(ausnahme))
        return EXIT_FEHLER
    finally:
        entzaehme_bibliotheken()
        sys.excepthook, threading.excepthook, warnings.showwarning = alte_kanaele
        log.schliessen()


def _verzeichnisse_bereit(wurzel: Path, register: SecretRegister) -> bool:
    """Schreib-/Leserechte vor Requests prüfen: Exit 4, kein interner Fehler."""
    meldung = Log.nur_stderr(register, streng=False)
    bereit = True
    for name in (*SCHREIBBAR, *LESBAR):
        pfad = wurzel / name
        if pfad.is_symlink() or not pfad.is_dir():
            fehler = Fehler.VERZEICHNIS_FEHLT
        elif name in SCHREIBBAR and not os.access(pfad, os.W_OK | os.X_OK):
            fehler = Fehler.VERZEICHNIS_NICHT_BESCHREIBBAR
        elif not os.access(pfad, os.R_OK | os.X_OK):
            fehler = Fehler.VERZEICHNIS_NICHT_LESBAR
        else:
            continue
        meldung.ereignis(stufe="fehler", schritt=f"pruefe_{name}", fehler=fehler)
        bereit = False
    return bereit


def _lauf(argumente, wurzel: Path, register: SecretRegister, log: Log) -> int:
    if argumente.kurs is not None:
        quellen = [QUELLEN["panda"](kurs=argumente.kurs)]
    else:
        quellen = [QUELLEN[argumente.quelle]()] if argumente.quelle else [q() for q in QUELLEN.values()]
    log.ereignis(schritt="lauf_start", quelle=argumente.quelle, ids=[argumente.kurs] if argumente.kurs else None,
                 vergleich="dry_run" if argumente.dry_run else "schreibend")

    zugang = None
    if any(q.braucht_zugang for q in quellen):
        try:
            zugang = lade_zugang(os.environ.get("PANDA_ZUGANG_DATEI", STANDARD_PFAD), register,
                                 format=os.environ.get("PANDA_ZUGANG_FORMAT", "datei"))
        except ZugangFehlt:
            log.ereignis(stufe="fehler", fehler=Fehler.ZUGANG_FEHLT)
            return EXIT_AUFRUF

    kontext = Kontext()
    ablage = Ablage(wurzel, register, log, dry_run=argumente.dry_run)
    transport = Transport()
    bereiche: list[Bereich] = []
    try:
        for quelle in quellen:
            client = PolicyClient(kontext, log, register, transport, quelle=quelle.name)
            umgebung = Umgebung(client, kontext, ablage, log, register, argumente.dry_run, zugang)
            try:
                neue = quelle.synchronisiere(umgebung)
            except Exception as ausnahme:
                log.ereignis(stufe="fehler", quelle=quelle.name, fehler=Fehler.INTERNER_FEHLER, ort=ort_von(ausnahme))
                neue = [Bereich(quelle.name, Zustand.UNVOLLSTAENDIG, Fehler.INTERNER_FEHLER)]
            bereiche.extend(neue)
            protokolliere_bereiche(log, quelle.name, neue)
            for kurs, dateien in getattr(quelle, "bestaetigte_dateien", {}).items():
                log.ereignis(quelle=quelle.name, kennzahl="bestaetigte_dateien", ids=[kurs], wert=len(dateien))
            for kurs, dateien in getattr(quelle, "ausstehende_dateien", {}).items():
                log.ereignis(quelle=quelle.name, kennzahl="kodierung_ausstehend", ids=[kurs], wert=len(dateien))
            log.netz_abschluss(quelle.name)
    finally:
        transport.schliessen()

    if kontext.abgebrochen is not None:  # D35, N-18: Abbruch ist immer Exit 1
        log.ereignis(stufe="fehler", fehler=kontext.abgebrochen)
    code = exit_code(bereiche, fehler=kontext.abgebrochen is not None)
    if not argumente.dry_run:
        state.vermerke_lauf(ablage, exit_code=code)
    log.ereignis(schritt="lauf_ende", kennzahl="exit_code", wert=code, anzahl=len(bereiche))
    return code
