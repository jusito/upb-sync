"""Run log: JSON Lines with a fixed allowlist (notes §4, spec.md §7.1).

First line of defense: every field is typed and checked, there is no free text.
Second line: the SecretRegister checks every finished line; a match replaces
the line with `error=secret_filtered`.

Target: `logs/<UTC timestamp>.log` (encoding service: `logs/encoding-<UTC timestamp>.log`), compact also
on stderr. stdout stays empty.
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

from upb_sync_core.build_info import COMMIT, UNKNOWN, VERSION
from upb_sync_core.output.errors import ErrorCode, location_of
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.net.rules import host_known

_IDENTIFIER = re.compile(r"[a-z][a-z0-9_]{0,39}")
_RULE = re.compile(r"[PVACWYK][0-9]{1,2}")
_LOCATION = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,99}:[A-Za-z_<>][A-Za-z0-9_<>]{0,99}")
_RUN = re.compile(r"[0-9a-f]{16}")
_METHODS = frozenset(("GET", "POST", "PUT", "HEAD", "DELETE", "PATCH", "OPTIONS", "CONNECT", "TRACE", "PROPFIND",
                      "MKCALENDAR"))
_SEVERITIES = frozenset(("info", "warning", "error"))
_SOURCES = frozenset(("panda", "paul", "uni-web"))
_ERROR = frozenset(f.value for f in ErrorCode)
# Plan ops-diagnostics §4.3 (D74): extension class of a file, never its name.
FILE_CLASSES = frozenset(("pdf", "html", "text", "office", "image", "video", "audio", "archive", "code", "none",
                          "other"))


def _integer(w, minimum=0, maximum=None) -> bool:
    return type(w) is int and w >= minimum and (maximum is None or w <= maximum)


def _number(w) -> bool:
    return type(w) in (int, float)


CHECKER = {
    "level": lambda w: w in _SEVERITIES,
    "source": lambda w: w in _SOURCES,
    "step": lambda w: isinstance(w, str) and _IDENTIFIER.fullmatch(w) is not None,
    "rule": lambda w: isinstance(w, str) and _RULE.fullmatch(w) is not None,
    "method": lambda w: w in _METHODS,
    # the calendar service names its DAV host only by the fixed value `dav` (plan calendar-sync §11, D114)
    "host": lambda w: isinstance(w, str) and (host_known(w) or w == "dav"),
    "ids": lambda w: isinstance(w, list) and len(w) <= 50 and all(_integer(i) for i in w),
    "status": lambda w: _integer(w, 100, 599),
    "duration_ms": _integer,
    "bytes": _integer,
    "error": lambda w: isinstance(w, str) and w in _ERROR,
    "location": lambda w: isinstance(w, str) and _LOCATION.fullmatch(w) is not None,
    "metric": lambda w: isinstance(w, str) and _IDENTIFIER.fullmatch(w) is not None,
    "value": _number,
    "comparison": lambda w: isinstance(w, str) and _IDENTIFIER.fullmatch(w) is not None,
    "count": _integer,
    "version": lambda w: isinstance(w, str) and VERSION.fullmatch(w) is not None,
    "commit": lambda w: isinstance(w, str) and (w == UNKNOWN or COMMIT.fullmatch(w) is not None),
    "video_preset": lambda w: w in ("veryslow", "medium"),
    "video_threads": lambda w: w in ("auto", "1"),
    "file_class": lambda w: w in FILE_CLASSES,
}
ORDER = ("time", "run", *CHECKER)


class LogFieldInadmissible(Exception):
    """Field not in the allowlist or value invalid. Carries only the field name."""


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
                    raise LogFieldInadmissible(name if name in CHECKER else "unknown")
                discarded = True
                continue
            valid[name] = val
        return valid, discarded

    def event(self, **fields) -> None:
        valid, discarded = self._check(fields)
        # Only actual request/rejection events, no read redirect targets.
        if 'method' in valid:
            kind = 'sent' if 'duration_ms' in valid else 'rejected' if 'error' in valid else None
            if kind is not None:
                with self._lock:
                    self._net[(valid.get('source'), kind)] += 1
        self._write(valid)
        if discarded:
            self._write({"level": "warning", "error": ErrorCode.LOG_FIELD_INADMISSIBLE.value})

    def net_completion(self, source: str) -> None:
        """Fixed counter-evidence for the emitted request lines, before the CLI run completion."""
        with self._lock:
            sent = self._net[(source, 'sent')]
            rejected = self._net[(source, 'rejected')]
        self.event(step='net_completion', source=source, metric='requests',
                      value=sent, count=rejected)

    def _write(self, fields: dict) -> None:
        head = {"time": _now().strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "run": self.run}
        line = {**head, "level": "info", **fields}
        text = json.dumps({k: line[k] for k in ORDER if k in line}, ensure_ascii=False)
        compact = self._compact(line)
        if self._register.contains_structure(line) or self._register.contains(text) or self._register.contains(compact):
            line = {**head, "level": "error", "error": ErrorCode.SECRET_FILTERED.value}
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
        severity = {"info": "INFO", "warning": "WARN", "error": "ERROR"}[line.get("level", "info")]
        parts = [f"{k}={json.dumps(line[k], ensure_ascii=False) if k == 'ids' else line[k]}"
                 for k in ORDER if k in line and k not in ("time", "run", "level")]
        return f"[upb-sync][{severity}] " + " ".join(parts)

    def close(self) -> None:
        with self._lock:
            if self._file is not None:
                self._file.close()
                self._file = None


# Library logging (plan §2.3): remove handlers, discard messages.

_ROOT_HANDLER: logging.Handler | None = None
_ACTIVE: Log | None = None
_SEVERITY_FROM_LEVEL = ((logging.ERROR, "error"), (logging.WARNING, "warning"), (0, "info"))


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
            self._log.event(level=severity, error=ErrorCode.LIBRARY_LOG, location=_location_from_logger_name(record.name))
        except Exception:
            pass

    def handleError(self, record) -> None:  # never print a traceback with a message
        pass


def tame_libraries(log: Log) -> None:
    """Call at startup and after every third-party import (in E after `yt_dlp`)."""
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


# Error channels (plan §2.3): only class or category and location.


def _excepthook(type, val, tb) -> None:
    if _ACTIVE is not None and val is not None:
        _ACTIVE.event(level="error", error=ErrorCode.INTERNAL_ERROR, location=location_of(val))


def _thread_excepthook(args) -> None:
    if _ACTIVE is not None and args.exc_value is not None:
        _ACTIVE.event(level="error", error=ErrorCode.INTERNAL_ERROR, location=location_of(args.exc_value))


def _show_warning(message, category, filename, lineno, file=None, line=None) -> None:
    if _ACTIVE is not None:
        name = re.sub(r"[^A-Za-z0-9_]", "_", getattr(category, "__name__", "Warning"))
        module_name = re.sub(r"[^A-Za-z0-9_.]", "_", getattr(category, "__module__", "unknown"))
        _ACTIVE.event(level="warning", error=ErrorCode.PYTHON_WARNING, location=f"{module_name}:{name}")


def install_error_channels(log: Log) -> None:
    global _ACTIVE
    _ACTIVE = log
    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook
    warnings.showwarning = _show_warning
