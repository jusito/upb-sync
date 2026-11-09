"""SCH8 kill points (plan scheduler §4.4, §5.1; SCH-R2, SCH-R4): every save of the scheduler state and the moment
between the pre-run note and the child are kill points. A kill ends the process: no later write reaches the disk;
then the service starts again with what is on disk."""

import os
import subprocess
from datetime import timedelta

import pytest

from scheduler_fakes import StrictLog, World, lines, run, state, utc
from upb_sync import scheduler
from upb_sync_core.storage import state as stored

START = utc(2026, 11, 9, 10)
SAVE = stored.save_scheduler_state  # the real one, before any test patches it


class Killed(BaseException):
    pass


@pytest.fixture(autouse=True)
def strict_lines(monkeypatch):
    monkeypatch.setattr(scheduler, "Log", StrictLog)


@pytest.fixture
def root(tmp_path, monkeypatch):
    for name in ("data", "logs", "state", "config"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("SYNC_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNC_SCHEDULE", "0 * * * *")
    monkeypatch.setattr(scheduler, "LOCK_WAIT", 0.3)
    return tmp_path


class Killer:
    """Points: `save` (every save of the state) and `spawn` (after the pre-run note, before the child)."""

    def __init__(self, monkeypatch, at=None, only=None):
        self.at, self.only, self.count, self.dead, self.kinds = at, only, 0, False, []

        def save(storage, payload):
            self.point("save")
            SAVE(storage, payload)
        monkeypatch.setattr(scheduler.stored, "save_scheduler_state", save)

    def point(self, kind):
        if self.dead:
            raise Killed
        if self.only is not None and kind not in self.only:
            return
        self.count += 1
        self.kinds.append(kind)
        if self.count == self.at:
            self.dead = True
            raise Killed

    def wrap(self, world):
        spawn = world.spawn

        def killed_spawn(args, env, fds):
            self.point("spawn")
            return spawn(args, env, fds)
        world.spawn = killed_spawn
        return world


def life(root, monkeypatch, now, codes, until, *, at=None, only=None, logins=None):
    killer = Killer(monkeypatch, at, only)
    world = killer.wrap(World(root, now, codes, until=until, logins=logins))
    code = run(world)
    return code, world, killer


def test_every_kill_point_gives_at_most_one_run_per_slot_and_never_a_child_without_note(root, monkeypatch, capsys):
    codes = lambda n: [0, 3, 1, 4][n % 4]  # noqa: E731
    _, reference, killer = life(root, monkeypatch, START, codes, START + timedelta(hours=30))
    points = killer.count
    assert points >= 6 and {"save", "spawn"} <= set(killer.kinds)
    for at in range(1, points + 1):
        for path in (root / "state").iterdir():
            path.unlink()
        slots = []
        code, world, killer = life(root, monkeypatch, START, codes, START + timedelta(hours=30), at=at)
        slots += [c["state"]["last_run"]["slot"] for c in world.spawned]
        if killer.dead:
            assert code == 1
            monkeypatch.setattr(scheduler.stored, "save_scheduler_state", SAVE)  # a new process
            again = World(root, world.now + timedelta(minutes=1), codes, until=START + timedelta(hours=30))
            assert run(again) == 0
            slots += [c["state"]["last_run"]["slot"] for c in again.spawned]
        assert len(slots) == len(set(slots)), at
        stored.check_scheduler_state(state(root))
    capsys.readouterr()


REPORTS = {3: ["attempt panda", "refused panda"], 0: ["attempt panda", "accepted panda"]}  # what a real child writes


def _kill_at_result_save(root, monkeypatch, now, code, logins=None):
    """One life: the child ends with `code`, the scheduler dies right before it stores the result (SCH-R2 (a), (b)).
    With `logins` the scheduler first notes the reported login state (D470): the result is the third save."""
    return life(root, monkeypatch, now, [code], now + timedelta(days=3), at=3 if logins else 2, only=("save",),
                logins=[logins] if logins else None)


def test_refusal_with_a_kill_before_the_result_keeps_the_block_sch_r2(root, monkeypatch, capsys):
    code, world, killer = _kill_at_result_save(root, monkeypatch, START, 3, REPORTS[3])
    assert code == 1 and len(world.spawned) == 1
    st = state(root)
    assert st["last_run"]["end"] is None and st["login_not_before"] == "2026-11-09T22:00:00Z"
    assert st["streak"] is None  # unknown result
    monkeypatch.setattr(scheduler.stored, "save_scheduler_state", SAVE)  # a new process
    again = World(root, START + timedelta(minutes=10), [0], until=START + timedelta(hours=11, minutes=59))
    assert run(again) == 0 and again.spawned == []  # nothing before start + 12 h
    out = lines(capsys)
    assert "[upb-sync][WARN] step=previous_run_unfinished" in out
    assert "[upb-sync][INFO] step=run_planned comparison=login_backoff at=2026-11-09T22:00:00Z" in out


def test_kill_after_the_result_extends_block_and_streak_sch_r2_c(root, monkeypatch, capsys):
    code, world, killer = life(root, monkeypatch, START, [3, 3], START + timedelta(days=1), at=3, only=("save",))
    assert code == 1
    st = state(root)
    assert st["streak"]["runs"] == 1 and st["login_not_before"] == "2026-11-09T22:00:00Z"


def test_kill_before_every_result_over_four_days_never_halts_and_limits_attempts(root, monkeypatch, capsys):
    now, attempts = START, []
    while now < START + timedelta(days=4):
        code, world, killer = _kill_at_result_save(root, monkeypatch, now, 3, REPORTS[3])
        attempts += [c["at"] for c in world.spawned]
        now = world.now + timedelta(minutes=1)
    for first in attempts:
        assert sum(first <= a < first + timedelta(hours=24) for a in attempts) <= 3
    st = state(root)
    assert st["halted"] is None and st["streak"] is None  # documented rest: unknown results never count
    capsys.readouterr()


def test_two_kills_before_the_child_72_hours_apart_never_halt_d(root, monkeypatch, capsys):
    code, world, _ = life(root, monkeypatch, START, [3], START + timedelta(days=1), at=1, only=("spawn",))
    assert code == 1 and world.spawned == []
    code, world, _ = life(root, monkeypatch, START + timedelta(hours=72), [3], START + timedelta(days=4), at=1,
                          only=("spawn",))
    assert code == 1 and world.spawned == []
    st = state(root)
    assert st["streak"] is None and st["halted"] is None
    assert lines(capsys).count("[upb-sync][WARN] step=previous_run_unfinished") == 1


def test_kill_after_exit_0_without_a_login_note_costs_3_hours_until_the_next_ok(root, monkeypatch, capsys):
    _kill_at_result_save(root, monkeypatch, START, 0)
    assert state(root)["login_not_before"] == "2026-11-09T13:00:00Z"  # D470: login state unknown
    monkeypatch.setattr(scheduler.stored, "save_scheduler_state", SAVE)  # a new process
    again = World(root, START + timedelta(minutes=10), [0], until=START + timedelta(hours=3, minutes=30))
    assert run(again) == 0 and [c["at"] for c in again.spawned] == [utc(2026, 11, 9, 13)]
    assert state(root)["login_not_before"] is None
    capsys.readouterr()


def test_kill_after_a_noted_login_costs_no_block(root, monkeypatch, capsys):
    """D470: the scheduler noted the accepted login during the run; it dies before the result."""
    _kill_at_result_save(root, monkeypatch, START, 0, REPORTS[0])
    st = state(root)
    assert st["last_run"]["end"] is None and st["login_not_before"] is None
    monkeypatch.setattr(scheduler.stored, "save_scheduler_state", SAVE)  # a new process
    again = World(root, START + timedelta(minutes=10), [0], until=START + timedelta(hours=1, minutes=30))
    assert run(again) == 0 and [c["at"] for c in again.spawned] == [utc(2026, 11, 9, 11)]
    capsys.readouterr()


@pytest.mark.parametrize("logins", [["attempt panda", "accepted panda", "attempt paul", "accepted paul"],
                                    ["attempt panda", "refused panda"], ["attempt panda"]])
def test_every_kill_point_with_login_notes_keeps_one_run_per_slot(root, monkeypatch, capsys, logins):
    for at in range(1, 8):
        for path in (root / "state").iterdir():
            path.unlink()
        code, world, killer = life(root, monkeypatch, START, lambda n: 1, START + timedelta(hours=3), at=at,
                                   only=("save",), logins=lambda n: logins)
        slots = [c["state"]["last_run"]["slot"] for c in world.spawned]
        assert len(slots) == len(set(slots)), at
        if state(root) is not None:
            stored.check_scheduler_state(state(root))
        monkeypatch.setattr(scheduler.stored, "save_scheduler_state", SAVE)
    capsys.readouterr()


class PhasedChild:
    """A child that writes one phase of login lines per wait of the scheduler (1 s each) and runs on; at wait
    `kill_at` it writes that phase, then the scheduler dies before it reads the pipe again."""

    def __init__(self, fd, phases, kill_at):
        self.fd, self.phases, self.kill_at, self.waits = fd, phases, kill_at, 0

    def wait(self, timeout=None):
        os.write(self.fd, "".join(f"{line}\n" for line in self.phases[self.waits]).encode())
        self.waits += 1
        if self.waits == self.kill_at:
            raise Killed
        raise subprocess.TimeoutExpired("upb-sync-start", timeout)

    def send_signal(self, number):
        pass


@pytest.mark.parametrize("phases, kill_at, block", [
    ([["attempt panda", "accepted panda"], ["attempt paul", "refused paul"]], 2, "2026-11-09T13:00:00Z"),
    ([["attempt panda", "accepted panda"], ["attempt paul"], []], 3, "2026-11-09T13:00:00Z"),
    ([["attempt panda", "accepted panda"], ["attempt paul", "accepted paul"], []], 3, "2026-11-09T13:00:00Z"),
    ([["attempt panda", "accepted panda"], ["attempt paul", "refused paul"], []], 3, "2026-11-09T22:00:00Z"),
])
def test_kill_during_the_run_keeps_a_block_before_every_further_login_lb_r1(root, monkeypatch, capsys, phases,
                                                                            kill_at, block):
    """LB-R1 (D470): PANDA accepted and the scheduler read it; PAUL's attempt follows. Whenever the scheduler dies
    while the child runs, at least start + 3 h stays on disk; a refusal it read gives start + 12 h."""
    world = World(root, START, [0], manual=True)
    kept, checked = [], world.spawn

    def spawn(args, env, fds):
        checked(args, env, fds)  # checks the stored reservation
        kept.append(os.dup(fds[0]))  # the child keeps the write end after the scheduler closed its copy
        return PhasedChild(kept[0], phases, kill_at)
    world.spawn = spawn
    try:
        assert run(world, ["--once"]) == 1
    finally:
        for fd in kept:
            os.close(fd)
    st = state(root)
    assert st["applied_seq"] == 0 and st["login_not_before"] == block
    again = World(root, START + timedelta(minutes=10), [0], manual=True)
    assert run(again, ["--once"]) == 4 and again.spawned == []  # no manual login at once
    assert lines(capsys)[-1] == f"[upb-sync][ERROR] error=login_blocked at={block}"
