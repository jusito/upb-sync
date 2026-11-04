"""Entry point `panda-sync`: source selection, run, exit code, top-level error handling.

stdout stays empty except for `--help`. Errors go to the log only as code and
`ort`, never as text (spec.md §7.1). An invalid call and a missing secret end
with 4 (plan A-2), because argparse's own 2 would mean "deferred".
"""

import argparse
import os
import re
import sys
import threading
import warnings
from pathlib import Path

from panda_sync.storage import lock, state
from panda_sync.storage.storage import Storage
from panda_sync.output.errors import ErrorCode, location_of
from panda_sync.output.log import Log, untame_libraries, install_error_channels, tame_libraries
from panda_sync.output.pilot_report import log_areas
from panda_sync.secret.register import SecretRegister
from panda_sync.secret.credentials import DEFAULT_PATH, CredentialsMissing
from panda_sync.secret.credentials import load as load_credentials
from panda_sync.run import EXIT_USAGE, EXIT_ERROR, Area, AreaStatus, exit_code
from panda_sync.net.client import PolicyClient
from panda_sync.net.context import Context
from panda_sync.net.transport import Transport
from panda_sync.sources.base import Environment
from panda_sync.sources.panda import PandaSource
from panda_sync.sources.paul import PaulSource
from panda_sync.sources.uni_web import UniWebSource

SOURCES = {"panda": PandaSource, "paul": PaulSource, "uni-web": UniWebSource}
WRITABLE = ("data", "abgaben", "logs", "state")
READABLE = ("config",)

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


class _CallError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # The message can contain inputs of the call: never print it
        raise _CallError


def _course_id(val: str) -> int:
    if re.fullmatch(r"[1-9][0-9]*", val) is None:
        raise _CallError
    return int(val)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="panda-sync",
        description="Spiegelt PANDA, PAUL und Uni-Web einseitig in die lokale Ablage.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("--quelle", choices=list(SOURCES), help="nur diese Quelle (Standard: alle)")
    parser.add_argument("--kurs", type=_course_id, help="positive Kurs-ID, nur mit --quelle panda")
    parser.add_argument("--dry-run", action="store_true", help="geplante Änderungen nur loggen, nichts schreiben")
    return parser


def main(argv: list[str] | None = None) -> int:
    register = SecretRegister()
    try:
        arguments = _parser().parse_args(argv)
        run_id = os.environ.get("PANDA_LAUF_ID")
        if run_id is not None and re.fullmatch(r"[0-9a-f]{16}", run_id) is None:
            raise _CallError
        if arguments.kurs is not None and arguments.quelle != "panda":
            raise _CallError
    except _CallError:
        Log.only_stderr(register, strict=False).event(stufe="fehler", fehler=ErrorCode.INVALID_CALL)
        return EXIT_USAGE
    except SystemExit as finish:  # --help
        return finish.code if isinstance(finish.code, int) else EXIT_USAGE

    root = Path(os.environ.get("PANDA_ROOT", ".")).absolute()
    if not _directories_ready(root, register):
        return EXIT_USAGE
    # Never two syncs at once; the encoding service takes the lock only for one commit (plan Medien-zweistufig §5).
    try:
        storage_lock = lock.take(root)
    except lock.Blocked:
        Log.only_stderr(register, strict=False).event(stufe="fehler", fehler=ErrorCode.STORAGE_BLOCKED)
        return EXIT_USAGE
    except OSError:
        Log.only_stderr(register, strict=False).event(
            stufe="fehler", fehler=ErrorCode.INTERNAL_ERROR, ort="panda_sync.cli:main"
        )
        return EXIT_ERROR
    try:
        return _with_lock(arguments, root, register, run_id)
    finally:
        storage_lock.release()


def _with_lock(arguments, root: Path, register: SecretRegister, run_id: str | None) -> int:
    try:
        log = Log.open_in(root / "logs", register, strict=False, run=run_id)
    except OSError:
        Log.only_stderr(register, strict=False).event(
            stufe="fehler", fehler=ErrorCode.INTERNAL_ERROR, ort="panda_sync.cli:main"
        )
        return EXIT_ERROR

    old_channels = (sys.excepthook, threading.excepthook, warnings.showwarning)
    try:
        install_error_channels(log)
        tame_libraries(log)
        return _run(arguments, root, register, log)
    except BaseException as exception:
        log.event(stufe="fehler", fehler=ErrorCode.INTERNAL_ERROR, ort=location_of(exception))
        return EXIT_ERROR
    finally:
        untame_libraries()
        sys.excepthook, threading.excepthook, warnings.showwarning = old_channels
        log.close()


def _directories_ready(root: Path, register: SecretRegister) -> bool:
    """Check write/read permissions before any request: exit 4, not an internal error."""
    message = Log.only_stderr(register, strict=False)
    ready = True
    for name in (*WRITABLE, *READABLE):
        path = root / name
        if path.is_symlink() or not path.is_dir():
            error = ErrorCode.DIRECTORY_MISSING
        elif name in WRITABLE and not os.access(path, os.W_OK | os.X_OK):
            error = ErrorCode.DIRECTORY_NOT_WRITABLE
        elif not os.access(path, os.R_OK | os.X_OK):
            error = ErrorCode.DIRECTORY_NOT_READABLE
        else:
            continue
        message.event(stufe="fehler", schritt=f"pruefe_{name}", fehler=error)
        ready = False
    return ready


def _run(arguments, root: Path, register: SecretRegister, log: Log) -> int:
    if arguments.kurs is not None:
        sources = [SOURCES["panda"](kurs=arguments.kurs)]
    else:
        sources = [SOURCES[arguments.quelle]()] if arguments.quelle else [q() for q in SOURCES.values()]
    log.event(schritt="lauf_start", quelle=arguments.quelle, ids=[arguments.kurs] if arguments.kurs else None,
                 vergleich="dry_run" if arguments.dry_run else "schreibend")

    credentials = None
    if any(q.needs_credentials for q in sources):
        try:
            credentials = load_credentials(os.environ.get("PANDA_ZUGANG_DATEI", DEFAULT_PATH), register,
                                 format=os.environ.get("PANDA_ZUGANG_FORMAT", "datei"))
        except CredentialsMissing:
            log.event(stufe="fehler", fehler=ErrorCode.CREDENTIALS_MISSING)
            return EXIT_USAGE

    context = Context()
    storage = Storage(root, register, log, dry_run=arguments.dry_run)
    transport = Transport()
    areas: list[Area] = []
    try:
        for quelle in sources:
            client = PolicyClient(context, log, register, transport, quelle=quelle.name)
            environment = Environment(client, context, storage, log, register, arguments.dry_run, credentials)
            try:
                new_items = quelle.sync(environment)
            except Exception as exception:
                log.event(stufe="fehler", quelle=quelle.name, fehler=ErrorCode.INTERNAL_ERROR, ort=location_of(exception))
                new_items = [Area(quelle.name, AreaStatus.INCOMPLETE, ErrorCode.INTERNAL_ERROR)]
            areas.extend(new_items)
            log_areas(log, quelle.name, new_items)
            for kurs, dateien in getattr(quelle, "confirmed_files", {}).items():
                log.event(quelle=quelle.name, kennzahl="bestaetigte_dateien", ids=[kurs], wert=len(dateien))
            for kurs, dateien in getattr(quelle, "pending_files", {}).items():
                log.event(quelle=quelle.name, kennzahl="kodierung_ausstehend", ids=[kurs], wert=len(dateien))
            log.net_completion(quelle.name)
    finally:
        transport.close()

    if context.aborted is not None:  # D35, N-18: an abort always means exit 1
        log.event(stufe="fehler", fehler=context.aborted)
    code = exit_code(areas, error=context.aborted is not None)
    if not arguments.dry_run:
        state.record_run(storage, exit_code=code)
    log.event(schritt="lauf_ende", kennzahl="exit_code", wert=code, anzahl=len(areas))
    return code
