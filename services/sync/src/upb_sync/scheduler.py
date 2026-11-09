"""Entry point `upb-sync-scheduler`: the sync as a long-lived service with a schedule (plan scheduler §4, §5; D190–D194).

Without arguments the service: at every slot of `SYNC_SCHEDULE` one child `upb-sync-start` with a fresh `SYNC_RUN_ID`,
an ordinary error waits for the next slot, a critical one that lasts past its hold period halts (exit 5). `--once`
(optionally with `--force`) or arguments for `upb-sync`: one manual run over the same state. `--resume`: delete the
state of a halt. `--help`, `-h` and `--source uni-web` hand over to `upb-sync-start` unchanged (no login).

Only compact lines on stderr (and the console file); no own log. Locks in the order service lock → run lock → state
lock; the child takes only the storage lock. The scheduler signs in nowhere and starts nothing but `upb-sync-start`.
The child reports its login state over a pipe (`SYNC_LOGIN_FD`); the scheduler notes a refusal from it at once and
lowers the login block only after the child ended (D470, LB-R1).
"""

import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from upb_sync import login_report, schedule_plan as plan
from upb_sync_core import build_info, env_checks
from upb_sync_core.output import console
from upb_sync_core.output.errors import ErrorCode, location_of
from upb_sync_core.output.log import Log, install_guards, new_run_id
from upb_sync_core.run import EXIT_ERROR, EXIT_USAGE
from upb_sync_core.schedule import ScheduleInvalid
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import lock, state as stored
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput, Storage

START = "upb-sync-start"
EXIT_HALTED = 5
LOCK_WAIT = 10.0  # seconds for the service lock, the state lock and the run lock of --resume
TICK = 1.0  # wait cycle for the run lock
SIGNALS = {signal.SIGTERM: "sigterm", signal.SIGINT: "sigint"}
DIRECTORIES = ("logs", "state")
_HANDOVER = (["--help"], ["-h"], ["--source", "uni-web"])


class _CallError(Exception):
    pass


class _Stopped(Exception):
    """A signal ended a lock wait."""


class _End(Exception):
    """The line is written; end with `code`."""

    def __init__(self, code: int):
        super().__init__(code)
        self.code = code


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _wait(stop: threading.Event, seconds: float) -> None:
    stop.wait(seconds)


def _spawn(args: list[str], env: dict, fds: tuple[int, ...]):
    return subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, close_fds=True, pass_fds=fds)


def _drain(fd: int, logins: login_report.Logins) -> None:
    """Everything the child wrote so far; the read end is non-blocking."""
    while True:
        try:
            data = os.read(fd, 4096)
        except BlockingIOError:
            return
        if not data:
            return
        logins.feed(data)


def _call(argv: list[str]) -> tuple[str, list[str], bool]:
    """(mode, arguments for upb-sync-start, force); mode is service, resume, manual or handover."""
    force = argv.count("--force")
    rest = [a for a in argv if a != "--force"]
    if force > 1:
        raise _CallError
    if "--resume" in argv:
        if argv != ["--resume"]:
            raise _CallError
        return "resume", [], False
    if "--once" in rest:
        if rest != ["--once"]:
            raise _CallError
        return "manual", [], bool(force)
    if not argv:
        return "service", [], False
    if not rest:
        raise _CallError
    if rest in _HANDOVER:
        return "handover", rest, False
    return "manual", rest, bool(force)


@dataclass
class Context:
    root: Path
    register: SecretRegister
    message: Log
    stop: threading.Event
    received: list = field(default_factory=list)
    clock: object = None
    wait: object = None
    spawn: object = None

    @property
    def signal_name(self) -> str:
        return SIGNALS[self.received[0]] if self.received else "sigterm"

    @property
    def signal_code(self) -> int:
        """Exit code of a manual run ended by a signal (128 + number, D72)."""
        return 128 + (self.received[0] if self.received else signal.SIGTERM)

    def take(self, name: str, wait_time: float | None, *, on_first_wait=None):
        """A scheduler lock; `_Stopped` when a signal arrives during the wait."""
        announced = []

        def on_wait():
            if self.stop.is_set():
                raise _Stopped
            if on_first_wait is not None and not announced:
                announced.append(True)
                on_first_wait()
        return lock.take(self.root, name, wait_time=wait_time, tick=TICK if wait_time is None else min(TICK, 0.1),
                         on_wait=on_wait)

    def update(self, change):
        """Read, change, write under the state lock; `change(state)` returns (new state or None, value). A signal
        during the wait raises `_Stopped` before anything is read or written; the caller ends (SCI-R1)."""
        try:
            held = self.take(lock.SCHEDULER_STATE, LOCK_WAIT)
        except lock.Blocked:
            self.message.event(level="error", error=ErrorCode.SCHEDULER_BUSY)
            raise _End(EXIT_USAGE) from None
        with held:
            current = stored.load_scheduler_state(self.root)
            if current is stored.INVALID:
                self.message.event(level="error", error=ErrorCode.SCHEDULER_STATE_INVALID)
                raise _End(EXIT_USAGE)
            new, value = change(current)
            if new is not None and new is not current:
                self.save(new)
            return value

    def save(self, payload: dict) -> None:
        try:
            stored.save_scheduler_state(Storage(self.root, self.register, self.message), payload)
        except (OSError, ValueError, PathInvalid, SecretInOutput):
            self.message.event(level="error", step="scheduler_state", error=ErrorCode.STORAGE_WRITE_ERROR)
            raise _End(EXIT_ERROR) from None

    def halted(self, halt: dict) -> _End:
        self.message.event(level="error", error=ErrorCode.SCHEDULER_HALTED, comparison=halt["outcome"],
                           at=halt["since"])
        return _End(EXIT_HALTED)

    def note_login(self, seq: int, start: datetime, login: str | None) -> None:
        """The reported login state of the running run into the state (D470); best effort, the result follows."""
        try:
            self.update(lambda current: (plan.note_login(current, seq, start, login), None))
        except (_Stopped, _End):
            pass

    def child(self, args: list[str], start_step: str, end_step: str, seq: int,
              start: datetime) -> tuple[int, bool, str | None]:
        """Start `upb-sync-start` with a fresh run ID, forward the first signal once, wait for the end. While the
        child runs, only a refusal is noted at once (12 h); the block of the reservation never drops before the child
        ended and the pipe is read (LB-R1). Returns code, forwarding and the final login state."""
        run_id = new_run_id()
        log = Log.only_stderr(self.register, strict=False, run=run_id)
        begin = time.monotonic()
        read, write = os.pipe()
        try:
            process = self.spawn([START, *args], {**os.environ, "SYNC_RUN_ID": run_id,
                                                  login_report.VARIABLE: str(write)}, (write,))
        except OSError:
            os.close(read)
            log.event(level="error", error=ErrorCode.INTERNAL_ERROR, location="upb_sync.scheduler:main")
            raise _End(EXIT_ERROR) from None
        finally:
            os.close(write)
        log.event(step=start_step)
        os.set_blocking(read, False)
        logins, noted = login_report.Logins(), None
        forwarded = False
        try:
            while True:
                try:
                    code = process.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    pass
                if self.stop.is_set() and not forwarded:
                    process.send_signal(self.received[0] if self.received else signal.SIGTERM)
                    forwarded = True
                _drain(read, logins)
                if logins.status == "refused" and noted is None:
                    noted = logins.status
                    self.note_login(seq, start, noted)
            _drain(read, logins)
        finally:
            os.close(read)
        if logins.status != noted:
            self.note_login(seq, start, logins.status)
        outcome = plan.classify(code, forwarded)
        log.event(step=end_step, metric="exit_code", value=code if code >= 0 else 128 - code, comparison=outcome,
                  duration_ms=int((time.monotonic() - begin) * 1000))
        return code, forwarded, logins.status


def main(argv: list[str] | None = None, *, clock=utc_now, wait=_wait, spawn=_spawn) -> int:
    install_guards()  # plan operator-config §6.3: every channel checked from the first line (D176)
    console.install("sync")  # the checked lines also in logs/sync/, like those of the child (D175, D211)
    argv = list(sys.argv[1:] if argv is None else argv)
    register = SecretRegister()
    message = Log.only_stderr(register, strict=False)
    try:
        mode, args, force = _call(argv)
    except _CallError:
        message.event(level="error", error=ErrorCode.INVALID_CALL)
        return EXIT_USAGE
    if mode == "handover":  # no login: no state, no lock (plan §4.1)
        try:
            os.execvp(START, [START, *args])
        except OSError:
            message.event(level="error", error=ErrorCode.INTERNAL_ERROR, location="upb_sync.scheduler:main")
            return EXIT_ERROR
    context = Context(Path(os.environ.get("SYNC_ROOT", ".")).absolute(), register, message, threading.Event(), [],
                      clock, wait or _wait, spawn or _spawn)

    def received(number, frame):
        if not context.received:
            context.received.append(number)
        context.stop.set()
    old_handlers = {number: signal.signal(number, received) for number in SIGNALS}
    try:
        if mode == "resume":
            return _resume(context)
        if mode == "manual":
            return _manual(context, args, force)
        return _serve(context)
    except _End as end:
        return end.code
    except BaseException as exception:
        message.event(level="error", error=ErrorCode.INTERNAL_ERROR, location=location_of(exception))
        return EXIT_ERROR
    finally:
        for number, handler in old_handlers.items():
            signal.signal(number, handler)


def _prepare(context: Context, *, schedule: bool = True):
    """§4.2 (2)–(4): the schedule, the directories, the register; `_End(4)` with the line otherwise."""
    checked = None
    if schedule:
        try:
            checked = env_checks.schedule(os.environ)
        except ScheduleInvalid:
            context.message.event(level="error", step="check_schedule", error=ErrorCode.INVALID_CALL)
            raise _End(EXIT_USAGE) from None
    ready = True
    for name in DIRECTORIES:
        path = context.root / name
        if path.is_symlink() or not path.is_dir():
            error = ErrorCode.DIRECTORY_MISSING
        elif not os.access(path, os.W_OK | os.X_OK):
            error = ErrorCode.DIRECTORY_NOT_WRITABLE
        else:
            continue
        context.message.event(level="error", step=f"check_{name}", error=error)
        ready = False
    if not ready:
        raise _End(EXIT_USAGE)
    for name in ("IMT_USER", "IMT_PASS"):  # second line like validate-env (D175 (4)); never loaded or checked here
        if env_checks.CHECKS[name](os.environ) is None:
            context.register.remember(os.environ[name])
    return checked


def _stop(context: Context) -> int:
    context.message.event(step="scheduler_stop", comparison=context.signal_name)
    return 0


def _announce(context: Context, due: plan.Plan) -> None:
    if due.skipped_active:
        context.message.event(step="slots_skipped", count=due.skipped_active, comparison="run_active")
    if due.skipped_backoff:
        context.message.event(step="slots_skipped", count=due.skipped_backoff, comparison="login_backoff")
    if due.due is None:
        context.message.event(level="warning", step="run_planned", comparison="no_slot")
    else:
        context.message.event(step="run_planned", comparison=due.reason, at=plan.to_text(due.due))


def _wait_until(context: Context, due) -> bool:
    """True when the wall clock reached `due` (read again at least every minute); False after a signal."""
    while not context.stop.is_set():
        if due is None:
            context.wait(context.stop, 60)
            continue
        remaining = (due - context.clock()).total_seconds()
        if remaining <= 0:
            return True
        context.wait(context.stop, min(60.0, remaining))
    return False


def _run_lock(context: Context):
    return context.take(lock.RUN, None, on_first_wait=lambda: context.message.event(step="run_lock_wait"))


def _serve(context: Context) -> int:
    schedule = _prepare(context)
    try:
        service = context.take(lock.SCHEDULER, LOCK_WAIT)
    except lock.Blocked:
        context.message.event(level="error", error=ErrorCode.SCHEDULER_BUSY)
        return EXIT_USAGE
    except _Stopped:
        return _stop(context)
    with service:
        current = stored.load_scheduler_state(context.root)
        if current is stored.INVALID:
            context.message.event(level="error", error=ErrorCode.SCHEDULER_STATE_INVALID)
            return EXIT_USAGE
        if current is not None and current["halted"] is not None:
            raise context.halted(current["halted"])
        if current is not None and current["last_run"] is not None and current["last_run"]["end"] is None:
            context.message.event(level="warning", step="previous_run_unfinished")
        if context.stop.is_set():
            return _stop(context)
        context.message.event(step="scheduler_start", version=build_info.version(), commit=build_info.commit())
        due = plan.first_due(current, schedule, context.clock())
        while True:
            _announce(context, due)
            if not _wait_until(context, due.due):
                return _stop(context)
            try:
                held = _run_lock(context)
            except _Stopped:
                return _stop(context)
            with held:
                due = _service_run(context, schedule, due)
            if context.stop.is_set():
                return _stop(context)


def _service_run(context: Context, schedule, due: plan.Plan) -> plan.Plan:
    """One slot under the run lock: reserve (or plan anew), run, store the result; the next plan."""
    start = context.clock()
    seen = {}

    def reserve(current):
        seen["state"] = current
        refusal, new, seq = plan.reserve(current, start, due.slot)
        return new, (refusal, seq)
    try:
        refusal, seq = context.update(reserve)
    except _Stopped:  # signal while waiting for the state lock: nothing reserved (SCI-R1)
        raise _End(_stop(context)) from None
    if refusal == "halted":
        raise context.halted(seen["state"]["halted"])
    if refusal == "login_blocked":  # a manual run set the block after this slot was planned (SCH-R6)
        return plan.apply_backoff(seen["state"], schedule, due)
    code, forwarded, login = context.child([], "sync_run_start", "sync_run_end", seq, start)
    end = context.clock()
    outcome = plan.classify(code, forwarded)
    try:
        result = context.update(lambda current: _result(context, current, seq, outcome, code, start, due.slot, end,
                                                        login=login))
    except _Stopped:  # the reservation stays, the result is unknown (SCI-R1, §5.1)
        raise _End(_stop(context)) from None
    if result is not None and result["halted"] is not None and not context.stop.is_set():
        raise context.halted(result["halted"])
    if result is None or result["last_run"] is None:
        return plan.first_due(result, schedule, context.clock())
    return plan.next_due(result, schedule, context.clock())


def _result(context, current, seq, outcome, code, start, slot, end, *, manual=False, login=None):
    new, stale = plan.apply_result(current, seq, outcome, code, start, slot, end, manual=manual, login=login)
    if stale:
        context.message.event(level="warning", step="result_stale")
        return None, current
    return new, new


def _manual(context: Context, args: list[str], force: bool) -> int:
    _prepare(context)
    try:
        held = _run_lock(context)
    except _Stopped:
        return context.signal_code
    with held:
        if context.stop.is_set():
            return context.signal_code
        start = context.clock()

        def reserve(current):
            refusal, new, seq = plan.reserve(current, start, None, manual=True, force=force)
            return new, (refusal, seq, current)
        try:
            refusal, seq, current = context.update(reserve)
        except _Stopped:  # nothing reserved (SCI-R1)
            return context.signal_code
        if refusal is not None and not force:
            if refusal == "halted":
                raise context.halted(current["halted"])
            context.message.event(level="error", error=ErrorCode.LOGIN_BLOCKED, at=current["login_not_before"])
            return EXIT_USAGE
        if refusal is not None:
            context.message.event(level="warning", step="manual_forced", comparison=refusal)
        code, forwarded, login = context.child(args, "manual_run_start", "manual_run_end", seq, start)
        end = context.clock()
        outcome = plan.classify(code, forwarded)
        try:
            context.update(lambda current: _result(context, current, seq, outcome, code, start, None, end, manual=True,
                                                   login=login))
        except _Stopped:  # the reservation stays, the result is unknown (SCI-R1)
            return context.signal_code
        return code if code >= 0 else 128 - code


def _resume(context: Context) -> int:
    _prepare(context, schedule=False)
    try:
        service = context.take(lock.SCHEDULER, LOCK_WAIT)
    except (lock.Blocked, _Stopped):
        context.message.event(level="error", error=ErrorCode.SCHEDULER_BUSY)
        return EXIT_USAGE
    with service:
        try:
            run = context.take(lock.RUN, LOCK_WAIT)
        except (lock.Blocked, _Stopped):
            context.message.event(level="error", error=ErrorCode.SCHEDULER_BUSY, comparison="run_active")
            return EXIT_USAGE
        with run:
            def remove(current):
                try:
                    stored.delete_scheduler_state(Storage(context.root, context.register, context.message))
                except (OSError, PathInvalid):
                    context.message.event(level="error", step="scheduler_state", error=ErrorCode.STORAGE_WRITE_ERROR)
                    raise _End(EXIT_ERROR) from None
                return None, None
            _update_even_if_invalid(context, remove)
    context.message.event(step="scheduler_resumed")
    return 0


def _update_even_if_invalid(context: Context, change) -> None:
    """--resume also clears an invalid state (D193 (6)): only the state lock, no validation."""
    try:
        held = context.take(lock.SCHEDULER_STATE, LOCK_WAIT)
    except (lock.Blocked, _Stopped):
        context.message.event(level="error", error=ErrorCode.SCHEDULER_BUSY)
        raise _End(EXIT_USAGE) from None
    with held:
        change(None)
