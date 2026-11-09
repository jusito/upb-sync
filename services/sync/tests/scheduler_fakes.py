"""Fake clock, wait and child for in-process tests of `upb_sync.scheduler` (plan scheduler §7)."""

import json
import os
import signal
from datetime import UTC, datetime, timedelta

from upb_sync import login_report, scheduler
from upb_sync_core.output.log import Log
from upb_sync_core.storage import state as stored


class StrictLog(Log):
    """Every line of the scheduler must pass the allowlist strictly (SCH16)."""

    @classmethod
    def only_stderr(cls, register, *, strict, stderr=None, run=None):
        return super().only_stderr(register, strict=True, stderr=stderr, run=run)


class Child:
    def __init__(self, code, world, duration):
        self.code, self.world, self.duration = code, world, duration
        self.returncode, self.signals = None, []

    def wait(self, timeout=None):
        if self.returncode is None:
            self.world.clock.advance(self.duration)
            self.returncode = self.code
        return self.returncode

    def send_signal(self, number):
        self.signals.append(number)


class World:
    """The service under a fake wall clock. `codes`: exit code per child (a callable gets the index). The service gets
    SIGTERM once the clock passes `until` while it waits. `spawn` checks that every child has a stored pre-run note.
    `logins`: the lines each child writes into `SYNC_LOGIN_FD` (D470; a callable gets the index; default none)."""

    def __init__(self, root, start, codes=(), *, until=None, duration=timedelta(minutes=5), jumps=None, manual=False,
                 logins=None):
        self.root, self.now, self.codes, self.manual, self.logins = root, start, codes, manual, logins
        self.until = until if until is not None else start + timedelta(hours=1)
        self.duration, self.jumps = duration, dict(jumps or {})
        self.spawned, self.waits, self.stopped = [], 0, False

    @property
    def clock(self):
        return self

    def __call__(self):
        return self.now

    def advance(self, delta):
        self.now += delta if isinstance(delta, timedelta) else timedelta(seconds=delta)

    def wait(self, stop, seconds):
        self.waits += 1
        self.advance(seconds)
        if self.waits in self.jumps:
            self.advance(self.jumps[self.waits])
        if self.now >= self.until and not self.stopped:
            self.stopped = True
            os.kill(os.getpid(), signal.SIGTERM)

    def code(self, index):
        return self.codes(index) if callable(self.codes) else self.codes[index]

    def spawn(self, args, env, fds):
        assert list(fds) == [int(env[login_report.VARIABLE])]
        note = stored.load_scheduler_state(self.root)
        assert note is not None and note is not stored.INVALID, "child without a stored reservation"
        if not self.manual:
            assert note["last_run"]["end"] is None and note["last_run"]["start"] == self.now.strftime(
                "%Y-%m-%dT%H:%M:%SZ"), "child without a stored pre-run note"
        self.spawned.append({"args": list(args), "env": dict(env), "at": self.now, "state": note})
        index = len(self.spawned) - 1
        lines = (self.logins(index) if callable(self.logins) else self.logins[index]) if self.logins else []
        if lines:
            os.write(fds[0], "".join(f"{line}\n" for line in lines).encode())
        return Child(self.code(index), self, self.duration)


def run(world, argv=(), **kwargs):
    return scheduler.main(list(argv), clock=world.clock, wait=world.wait, spawn=world.spawn, **kwargs)


def lines(capsys):
    captured = capsys.readouterr()
    assert captured.out == ""
    return [line for line in captured.err.splitlines() if line != "[upb-sync][WARN] step=console_unavailable"]


def state(root):
    path = root / "state" / stored.SCHEDULER_FILE
    return json.loads(path.read_text()) if path.exists() else None


def utc(*parts):
    return datetime(*parts, tzinfo=UTC)
