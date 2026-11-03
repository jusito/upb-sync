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

from panda_sync.output.errors import ErrorCode, location_of
from panda_sync.secret.register import SecretRegister
from panda_sync.net.rules import host_known

_IDENTIFIER = re.compile(r"[a-z][a-z0-9_]{0,39}")
_RULE = re.compile(r"[PVACWY][0-9]{1,2}")
_LOCATION = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,99}:[A-Za-z_<>][A-Za-z0-9_<>]{0,99}")
_RUN = re.compile(r"[0-9a-f]{16}")
_METHODS = frozenset(("GET", "POST", "PUT", "HEAD", "DELETE", "PATCH", "OPTIONS", "CONNECT", "TRACE"))
_SEVERITIES = frozenset(("info", "warnung", "fehler"))
_SOURCES = frozenset(("panda", "paul", "uni-web"))
_ERROR = frozenset(f.value for f in ErrorCode)


def _integer(w, minimum=0, maximum=None) -> bool:
    return type(w) is int and w >= minimum and (maximum is None or w <= maximum)


def _number(w) -> bool:
    return type(w) in (int, float)


CHECKER = {
    "stufe": lambda w: w in _SEVERITIES,
    "quelle": lambda w: w in _SOURCES,
    "schritt": lambda w: isinstance(w, str) and _IDENTIFIER.fullmatch(w) is not None,
    "regel": lambda w: isinstance(w, str) and _RULE.fullmatch(w) is not None,
    "methode": lambda w: w in _METHODS,
    "host": lambda w: isinstance(w, str) and host_known(w),
    "ids": lambda w: isinstance(w, list) and len(w) <= 50 and all(_integer(i) for i in w),
    "status": lambda w: _integer(w, 100, 599),
    "dauer_ms": _integer,
    "bytes": _integer,
    "fehler": lambda w: isinstance(w, str) and w in _ERROR,
    "ort": lambda w: isinstance(w, str) and _LOCATION.fullmatch(w) is not None,
    "kennzahl": lambda w: isinstance(w, str) and _IDENTIFIER.fullmatch(w) is not None,
    "wert": _number,
    "vergleich": lambda w: isinstance(w, str) and _IDENTIFIER.fullmatch(w) is not None,
    "anzahl": _integer,
}
ORDER = ("zeit", "lauf", *CHECKER)


class LogFieldInadmissible(Exception):
    """Feld nicht in der Positivliste oder Wert ungültig. Trägt nur den Feldnamen."""


def new_run_id() -> str:
    return secrets.token_hex(8)


def _now() -> datetime:
    return datetime.now(UTC)


class Log:
    def __init__(self, file, register: SecretRegister, *, run: str, strict: bool, stderr=None):
        self._file = file
        self._register = register
        self.run = run
        self._strict = strict
        self._stderr = stderr if stderr is not None else sys.stderr
        self._lock = threading.Lock()
        self._net = Counter()

    @classmethod
    def open_in(cls, directory: Path, register: SecretRegister, *, strict: bool, stderr=None, run=None,
               prefix: str = "") -> "Log":
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = _now().strftime("%Y%m%dT%H%M%SZ")
        for n in range(1000):
            name = f"{prefix}{stamp}.log" if n == 0 else f"{prefix}{stamp}-{n}.log"
            try:
                file = open(directory / name, "x", encoding="utf-8")
                break
            except FileExistsError:
                continue
        else:
            raise FileExistsError
        return cls(file, register, run=run or new_run_id(), strict=strict, stderr=stderr)

    @classmethod
    def only_stderr(cls, register: SecretRegister, *, strict: bool, stderr=None, run=None) -> "Log":
        return cls(None, register, run=run or new_run_id(), strict=strict, stderr=stderr)

    def _check(self, fields: dict) -> tuple[dict, bool]:
        valid, discarded = {}, False
        for name, val in fields.items():
            if val is None:
                continue
            if isinstance(val, ErrorCode):
                val = val.value
            checker = CHECKER.get(name)
            if checker is None or not checker(val):
                if self._strict:
                    raise LogFieldInadmissible(name if name in CHECKER else "unbekannt")
                discarded = True
                continue
            valid[name] = val
        return valid, discarded

    def event(self, **fields) -> None:
        valid, discarded = self._check(fields)
        # Nur tatsächliche Request-/Ablehnungsereignisse, keine gelesenen Redirectziele.
        if 'methode' in valid:
            kind = 'gesendet' if 'dauer_ms' in valid else 'abgelehnt' if 'fehler' in valid else None
            if kind is not None:
                with self._lock:
                    self._net[(valid.get('quelle'), kind)] += 1
        self._write(valid)
        if discarded:
            self._write({"stufe": "warnung", "fehler": ErrorCode.LOG_FIELD_INADMISSIBLE.value})

    def net_completion(self, quelle: str) -> None:
        """Fester Gegenbeleg zu den ausgegebenen Requestzeilen, vor dem CLI-Laufabschluss."""
        with self._lock:
            sent = self._net[(quelle, 'gesendet')]
            rejected = self._net[(quelle, 'abgelehnt')]
        self.event(schritt='netz_abschluss', quelle=quelle, kennzahl='requests',
                      wert=sent, anzahl=rejected)

    def _write(self, fields: dict) -> None:
        head = {"zeit": _now().strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "lauf": self.run}
        line = {**head, "stufe": "info", **fields}
        text = json.dumps({k: line[k] for k in ORDER if k in line}, ensure_ascii=False)
        compact = self._compact(line)
        if self._register.contains_structure(line) or self._register.contains(text) or self._register.contains(compact):
            line = {**head, "stufe": "fehler", "fehler": ErrorCode.SECRET_FILTERED.value}
            text = json.dumps(line, ensure_ascii=False)
            compact = self._compact(line)
        with self._lock:
            if self._file is not None:
                self._file.write(text + "\n")
                self._file.flush()
            self._stderr.write(compact + "\n")
            self._stderr.flush()

    @staticmethod
    def _compact(line: dict) -> str:
        severity = {"info": "INFO", "warnung": "WARN", "fehler": "ERROR"}[line.get("stufe", "info")]
        teile = [f"{k}={json.dumps(line[k], ensure_ascii=False) if k == 'ids' else line[k]}"
                 for k in ORDER if k in line and k not in ("zeit", "lauf", "stufe")]
        return f"[panda-sync][{severity}] " + " ".join(teile)

    def close(self) -> None:
        with self._lock:
            if self._file is not None:
                self._file.close()
                self._file = None


# Bibliothekslogging (Plan §2.3): Handler entfernen, Nachrichten verwerfen.

_ROOT_HANDLER: logging.Handler | None = None
_ACTIVE: Log | None = None
_SEVERITY_FROM_LEVEL = ((logging.ERROR, "fehler"), (logging.WARNING, "warnung"), (0, "info"))


def _location_from_logger_name(name: str) -> str:
    module_name = re.sub(r"[^A-Za-z0-9_.]", "_", name or "root")[:100]
    if not re.match(r"[A-Za-z_]", module_name):
        module_name = "_" + module_name[:99]
    return f"{module_name}:log"


class _DiscardingHandler(logging.Handler):
    def __init__(self, log: Log):
        super().__init__(level=logging.WARNING)
        self._log = log

    def emit(self, record: logging.LogRecord) -> None:
        severity = next(s for level, s in _SEVERITY_FROM_LEVEL if record.levelno >= level)
        try:
            self._log.event(stufe=severity, fehler=ErrorCode.LIBRARY_LOG, ort=_location_from_logger_name(record.name))
        except Exception:
            pass

    def handleError(self, record) -> None:  # nie Traceback mit Nachricht ausgeben
        pass


def tame_libraries(log: Log) -> None:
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
    _ROOT_HANDLER = _DiscardingHandler(log)
    root.addHandler(_ROOT_HANDLER)
    root.setLevel(logging.WARNING)


def untame_libraries() -> None:
    global _ROOT_HANDLER
    if _ROOT_HANDLER is not None:
        logging.getLogger().removeHandler(_ROOT_HANDLER)
        _ROOT_HANDLER = None


# Fehlerkanäle (Plan §2.3): nur Klasse bzw. Kategorie und Ort.


def _excepthook(typ, val, tb) -> None:
    if _ACTIVE is not None and val is not None:
        _ACTIVE.event(stufe="fehler", fehler=ErrorCode.INTERNAL_ERROR, ort=location_of(val))


def _thread_excepthook(args) -> None:
    if _ACTIVE is not None and args.exc_value is not None:
        _ACTIVE.event(stufe="fehler", fehler=ErrorCode.INTERNAL_ERROR, ort=location_of(args.exc_value))


def _show_warning(message, category, filename, lineno, file=None, line=None) -> None:
    if _ACTIVE is not None:
        name = re.sub(r"[^A-Za-z0-9_]", "_", getattr(category, "__name__", "Warning"))
        module_name = re.sub(r"[^A-Za-z0-9_.]", "_", getattr(category, "__module__", "unbekannt"))
        _ACTIVE.event(stufe="warnung", fehler=ErrorCode.PYTHON_WARNING, ort=f"{module_name}:{name}")


def install_error_channels(log: Log) -> None:
    global _ACTIVE
    _ACTIVE = log
    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook
    warnings.showwarning = _show_warning
