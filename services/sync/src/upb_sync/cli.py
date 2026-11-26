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

from upb_sync_core import build_info, env_checks
from upb_sync_core.storage import lock, migration, state
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput, Storage
from upb_sync.sources.panda.writing import recover_placement
from upb_sync_core.output.errors import ErrorCode, location_of
from upb_sync_core.output import console
from upb_sync_core.output.log import Log, install_error_channels, install_guards, tame_libraries, untame_libraries
from upb_sync_core.output.pilot_report import log_areas
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.secret.credentials import DEFAULT_PATH, CredentialsMissing
from upb_sync_core.secret.credentials import load as load_credentials
from upb_sync_core import run
from upb_sync import deletion
from upb_sync_core.run import EXIT_USAGE, EXIT_ERROR, Area, AreaStatus, RunAborted, exit_code
from upb_sync_core.net.client import PolicyClient
from upb_sync_core.net.context import Context, request_failure_rate_exceeded
from upb_sync_core.net.transport import Transport
from upb_sync.sources.base import Environment
from upb_sync.sources.panda import PandaSource
from upb_sync.sources.paul import PaulSource
from upb_sync.sources.uni_web import UniWebSource

SOURCES = {"panda": PandaSource, "paul": PaulSource, "uni-web": UniWebSource}
WRITABLE = ("data", "logs", "state")
READABLE = ("config",)
SIGNALS = {signal.SIGTERM: "sigterm", signal.SIGINT: "sigint"}

EPILOG = """\
Environment:
  SYNC_ROOT              root with data/, logs/, state/, config/ (default: .)
  SYNC_RUN_ID            optional technical log ID (16 lowercase hex digits)
  SYNC_LOGIN_FD          set by upb-sync-scheduler: pipe for the login notes attempt, accepted, refused (D470)
  SYNC_CREDENTIALS_FORMAT  file (default) or env: IMT_USER and IMT_PASS from the environment (Compose)
  SYNC_CREDENTIALS_FILE  secret file with user=… and password=… (default: /run/secrets/uni_credentials)
  SYNC_SEMESTERS         PANDA: number of semesters to sync, the current one and those before (1-99, default: 1)
  SYNC_EXTRA_COURSES     PANDA: further course IDs from other semesters, separated by commas (default: none)
  SYNC_FACULTIES         deadline rules of these faculties: non-kw, kw or both, comma-separated (default: non-kw)
  SYNC_VIDEOS            on or off: off loads no video, files loaded before stay (default: on)

Exit codes:
  0  all areas complete
  1  error, or an area incomplete
  2  complete, but deletions deferred
  3  login refused by PANDA or PAUL (login_refused: wrong credentials, account or a fault of the login at the
     source; the cause stays open) or password expired (password_expired)
  4  invalid call, missing secret, directories not prepared, storage lock busy for more than 10 min,
     or a failed storage migration (migration_failed)
  130, 143  stopped by SIGINT or SIGTERM (128 + signal number); the run is not recorded

Scheduler (Compose service sync, entry point upb-sync-scheduler; docker compose run --rm sync ...):
  (no arguments)        the service: one run at every slot of SYNC_SCHEDULE (cron, Europe/Berlin, default 0 3 * * *)
  --once                one run now with the selection of the .env; ends with the code of the run
  --source ... [--course ...]  one run now with these arguments
  --force               with --once or with arguments: runs despite an active login block or a halt; a deliberate
                        operator exception that can cause additional failed logins at PANDA or PAUL and is not
                        covered by the attempt limit
  --resume              ends a halt: deletes the scheduler state while neither the service nor a run is active
  Exit codes of the scheduler: 0 after a signal or --resume, 1 internal error, 4 invalid call or schedule,
  scheduler_busy, scheduler_state_invalid or login_blocked, 5 halted (scheduler_halted)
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
    install_guards()  # plan operator-config §6.3: every channel checked from the first line (D176)
    console.install("sync")  # plan operator-config §6.2: the checked lines also in logs/sync/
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
        semesters, extra = env_checks.course_selection(os.environ)
        faculties = env_checks.faculties(os.environ)
        videos = env_checks.videos(os.environ)
    except (_CallError, ValueError):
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
        return _with_lock(arguments, root, register, run_id, {"semesters": semesters, "extra": extra}, faculties,
                          videos)
    finally:
        storage_lock.release()


def _with_lock(arguments, root: Path, register: SecretRegister, run_id: str | None, window: dict,
               faculties: frozenset[str], videos: bool = True) -> int:
    try:
        log = Log.open_in(root / "logs", register, strict=False, run=run_id)
    except OSError:
        Log.only_stderr(register, strict=False).event(
            level="error", error=ErrorCode.INTERNAL_ERROR, location="upb_sync.cli:main"
        )
        return EXIT_ERROR

    old_channels = (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning)
    areas: list[Area] = []
    try:
        install_error_channels(log)
        tame_libraries(log)
        return _run(arguments, root, register, log, areas, window, faculties, videos)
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
        sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning = old_channels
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
        message.event(level="error", step=f"check_{name}", error=error)
        ready = False
    return ready


def _request_failures(log: Log, context: Context, name: str, items: list[Area]) -> list[Area]:
    """H4 (spec §7.2, D285): above the failure rate every area of the source is incomplete; what it wrote stays."""
    failed, sent = context.request_failures(name)
    if not request_failure_rate_exceeded(failed, sent):
        return items
    log.event(level="error", source=name, error=ErrorCode.REQUEST_FAILURE_RATE, metric="failed_requests",
              value=failed, count=sent)
    return [Area(a.name, AreaStatus.INCOMPLETE, a.error if a.status is AreaStatus.INCOMPLETE else
                 ErrorCode.REQUEST_FAILURE_RATE) for a in items]


def _run(arguments, root: Path, register: SecretRegister, log: Log, areas: list[Area], window: dict,
         faculties: frozenset[str], videos: bool = True) -> int:
    """`window`: semester window and extra courses of the PANDA run without a course (plan operator-config §3.2);
    `faculties`: the deadline rules PAUL and Uni-Web write (plan calendar-tweaks §5.1); `videos`: SYNC_VIDEOS
    (plan env-options §F)."""
    if arguments.course is not None:
        sources = [SOURCES["panda"](course=arguments.course)]
    else:
        names = [arguments.source] if arguments.source else list(SOURCES)
        sources = [SOURCES[n](**window) if n == "panda" else SOURCES[n]() for n in names]
    log.event(step="run_start", source=arguments.source, ids=[arguments.course] if arguments.course else None,
                 version=build_info.version(), commit=build_info.commit())

    # Plan readability §8.1: a storage of version 1 is migrated before credentials and requests.
    stop = migration.run(root, register, log)
    if stop is not None:
        return stop
    # Review N7: a placement journal left by a hard kill is recovered on every run, before credentials, login and
    # whatever the source selection; until then the encoding service waits (placement_pending).
    if (root / "state" / state.PLACEMENT_FILE).exists():
        try:
            storage = Storage(root, register, log)
            recover_placement(storage, state.load(storage))
        except (OSError, ValueError, PathInvalid, SecretInOutput):
            log.event(level="error", error=ErrorCode.STORAGE_WRITE_ERROR, step="placement_recovery")
            return EXIT_USAGE
        log.event(step="placement_recovered")
    # D159 (7): journaled `.tmp-<8 hex>` that a kill or power loss during a write left in data/ go (`temp_cleanup`
    # with the count); every writer to data/ holds the storage lock (the sync the whole run, the encoding service its
    # takeover), so none belongs to a living writer.
    Storage(root, register, log).remove_temp_leftovers()
    # Plan known-bugs: raw files below state/parts/ that no state entry references (a kill in the encoding service
    # between its state commit and the unlink) go under the same lock; every writer of state.parts and state/parts/
    # holds it. Without a readable state.json nothing counts as unreferenced.
    try:
        state.remove_unreferenced_parts(Storage(root, register, log))
    except (OSError, ValueError):
        pass

    credentials = None
    if any(q.needs_credentials for q in sources):
        try:
            credentials = load_credentials(os.environ.get("SYNC_CREDENTIALS_FILE", DEFAULT_PATH), register,
                                 format=os.environ.get("SYNC_CREDENTIALS_FORMAT", "file"))
        except CredentialsMissing:
            log.event(level="error", error=ErrorCode.CREDENTIALS_MISSING)
            return EXIT_USAGE

    context = Context()
    storage = Storage(root, register, log)
    transport = Transport()
    try:
        for source in sources:
            client = PolicyClient(context, log, register, transport, source=source.name)
            environment = Environment(client, context, storage, log, register, credentials, faculties, videos)
            try:
                new_items = source.sync(environment)
            except Exception as exception:
                log.event(level="error", source=source.name, error=ErrorCode.INTERNAL_ERROR, location=location_of(exception))
                new_items = [Area(source.name, AreaStatus.INCOMPLETE, ErrorCode.INTERNAL_ERROR)]
            new_items = _request_failures(log, context, source.name, new_items)
            areas.extend(new_items)
            log_areas(log, source.name, new_items)
            for course, files in getattr(source, "confirmed_files", {}).items():
                log.event(source=source.name, metric="confirmed_files", ids=[course], value=len(files))
            for course, files in getattr(source, "pending_files", {}).items():
                log.event(source=source.name, metric="encoding_pending", ids=[course], value=len(files))
            log.net_completion(source.name)
    finally:
        transport.close()

    if context.aborted is not None:  # D35, N-18: an abort means exit 1, a refused login 3 (plan scheduler §5.2)
        log.event(level="error", error=context.aborted)
    refused = context.aborted in (ErrorCode.LOGIN_REFUSED, ErrorCode.PASSWORD_EXPIRED)
    # Deletion phase and end section (plan deletion §3.1, D280): signals are ignored from here on, so the deletions,
    # the state save, the record and run_end are always complete; a signal before ended the run without deleting.
    _ignore_signals()
    # Plan calendar-sync §7 (D117): only a run without source and course selection reads everything.
    scope = "partial" if arguments.source or arguments.course is not None else "full"
    if context.aborted is None:
        areas[:] = deletion.run(storage, log, areas, deletion.Readings.of(sources), scope)
    code = exit_code(areas, error=context.aborted is not None, refused=refused)
    state.record_run(storage, exit_code=code, scope=scope)
    log.event(step="run_end", metric="exit_code", value=code, count=len(areas))
    return code
