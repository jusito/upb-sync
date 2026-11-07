"""SCH8 kill points (plan scheduler §4.4, §5.1; SCH-R2, SCH-R4): every save of the scheduler state and the moment
between the pre-run note and the child are kill points. A kill ends the process: no later write reaches the disk;
then the service starts again with what is on disk."""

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

        def killed_spawn(args, env):
            self.point("spawn")
            return spawn(args, env)
        world.spawn = killed_spawn
        return world


def life(root, monkeypatch, now, codes, until, *, at=None, only=None):
    killer = Killer(monkeypatch, at, only)
    world = killer.wrap(World(root, now, codes, until=until))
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


def _kill_at_result_save(root, monkeypatch, now, code):
    """One life: the child ends with `code`, the scheduler dies right before it stores the result (SCH-R2 (a), (b))."""
    return life(root, monkeypatch, now, [code], now + timedelta(days=3), at=2, only=("save",))


def test_refusal_with_a_kill_before_the_result_keeps_the_block_sch_r2(root, monkeypatch, capsys):
    code, world, killer = _kill_at_result_save(root, monkeypatch, START, 3)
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
        code, world, killer = _kill_at_result_save(root, monkeypatch, now, 3)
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


def test_kill_after_exit_0_costs_a_block_until_the_next_ok(root, monkeypatch, capsys):
    _kill_at_result_save(root, monkeypatch, START, 0)
    assert state(root)["login_not_before"] == "2026-11-09T22:00:00Z"
    monkeypatch.setattr(scheduler.stored, "save_scheduler_state", SAVE)  # a new process
    again = World(root, START + timedelta(minutes=10), [0], until=START + timedelta(hours=12, minutes=30))
    assert run(again) == 0 and [c["at"] for c in again.spawned] == [utc(2026, 11, 9, 22)]
    assert state(root)["login_not_before"] is None
    capsys.readouterr()
