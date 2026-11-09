"""SCH17 (plan scheduler §5.4, SCH-R5, SCH-R6): manual runs over the scheduler state, in-process with fake clocks."""

import json
import random
from datetime import timedelta

import pytest

from scheduler_fakes import StrictLog, World, lines, run, state, utc
from upb_sync import cli, schedule_plan, scheduler
from upb_sync_core.storage import state as stored

START = utc(2026, 11, 9, 10)
T = "%Y-%m-%dT%H:%M:%SZ"


@pytest.fixture(autouse=True)
def strict_lines(monkeypatch):
    monkeypatch.setattr(scheduler, "Log", StrictLog)


@pytest.fixture
def root(tmp_path, monkeypatch):
    for name in ("data", "logs", "state", "config"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("SYNC_ROOT", str(tmp_path))
    monkeypatch.setattr(scheduler, "LOCK_WAIT", 0.3)
    monkeypatch.setattr(scheduler, "TICK", 0.05)
    return tmp_path


def _write(root, payload):
    stored.check_scheduler_state(payload)
    (root / "state" / stored.SCHEDULER_FILE).write_text(json.dumps(payload))


def _refused(root, at=START):
    """A stored service run with exit 3 at `at`: block until at + 12 h, streak login_refused."""
    _, reserved, seq = schedule_plan.reserve(None, at, at)
    result, _ = schedule_plan.apply_result(reserved, seq, "login_refused", 3, at, at, at + timedelta(minutes=5))
    _write(root, result)
    return result


def manual(root, now, code, *args, logins=None):
    world = World(root, now, [code], manual=True, logins=[logins] if logins else None)
    return run(world, args), world


@pytest.mark.parametrize("args", [["--once"], ["--source", "panda"]])
def test_active_block_refuses_without_child(root, capsys, args):
    _refused(root)
    code, world = manual(root, START + timedelta(hours=1), 0, *args)
    assert code == 4 and world.spawned == []
    assert lines(capsys) == ["[upb-sync][ERROR] error=login_blocked at=2026-11-09T22:00:00Z"]


def test_force_runs_despite_the_block(root, capsys):
    _refused(root)
    code, world = manual(root, START + timedelta(hours=1), 0, "--force", "--source", "panda")
    assert code == 0 and world.spawned[0]["args"] == ["upb-sync-start", "--source", "panda"]
    out = lines(capsys)
    assert out[0] == "[upb-sync][WARN] step=manual_forced comparison=login_blocked"
    assert out[1] == "[upb-sync][INFO] step=manual_run_start"
    assert out[2].startswith("[upb-sync][INFO] step=manual_run_end ") and out[2].endswith(
        "metric=exit_code value=0 comparison=ok")
    assert state(root)["login_not_before"] is None


def test_halt_refuses_with_5_and_force_keeps_the_halt(root, capsys):
    payload = _refused(root)
    payload["halted"] = {"outcome": "login_refused", "since": "2026-11-09T10:05:00Z"}
    _write(root, payload)
    code, world = manual(root, START + timedelta(days=1), 0, "--once")
    assert code == 5 and world.spawned == []
    assert lines(capsys) == ["[upb-sync][ERROR] error=scheduler_halted comparison=login_refused "
                             "at=2026-11-09T10:05:00Z"]
    code, world = manual(root, START + timedelta(days=1), 0, "--once", "--force")
    assert code == 0 and len(world.spawned) == 1
    assert lines(capsys)[0] == "[upb-sync][WARN] step=manual_forced comparison=halted"
    assert state(root)["halted"] == payload["halted"]


def test_manual_refusal_extends_block_and_streak_but_not_last_run(root, capsys):
    before = _refused(root)
    code, world = manual(root, START + timedelta(hours=13), 3, "--once")
    assert code == 3
    st = state(root)
    assert st["login_not_before"] == "2026-11-10T11:00:00Z"
    assert st["streak"] == {"outcome": "login_refused", "first": "2026-11-09T10:00:00Z",
                            "last": "2026-11-09T23:00:00Z", "runs": 2}
    assert st["last_run"] == before["last_run"]
    service = World(root, START + timedelta(hours=13, minutes=10), [0])
    assert run(service) == 0 and service.spawned == []
    assert any("comparison=login_backoff" in line for line in lines(capsys))


@pytest.mark.parametrize("code, streak, block", [(0, None, None), (4, "keep", None)])
def test_manual_ok_ends_and_exit_4_keeps_the_streak(root, capsys, code, streak, block):
    before = _refused(root)
    assert manual(root, START + timedelta(hours=13), code, "--once")[0] == code
    st = state(root)
    assert st["streak"] == (before["streak"] if streak == "keep" else None)
    assert st["login_not_before"] is block


def test_manual_run_that_triggers_the_halt_ends_with_its_code(root, capsys):
    payload = _refused(root)
    payload["streak"]["runs"] = 6
    _write(root, payload)
    code, _ = manual(root, START + timedelta(hours=72), 3, "--once")
    assert code == 3
    assert state(root)["halted"]["outcome"] == "login_refused"
    capsys.readouterr()
    assert run(World(root, START + timedelta(hours=73), [0])) == 5


def test_killed_manual_run_keeps_the_block(root, monkeypatch, capsys):
    original, calls = stored.save_scheduler_state, []

    class Killed(BaseException):
        pass

    def second_dies(storage, payload):
        calls.append(1)
        if len(calls) == 2:
            raise Killed
        original(storage, payload)
    monkeypatch.setattr(scheduler.stored, "save_scheduler_state", second_dies)
    world = World(root, START, [0], manual=True)
    assert run(world, ["--once"]) == 1  # the process died before the result was stored
    assert len(world.spawned) == 1
    st = state(root)
    assert st["login_not_before"] == "2026-11-09T13:00:00Z" and st["applied_seq"] == 0


def test_uni_web_is_handed_over_without_any_check(root, monkeypatch, capsys):
    _refused(root)
    called = []

    class Exec(Exception):
        pass

    def execvp(file, args):
        called.append(args)
        raise Exec
    monkeypatch.setattr(scheduler.os, "execvp", execvp)
    with pytest.raises(Exec):
        scheduler.main(["--source", "uni-web"])
    assert called == [["upb-sync-start", "--source", "uni-web"]]


def test_help_names_the_scheduler_calls_and_the_force_warning():
    text = " ".join(cli.EPILOG.split())
    for word in ("upb-sync-scheduler", "--once", "--force", "--resume"):
        assert word in text
    assert ("runs despite an active login block or a halt; a deliberate operator exception that can cause additional "
            "failed logins at PANDA or PAUL and is not covered by the attempt limit") in text


# SCH-R6: a block set by a manual run after the service planned its slot applies before the child starts

class Interrupting(World):
    """The service; while it waits at `at`, `action` runs once (a manual run in between)."""

    def __init__(self, *args, at, action, **kwargs):
        super().__init__(*args, **kwargs)
        self.at, self.action, self.done = at, action, False

    def wait(self, stop, seconds):
        if not self.done and self.now + timedelta(seconds=seconds) >= self.at:
            self.now = self.at
            self.done = True
            self.action(self.now)
            return
        super().wait(stop, seconds)


def test_manual_refusal_just_before_the_slot_blocks_the_service_run(root, capsys):
    _refused(root)  # its block ended on 9 November 22:00; the service waits for 10 November 03:00 Europe/Berlin

    def manual_run(now):
        assert manual(root, now, 3, "--once")[0] == 3
    service = Interrupting(root, utc(2026, 11, 10, 1), [0], until=utc(2026, 11, 10, 5),
                           at=utc(2026, 11, 10, 1, 59), action=manual_run)
    assert run(service) == 0
    assert service.spawned == []  # no second login
    out = lines(capsys)
    assert "[upb-sync][INFO] step=slots_skipped comparison=login_backoff count=1" in out
    assert "[upb-sync][INFO] step=run_planned comparison=login_backoff at=2026-11-11T02:00:00Z" in out
    assert state(root)["login_not_before"] == "2026-11-10T13:59:00Z"


def test_killed_manual_reservation_just_before_the_slot_blocks_too(root, capsys):
    _refused(root)

    def killed_manual(now):
        _, reserved, _ = schedule_plan.reserve(state(root), now, None, manual=True)
        _write(root, reserved)  # reserved, then killed before the child
    service = Interrupting(root, utc(2026, 11, 10, 1), [0], until=utc(2026, 11, 10, 5),
                           at=utc(2026, 11, 10, 1, 59), action=killed_manual)
    assert run(service) == 0 and service.spawned == []
    assert "[upb-sync][INFO] step=slots_skipped comparison=login_backoff count=1" in lines(capsys)


def test_manual_and_service_refusals_over_four_days(root, monkeypatch, capsys):
    """Every opportunity: hourly service with exit 3 and a manual run with exit 3 each hour, without --force: at
    most three refusals in any 24 h, halt after 72 h."""
    monkeypatch.setenv("SYNC_SCHEDULE", "0 * * * *")
    refusals, halted = [], None
    rng = random.Random(3)
    for hour in range(4 * 24 + 2):
        now = START + timedelta(hours=hour, minutes=rng.choice([10, 30, 50]))
        code, world = manual(root, now, 3, "--once")
        refusals += [c["at"] for c in world.spawned]
        service = World(root, START + timedelta(hours=hour, minutes=55), lambda n: 3,
                        until=START + timedelta(hours=hour + 1, minutes=5))
        result = run(service)
        refusals += [c["at"] for c in service.spawned]
        if result == 5:
            halted = state(root)["halted"]
            break
    capsys.readouterr()
    for first in refusals:
        assert sum(first <= r < first + timedelta(hours=24) for r in refusals) <= 3
    assert halted is not None and halted["outcome"] == "login_refused"
    streak = state(root)["streak"]
    assert schedule_plan.from_text(streak["last"]) - schedule_plan.from_text(streak["first"]) >= timedelta(hours=72)


# D470 (plan login-backoff): live case, Ctrl+C after a successful login; the next manual run starts

def test_ctrl_c_after_the_login_lifts_the_block_for_the_next_manual_run(root, capsys):
    code, world = manual(root, START, 130, "--once", logins=["attempt panda", "accepted panda"])
    assert code == 130
    st = state(root)
    assert st["login_not_before"] is None and st["streak"] is None
    code, world = manual(root, START + timedelta(minutes=2), 0, "--once")
    assert code == 0 and len(world.spawned) == 1
    assert not any("login_blocked" in line for line in lines(capsys))


@pytest.mark.parametrize("logins", [[], ["attempt panda"], ["attempt panda", "accepted panda", "attempt paul"]])
def test_ctrl_c_before_or_during_the_login_blocks_3_hours(root, capsys, logins):
    assert manual(root, START, 130, "--once", logins=logins)[0] == 130
    assert state(root)["login_not_before"] == "2026-11-09T13:00:00Z"
    code, world = manual(root, START + timedelta(hours=2, minutes=59), 0, "--once")
    assert code == 4 and world.spawned == []
    assert lines(capsys)[-1] == "[upb-sync][ERROR] error=login_blocked at=2026-11-09T13:00:00Z"
    assert manual(root, START + timedelta(hours=3), 0, "--once")[0] == 0


def test_forced_run_that_logs_in_lifts_an_older_block(root, capsys):
    _refused(root)
    code, world = manual(root, START + timedelta(hours=1), 130, "--force", "--once",
                         logins=["attempt panda", "accepted panda"])
    assert code == 130 and state(root)["login_not_before"] is None
    assert state(root)["streak"]["runs"] == 1  # aborted: the streak stays
