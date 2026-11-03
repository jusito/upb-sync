"""Lauf-Log: JSON Lines mit fester Positivliste (Notizen §4, spec.md §7.1).

Erste Linie: Jedes Feld ist typisiert und geprüft, Freitext gibt es nicht.
Zweite Linie: Das SecretRegister prüft jede fertige Zeile; ein Treffer ersetzt
die Zeile durch `fehler=secret_gefiltert`.

Ziel: `logs/<UTC-Zeitstempel>.log` (Kodierdienst: `logs/kodierung-<UTC-Zeitstempel>.log`), kompakt auch
auf stderr. stdout bleibt leer.
"""

import json
import logging
import re
import secrets
import sys
import threading
import warnings
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from panda_sync.ausgabe.fehler import Fehler, ort_von
from panda_sync.geheim.register import SecretRegister
from panda_sync.netz.regeln import host_bekannt

_BEZEICHNER = re.compile(r"[a-z][a-z0-9_]{0,39}")
_REGEL = re.compile(r"[PVACWY][0-9]{1,2}")
_ORT = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,99}:[A-Za-z_<>][A-Za-z0-9_<>]{0,99}")
_LAUF = re.compile(r"[0-9a-f]{16}")
_METHODEN = frozenset(("GET", "POST", "PUT", "HEAD", "DELETE", "PATCH", "OPTIONS", "CONNECT", "TRACE"))
_STUFEN = frozenset(("info", "warnung", "fehler"))
_QUELLEN = frozenset(("panda", "paul", "uni-web"))
_FEHLER = frozenset(f.value for f in Fehler)


def _ganzzahl(w, minimum=0, maximum=None) -> bool:
    return type(w) is int and w >= minimum and (maximum is None or w <= maximum)


def _zahl(w) -> bool:
    return type(w) in (int, float)


PRUEFER = {
    "stufe": lambda w: w in _STUFEN,
    "quelle": lambda w: w in _QUELLEN,
    "schritt": lambda w: isinstance(w, str) and _BEZEICHNER.fullmatch(w) is not None,
    "regel": lambda w: isinstance(w, str) and _REGEL.fullmatch(w) is not None,
    "methode": lambda w: w in _METHODEN,
    "host": lambda w: isinstance(w, str) and host_bekannt(w),
    "ids": lambda w: isinstance(w, list) and len(w) <= 50 and all(_ganzzahl(i) for i in w),
    "status": lambda w: _ganzzahl(w, 100, 599),
    "dauer_ms": _ganzzahl,
    "bytes": _ganzzahl,
    "fehler": lambda w: isinstance(w, str) and w in _FEHLER,
    "ort": lambda w: isinstance(w, str) and _ORT.fullmatch(w) is not None,
    "kennzahl": lambda w: isinstance(w, str) and _BEZEICHNER.fullmatch(w) is not None,
    "wert": _zahl,
    "vergleich": lambda w: isinstance(w, str) and _BEZEICHNER.fullmatch(w) is not None,
    "anzahl": _ganzzahl,
}
REIHENFOLGE = ("zeit", "lauf", *PRUEFER)


class LogFeldUnzulaessig(Exception):
    """Feld nicht in der Positivliste oder Wert ungültig. Trägt nur den Feldnamen."""


def neue_lauf_id() -> str:
    return secrets.token_hex(8)


def _jetzt() -> datetime:
    return datetime.now(UTC)


class Log:
    def __init__(self, datei, register: SecretRegister, *, lauf: str, streng: bool, stderr=None):
        self._datei = datei
        self._register = register
        self.lauf = lauf
        self._streng = streng
        self._stderr = stderr if stderr is not None else sys.stderr
        self._sperre = threading.Lock()
        self._netz = Counter()

    @classmethod
    def oeffne(cls, verzeichnis: Path, register: SecretRegister, *, streng: bool, stderr=None, lauf=None,
               praefix: str = "") -> "Log":
        verzeichnis = Path(verzeichnis)
        verzeichnis.mkdir(parents=True, exist_ok=True)
        stempel = _jetzt().strftime("%Y%m%dT%H%M%SZ")
        for n in range(1000):
            name = f"{praefix}{stempel}.log" if n == 0 else f"{praefix}{stempel}-{n}.log"
            try:
                datei = open(verzeichnis / name, "x", encoding="utf-8")
                break
            except FileExistsError:
                continue
        else:
            raise FileExistsError
        return cls(datei, register, lauf=lauf or neue_lauf_id(), streng=streng, stderr=stderr)

    @classmethod
    def nur_stderr(cls, register: SecretRegister, *, streng: bool, stderr=None, lauf=None) -> "Log":
        return cls(None, register, lauf=lauf or neue_lauf_id(), streng=streng, stderr=stderr)

    def _pruefe(self, felder: dict) -> tuple[dict, bool]:
        gueltig, verworfen = {}, False
        for name, wert in felder.items():
            if wert is None:
                continue
            if isinstance(wert, Fehler):
                wert = wert.value
            pruefer = PRUEFER.get(name)
            if pruefer is None or not pruefer(wert):
                if self._streng:
                    raise LogFeldUnzulaessig(name if name in PRUEFER else "unbekannt")
                verworfen = True
                continue
            gueltig[name] = wert
        return gueltig, verworfen

    def ereignis(self, **felder) -> None:
        gueltig, verworfen = self._pruefe(felder)
        # Nur tatsächliche Request-/Ablehnungsereignisse, keine gelesenen Redirectziele.
        if 'methode' in gueltig:
            art = 'gesendet' if 'dauer_ms' in gueltig else 'abgelehnt' if 'fehler' in gueltig else None
            if art is not None:
                with self._sperre:
                    self._netz[(gueltig.get('quelle'), art)] += 1
        self._schreibe(gueltig)
        if verworfen:
            self._schreibe({"stufe": "warnung", "fehler": Fehler.LOG_FELD_UNZULAESSIG.value})

    def netz_abschluss(self, quelle: str) -> None:
        """Fester Gegenbeleg zu den ausgegebenen Requestzeilen, vor dem CLI-Laufabschluss."""
        with self._sperre:
            gesendet = self._netz[(quelle, 'gesendet')]
            abgelehnt = self._netz[(quelle, 'abgelehnt')]
        self.ereignis(schritt='netz_abschluss', quelle=quelle, kennzahl='requests',
                      wert=gesendet, anzahl=abgelehnt)

    def _schreibe(self, felder: dict) -> None:
        kopf = {"zeit": _jetzt().strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "lauf": self.lauf}
        zeile = {**kopf, "stufe": "info", **felder}
        text = json.dumps({k: zeile[k] for k in REIHENFOLGE if k in zeile}, ensure_ascii=False)
        kompakt = self._kompakt(zeile)
        if self._register.enthaelt_struktur(zeile) or self._register.enthaelt(text) or self._register.enthaelt(kompakt):
            zeile = {**kopf, "stufe": "fehler", "fehler": Fehler.SECRET_GEFILTERT.value}
            text = json.dumps(zeile, ensure_ascii=False)
            kompakt = self._kompakt(zeile)
        with self._sperre:
            if self._datei is not None:
                self._datei.write(text + "\n")
                self._datei.flush()
            self._stderr.write(kompakt + "\n")
            self._stderr.flush()

    @staticmethod
    def _kompakt(zeile: dict) -> str:
        stufe = {"info": "INFO", "warnung": "WARN", "fehler": "ERROR"}[zeile.get("stufe", "info")]
        teile = [f"{k}={json.dumps(zeile[k], ensure_ascii=False) if k == 'ids' else zeile[k]}"
                 for k in REIHENFOLGE if k in zeile and k not in ("zeit", "lauf", "stufe")]
        return f"[panda-sync][{stufe}] " + " ".join(teile)

    def schliessen(self) -> None:
        with self._sperre:
            if self._datei is not None:
                self._datei.close()
                self._datei = None


# Bibliothekslogging (Plan §2.3): Handler entfernen, Nachrichten verwerfen.

_ROOT_HANDLER: logging.Handler | None = None
_AKTIV: Log | None = None
_STUFE_AUS_LEVEL = ((logging.ERROR, "fehler"), (logging.WARNING, "warnung"), (0, "info"))


def _ort_aus_loggername(name: str) -> str:
    modul = re.sub(r"[^A-Za-z0-9_.]", "_", name or "root")[:100]
    if not re.match(r"[A-Za-z_]", modul):
        modul = "_" + modul[:99]
    return f"{modul}:log"


class _VerwerfenderHandler(logging.Handler):
    def __init__(self, log: Log):
        super().__init__(level=logging.WARNING)
        self._log = log

    def emit(self, record: logging.LogRecord) -> None:
        stufe = next(s for level, s in _STUFE_AUS_LEVEL if record.levelno >= level)
        try:
            self._log.ereignis(stufe=stufe, fehler=Fehler.BIBLIOTHEK_LOG, ort=_ort_aus_loggername(record.name))
        except Exception:
            pass

    def handleError(self, record) -> None:  # nie Traceback mit Nachricht ausgeben
        pass


def zaehme_bibliotheken(log: Log) -> None:
    """Beim Start und nach jedem Fremdimport aufrufen (in E nach `yt_dlp`)."""
    global _ROOT_HANDLER
    logging.lastResort = None
    for logger in list(logging.root.manager.loggerDict.values()):
        if isinstance(logger, logging.Logger):
            for h in list(logger.handlers):
                logger.removeHandler(h)
            logger.propagate = True
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    _ROOT_HANDLER = _VerwerfenderHandler(log)
    root.addHandler(_ROOT_HANDLER)
    root.setLevel(logging.WARNING)


def entzaehme_bibliotheken() -> None:
    global _ROOT_HANDLER
    if _ROOT_HANDLER is not None:
        logging.getLogger().removeHandler(_ROOT_HANDLER)
        _ROOT_HANDLER = None


# Fehlerkanäle (Plan §2.3): nur Klasse bzw. Kategorie und Ort.


def _excepthook(typ, wert, tb) -> None:
    if _AKTIV is not None and wert is not None:
        _AKTIV.ereignis(stufe="fehler", fehler=Fehler.INTERNER_FEHLER, ort=ort_von(wert))


def _thread_excepthook(args) -> None:
    if _AKTIV is not None and args.exc_value is not None:
        _AKTIV.ereignis(stufe="fehler", fehler=Fehler.INTERNER_FEHLER, ort=ort_von(args.exc_value))


def _zeige_warnung(message, category, filename, lineno, file=None, line=None) -> None:
    if _AKTIV is not None:
        name = re.sub(r"[^A-Za-z0-9_]", "_", getattr(category, "__name__", "Warning"))
        modul = re.sub(r"[^A-Za-z0-9_.]", "_", getattr(category, "__module__", "unbekannt"))
        _AKTIV.ereignis(stufe="warnung", fehler=Fehler.PYTHON_WARNUNG, ort=f"{modul}:{name}")


def installiere_fehlerkanaele(log: Log) -> None:
    global _AKTIV
    _AKTIV = log
    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook
    warnings.showwarning = _zeige_warnung
