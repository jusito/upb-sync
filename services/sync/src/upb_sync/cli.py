"""Entry point `upb-sync`: source selection, run, exit code, top-level error handling.

stdout stays empty except for `--help`. Errors go to the log only as code and
`location`, never as text (spec.md §7.1). An invalid call and a missing secret end
with 4 (plan A-2), because argparse's own 2 would mean "deferred".
"""

import argparse
import os
import re
import signal
import sys
import threading
import warnings
from pathlib import Path

from upb_sync_core import build_info
from upb_sync_core.storage import lock, migration, state
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput, Storage
from upb_sync.sources.panda.writing import recover_placement
from upb_sync_core.output.errors import ErrorCode, location_of
from upb_sync_core.output.log import Log, untame_libraries, install_error_channels, tame_libraries
from upb_sync_core.output.pilot_report import log_areas
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.secret.credentials import DEFAULT_PATH, CredentialsMissing
from upb_sync_core.secret.credentials import load as load_credentials
from upb_sync_core import run
from upb_sync_core.run import EXIT_USAGE, EXIT_ERROR, Area, AreaStatus, RunAborted, exit_code
from upb_sync_core.net.client import PolicyClient
from upb_sync_core.net.context import Context
from upb_sync_core.net.transport import Transport
from upb_sync.sources.base import Environment
from upb_sync.sources.panda import PandaSource
from upb_sync.sources.paul import PaulSource
from upb_sync.sources.uni_web import UniWebSource

SOURCES = {"panda": PandaSource, "paul": PaulSource, "uni-web": UniWebSource}
WRITABLE = ("data", "submissions", "logs", "state")
READABLE = ("config",)
OLD_SUBMISSIONS = "abgaben"  # recognized, never used (plan english-contracts §4.2, D77)
SIGNALS = {signal.SIGTERM: "sigterm", signal.SIGINT: "sigint"}

EPILOG = """\
Environment:
  SYNC_ROOT              root with data/, submissions/, logs/, state/, config/ (default: .)
  SYNC_RUN_ID            optional technical log ID (16 lowercase hex digits)
  SYNC_CREDENTIALS_FORMAT  file (default) or env: IMT_USER and IMT_PASS from the environment (Compose)
  SYNC_CREDENTIALS_FILE  secret file with user=… and password=… (default: /run/secrets/uni_credentials)

Exit codes:
  0  all areas complete
  1  error, or an area incomplete
  2  complete, but deletions deferred
  4  invalid call, missing secret, directories not prepared, renamed variables or
     directory (env_renamed, directory_renamed), storage lock busy for more than 10 min,
     or a storage migration pending (--dry-run) or failed (migration_pending, migration_failed)
  130, 143  stopped by SIGINT or SIGTERM (128 + signal number); the run is not recorded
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
        prog="upb-sync",
        description="Mirrors PANDA, PAUL and Uni-Web one way into the local storage.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("--source", choices=list(SOURCES), help="this source only (default: all)")
    parser.add_argument("--course", type=_course_id, help="positive course ID, with --source panda only")
    parser.add_argument("--dry-run", action="store_true", help="log planned changes, write nothing")
    return parser


def _ignore_signals() -> None:
    for number in SIGNALS:
        signal.signal(number, signal.SIG_IGN)


def _abort(number, frame) -> None:
    """First SIGTERM or SIGINT: ignore every further one, then unwind the run (D72)."""
    _ignore_signals()
    raise RunAborted(number)


def _log_aborted(log: Log, aborted: RunAborted) -> None:
    log.event(level="warning", error=ErrorCode.RUN_ABORTED, comparison=SIGNALS[aborted.signum])


def main(argv: list[str] | None = None) -> int:
    old_handlers = {}
    try:
        # As the very first step, before the directory check and the lock wait (plan ops-diagnostics §4.6);
        # inside the try, so a signal right after the first install ends the same way.
        for number in SIGNALS:
            old_handlers[number] = signal.getsignal(number)
            signal.signal(number, _abort)
        return _main(argv)
    except RunAborted as aborted:  # before the log is open: only the line on stderr
        _log_aborted(Log.only_stderr(SecretRegister(), strict=False), aborted)
        return 128 + aborted.signum
    finally:
        # After an abort or the end section the signals stay ignored until the process ends (D72).
        for number, handler in old_handlers.items():
            if signal.getsignal(number) is _abort:
                signal.signal(number, handler)


def _main(argv: list[str] | None) -> int:
    register = SecretRegister()
    try:
        arguments = _parser().parse_args(argv)
        run_id = os.environ.get("SYNC_RUN_ID")
        if run_id is not None and re.fullmatch(r"[0-9a-f]{16}", run_id) is None:
            raise _CallError
        if arguments.course is not None and arguments.source != "panda":
            raise _CallError
    except _CallError:
        Log.only_stderr(register, strict=False).event(level="error", error=ErrorCode.INVALID_CALL)
        return EXIT_USAGE
    except SystemExit as finish:  # --help
        return finish.code if isinstance(finish.code, int) else EXIT_USAGE
    if run.old_mount_present():  # old override mount target (D131): stop before lock, log and requests
        Log.only_stderr(register, strict=False).event(level="error", error=ErrorCode.OLD_MOUNT_PATH)
        return EXIT_USAGE

    root = Path(os.environ.get("SYNC_ROOT", ".")).absolute()
    if not _directories_ready(root, register):
        return EXIT_USAGE
    # Never two syncs at once; the encoding service takes the lock only for one commit (plan Medien-zweistufig §5).
    try:
        storage_lock = lock.take(root)
    except lock.Blocked:
        Log.only_stderr(register, strict=False).event(level="error", error=ErrorCode.STORAGE_BLOCKED)
        return EXIT_USAGE
    except OSError:
        Log.only_stderr(register, strict=False).event(
            level="error", error=ErrorCode.INTERNAL_ERROR, location="upb_sync.cli:main"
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
            level="error", error=ErrorCode.INTERNAL_ERROR, location="upb_sync.cli:main"
        )
        return EXIT_ERROR

    old_channels = (sys.excepthook, threading.excepthook, warnings.showwarning)
    areas: list[Area] = []
    try:
        install_error_channels(log)
        tame_libraries(log)
        return _run(arguments, root, register, log, areas)
    except RunAborted as aborted:  # no record, no deletion, no health evaluation (D72)
        _log_aborted(log, aborted)
        log.event(step="run_end", metric="exit_code", value=128 + aborted.signum, count=len(areas))
        return 128 + aborted.signum
    except BaseException as exception:
        _ignore_signals()  # the run is ending: the internal_error line stays complete
        log.event(level="error", error=ErrorCode.INTERNAL_ERROR, location=location_of(exception))
        return EXIT_ERROR
    finally:
        _ignore_signals()  # final cleanup like the end section: a signal here keeps the computed code
        untame_libraries()
        sys.excepthook, threading.excepthook, warnings.showwarning = old_channels
        log.close()


def _directories_ready(root: Path, register: SecretRegister) -> bool:
    """Check write/read permissions before any request: exit 4, not an internal error."""
    message = Log.only_stderr(register, strict=False)
    ready = True
    old = root / OLD_SUBMISSIONS
    if old.is_symlink() or old.exists():  # plan english-contracts §4.2 (D77): old override target or root
        message.event(level="error", step="check_submissions", error=ErrorCode.DIRECTORY_RENAMED,
                      comparison=OLD_SUBMISSIONS)
        ready = False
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
        message.event(level="error", step=f"check_{name}", error=error)
        ready = False
    return ready


def _run(arguments, root: Path, register: SecretRegister, log: Log, areas: list[Area]) -> int:
    if arguments.course is not None:
        sources = [SOURCES["panda"](course=arguments.course)]
    else:
        sources = [SOURCES[arguments.source]()] if arguments.source else [q() for q in SOURCES.values()]
    log.event(step="run_start", source=arguments.source, ids=[arguments.course] if arguments.course else None,
                 comparison="dry_run" if arguments.dry_run else "writing", version=build_info.version(),
                 commit=build_info.commit())

    # Plan readability §8.1: a storage of version 1 is migrated before credentials and requests.
    stop = migration.run(root, register, log, dry_run=arguments.dry_run)
    if stop is not None:
        return stop
    # Review N7: a placement journal left by a hard kill is recovered on every writing run, before credentials,
    # login and whatever the source selection; until then the encoding service waits (placement_pending).
    if not arguments.dry_run and (root / "state" / state.PLACEMENT_FILE).exists():
        try:
            storage = Storage(root, register, log)
            recover_placement(storage, state.load(storage))
        except (OSError, ValueError, PathInvalid, SecretInOutput):
            log.event(level="error", error=ErrorCode.STORAGE_WRITE_ERROR, step="placement_recovery")
            return EXIT_USAGE
        log.event(step="placement_recovered")

    credentials = None
    if any(q.needs_credentials for q in sources):
        try:
            credentials = load_credentials(os.environ.get("SYNC_CREDENTIALS_FILE", DEFAULT_PATH), register,
                                 format=os.environ.get("SYNC_CREDENTIALS_FORMAT", "file"))
        except CredentialsMissing:
            log.event(level="error", error=ErrorCode.CREDENTIALS_MISSING)
            return EXIT_USAGE

    context = Context()
    storage = Storage(root, register, log, dry_run=arguments.dry_run)
    transport = Transport()
    try:
        for source in sources:
            client = PolicyClient(context, log, register, transport, source=source.name)
            environment = Environment(client, context, storage, log, register, arguments.dry_run, credentials)
            try:
                new_items = source.sync(environment)
            except Exception as exception:
                log.event(level="error", source=source.name, error=ErrorCode.INTERNAL_ERROR, location=location_of(exception))
                new_items = [Area(source.name, AreaStatus.INCOMPLETE, ErrorCode.INTERNAL_ERROR)]
            areas.extend(new_items)
            log_areas(log, source.name, new_items)
            for course, files in getattr(source, "confirmed_files", {}).items():
                log.event(source=source.name, metric="confirmed_files", ids=[course], value=len(files))
            for course, files in getattr(source, "pending_files", {}).items():
                log.event(source=source.name, metric="encoding_pending", ids=[course], value=len(files))
            log.net_completion(source.name)
    finally:
        transport.close()

    if context.aborted is not None:  # D35, N-18: an abort always means exit 1
        log.event(level="error", error=context.aborted)
    code = exit_code(areas, error=context.aborted is not None)
    _ignore_signals()  # end section: record and run_end are always written completely (plan §4.6)
    if not arguments.dry_run:
        # Plan calendar-sync §7 (D117): only a run without source and course selection reads everything.
        scope = "partial" if arguments.source or arguments.course is not None else "full"
        state.record_run(storage, exit_code=code, scope=scope)
    log.event(step="run_end", metric="exit_code", value=code, count=len(areas))
    return code
