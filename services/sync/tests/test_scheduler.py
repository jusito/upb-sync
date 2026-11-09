"""SCH5 (loop), SCH8, SCH11 (in part), SCH14 (in part), SCH15 (plan scheduler §4, §5.3): the service in-process with a
fake clock, wait and child; every line strictly valid."""

import json
import os
import re
import secrets
import signal
import threading
import time
from datetime import timedelta

import pytest

from scheduler_fakes import StrictLog, World, lines, run, state, utc
from upb_sync import schedule_plan, scheduler
from upb_sync_core.storage import lock, state as stored

START = utc(2026, 11, 9, 10)  # Monday 11:00 Europe/Berlin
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


def _done(seq, start, slot=None, end=None, code=0, outcome="ok", **fields):
    payload = stored.new_scheduler_state()
    payload.update(next_seq=seq + 1, applied_seq=seq, last_run={
        "seq": seq, "start": start.strftime(T), "slot": (slot or start).strftime(T),
        "end": (end or start + timedelta(minutes=5)).strftime(T), "exit_code": code, "outcome": outcome})
    payload.update(fields)
    return payload


def test_first_start_runs_at_once_then_plans_the_next_daily_slot(root, capsys):
    world = World(root, START, [1])
    assert run(world) == 0
    out = lines(capsys)
    assert out[0].startswith("[upb-sync][INFO] step=scheduler_start version=")
    assert out[1:] == [
        "[upb-sync][INFO] step=run_planned comparison=first_start at=2026-11-09T10:00:00Z",
        "[upb-sync][INFO] step=sync_run_start",
        f"[upb-sync][INFO] step=sync_run_end duration_ms={out[3].split('duration_ms=')[1].split()[0]} metric=exit_code "
        "value=1 comparison=error",
        "[upb-sync][INFO] step=run_planned comparison=slot at=2026-11-10T02:00:00Z",
        "[upb-sync][INFO] step=scheduler_stop comparison=sigterm",
    ]
    (child,) = world.spawned
    assert child["args"] == ["upb-sync-start"]
    assert re.fullmatch(r"[0-9a-f]{16}", child["env"]["SYNC_RUN_ID"])
    assert {k: v for k, v in child["env"].items() if k not in ("SYNC_RUN_ID", "SYNC_LOGIN_FD")} == dict(os.environ)
    assert re.fullmatch(r"[0-9]+", child["env"]["SYNC_LOGIN_FD"]) and int(child["env"]["SYNC_LOGIN_FD"]) > 2
    st = state(root)
    assert st["last_run"]["outcome"] == "error" and st["last_run"]["exit_code"] == 1
    assert st["applied_seq"] == 1 and st["next_seq"] == 2 and st["login_not_before"] is None


def test_restart_without_due_slot_waits_and_runs_at_the_slot(root, capsys):
    _write(root, _done(1, START - timedelta(hours=1)))
    world = World(root, START, [0, 0, 0], until=START + timedelta(days=2, hours=1))
    assert run(world) == 0
    assert [c["at"] for c in world.spawned] == [utc(2026, 11, 10, 2), utc(2026, 11, 11, 2)]
    out = lines(capsys)
    assert "[upb-sync][INFO] step=run_planned comparison=slot at=2026-11-10T02:00:00Z" in out
    assert len({c["env"]["SYNC_RUN_ID"] for c in world.spawned}) == 2  # a fresh run ID per run


def test_missed_slot_is_caught_up_once(root, capsys):
    _write(root, _done(1, START - timedelta(days=21)))
    world = World(root, START, [0, 0])
    assert run(world) == 0
    assert [c["at"] for c in world.spawned] == [START]
    assert "[upb-sync][INFO] step=run_planned comparison=catch_up at=2026-11-09T10:00:00Z" in lines(capsys)


def test_clock_jumping_back_while_waiting_runs_not_before_the_slot(root, monkeypatch, capsys):
    monkeypatch.setenv("SYNC_SCHEDULE", "0 * * * *")
    _write(root, _done(1, START))
    world = World(root, START + timedelta(minutes=10), [0, 0], until=START + timedelta(hours=1, minutes=30),
                  jumps={2: -timedelta(hours=2)})
    assert run(world) == 0
    assert [c["at"] for c in world.spawned] == [START + timedelta(hours=1)]


def test_clock_jumping_forward_gives_one_run(root, monkeypatch, capsys):
    monkeypatch.setenv("SYNC_SCHEDULE", "0 * * * *")
    _write(root, _done(1, START))
    world = World(root, START + timedelta(minutes=10), [0, 0], until=START + timedelta(hours=6, minutes=30),
                  jumps={1: timedelta(hours=5)})
    assert run(world) == 0
    assert len(world.spawned) == 2  # one at once after the jump, then the next hour
    assert "[upb-sync][INFO] step=slots_skipped comparison=run_active count=4" in lines(capsys)


def test_invalid_state_stops_with_4_without_child(root, capsys):
    (root / "state" / stored.SCHEDULER_FILE).write_text("{}")
    world = World(root, START, [0])
    assert run(world) == 4 and world.spawned == []
    assert lines(capsys)[-1] == "[upb-sync][ERROR] error=scheduler_state_invalid"


def test_halt_ends_with_5_on_every_start_without_child(root, capsys):
    _write(root, _done(3, START, outcome="login_refused", code=3,
                       halted={"outcome": "login_refused", "since": "2026-11-09T09:00:00Z"}))
    for _ in range(2):
        world = World(root, START, [0])
        assert run(world) == 5 and world.spawned == []
        assert lines(capsys) == [
            "[upb-sync][ERROR] error=scheduler_halted comparison=login_refused at=2026-11-09T09:00:00Z"]


def test_a_halt_after_a_run_ends_with_5(root, monkeypatch, capsys):
    monkeypatch.setenv("SYNC_SCHEDULE", "0 * * * *")
    world = World(root, START, lambda n: 4, until=START + timedelta(days=3))
    assert run(world) == 5
    assert len(world.spawned) == 25  # hourly exit 4 for 24 h
    assert lines(capsys)[-1] == ("[upb-sync][ERROR] error=scheduler_halted comparison=run_not_startable "
                                 "at=2026-11-10T10:05:00Z")
    assert state(root)["halted"] == {"outcome": "run_not_startable", "since": "2026-11-10T10:05:00Z"}


def test_unfinished_previous_run_is_noted_and_not_repeated(root, capsys):
    _, reserved, _ = schedule_plan.reserve(None, START - timedelta(minutes=30), START - timedelta(minutes=30))
    _write(root, reserved)
    world = World(root, START, [0])
    assert run(world) == 0 and world.spawned == []
    out = lines(capsys)
    assert out[0] == "[upb-sync][WARN] step=previous_run_unfinished"
    assert "[upb-sync][INFO] step=run_planned comparison=slot at=2026-11-10T02:00:00Z" in out
    assert state(root) == reserved  # unknown result: block, streak and halt unchanged


def test_failing_reservation_save_starts_no_child_and_ends_with_1(root, monkeypatch, capsys):
    def broken(storage, payload):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(scheduler.stored, "save_scheduler_state", broken)
    world = World(root, START, [0])
    assert run(world) == 1 and world.spawned == []
    assert lines(capsys)[-1] == "[upb-sync][ERROR] step=scheduler_state error=storage_write_error"
    assert state(root) is None


def test_failing_result_save_keeps_the_pre_run_note_and_ends_with_1(root, monkeypatch, capsys):
    original, calls = stored.save_scheduler_state, []

    def second_fails(storage, payload):
        calls.append(payload)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        original(storage, payload)
    monkeypatch.setattr(scheduler.stored, "save_scheduler_state", second_fails)
    world = World(root, START, [0])
    assert run(world) == 1 and len(world.spawned) == 1
    st = state(root)
    assert st["last_run"]["end"] is None and st["login_not_before"] == "2026-11-09T13:00:00Z"


def test_invalid_schedule_before_every_lock(root, monkeypatch, capsys):
    monkeypatch.setenv("SYNC_SCHEDULE", "*/5 * * * *")
    assert run(World(root, START)) == 4
    assert lines(capsys) == ["[upb-sync][ERROR] step=check_schedule error=invalid_call"]
    assert not list((root / "state").iterdir())


@pytest.mark.parametrize("name", ["logs", "state"])
def test_missing_directory_is_4(root, capsys, name):
    (root / name).rmdir()
    assert run(World(root, START)) == 4
    assert f"[upb-sync][ERROR] step=check_{name} error=directory_missing" in lines(capsys)


def test_second_scheduler_is_busy_after_the_wait(root, capsys):
    with lock.take(root, lock.SCHEDULER, wait_time=0):
        begin = time.monotonic()
        assert run(World(root, START, [0])) == 4
        assert time.monotonic() - begin >= 0.3
    assert lines(capsys) == ["[upb-sync][ERROR] error=scheduler_busy"]


def test_signal_before_the_loop_ends_with_0_without_state(root, monkeypatch, capsys):
    original = lock.take

    def signalled(root_, name, **kwargs):
        if name == lock.SCHEDULER:
            os.kill(os.getpid(), signal.SIGTERM)
        return original(root_, name, **kwargs)
    monkeypatch.setattr(scheduler.lock, "take", signalled)
    world = World(root, START, [0])
    assert run(world) == 0 and world.spawned == []
    assert lines(capsys) == ["[upb-sync][INFO] step=scheduler_stop comparison=sigterm"]
    assert state(root) is None


def test_resume_removes_the_state_and_the_next_start_runs_at_once(root, capsys):
    _write(root, _done(3, START, halted={"outcome": "run_crashed", "since": "2026-11-09T09:00:00Z"}))
    assert run(World(root, START), ["--resume"]) == 0
    assert lines(capsys) == ["[upb-sync][INFO] step=scheduler_resumed"]
    assert state(root) is None
    world = World(root, START, [0])
    assert run(world) == 0 and [c["at"] for c in world.spawned] == [START]


def test_resume_without_state_is_no_error(root, capsys):
    assert run(World(root, START), ["--resume"]) == 0


def test_resume_while_the_service_runs_is_busy(root, capsys):
    _write(root, _done(1, START))
    with lock.take(root, lock.SCHEDULER, wait_time=0):
        assert run(World(root, START), ["--resume"]) == 4
    assert lines(capsys) == ["[upb-sync][ERROR] error=scheduler_busy"]
    assert state(root) is not None


def test_resume_while_a_run_holds_the_run_lock_is_busy_sch_r9(root, capsys):
    _write(root, _done(1, START))
    with lock.take(root, lock.RUN, wait_time=0):
        assert run(World(root, START), ["--resume"]) == 4
    assert lines(capsys) == ["[upb-sync][ERROR] error=scheduler_busy comparison=run_active"]
    assert state(root) is not None


def test_exception_with_a_secret_is_only_internal_error_sch11(root, monkeypatch, capsys):
    from upb_sync_core.output.locations import KNOWN_LOCATIONS
    secret = "SYNTHETIC-" + secrets.token_hex(8)

    def broken(*args, **kwargs):
        raise RuntimeError(secret)
    monkeypatch.setattr(scheduler.plan, "first_due", broken)
    assert run(World(root, START, [0])) == 1
    out = lines(capsys)
    assert secret not in "".join(out)
    location = out[-1].split("location=")[1]
    assert out[-1].startswith("[upb-sync][ERROR] error=internal_error location=")
    assert location in KNOWN_LOCATIONS | {"upb_sync:exception", "other:exception"}


# SCH15 lock order: service D → R → S, manual R → S, --resume D → R → S, never an earlier while holding a later

ORDER = [lock.SCHEDULER, lock.RUN, lock.SCHEDULER_STATE, lock.STORAGE]


@pytest.fixture
def taken(monkeypatch):
    original, held, sequence = lock.take, [], []

    def take(root_, name=lock.STORAGE, **kwargs):
        assert all(ORDER.index(h) < ORDER.index(name) for h in held), (name, list(held))
        result = original(root_, name, **kwargs)
        sequence.append(name)
        held.append(name)
        release = result.release

        def released():
            if name in held:
                held.remove(name)
            release()
        result.release = released
        return result
    monkeypatch.setattr(scheduler.lock, "take", take)
    return sequence


def test_lock_order_of_the_service(root, taken, capsys):
    assert run(World(root, START, [0])) == 0
    assert taken == [lock.SCHEDULER, lock.RUN, lock.SCHEDULER_STATE, lock.SCHEDULER_STATE]


def test_lock_order_of_a_manual_run(root, taken, capsys):
    assert run(World(root, START, [0], manual=True), ["--once"]) == 0
    assert taken == [lock.RUN, lock.SCHEDULER_STATE, lock.SCHEDULER_STATE]


def test_lock_order_of_resume(root, taken, capsys):
    assert run(World(root, START), ["--resume"]) == 0
    assert taken == [lock.SCHEDULER, lock.RUN, lock.SCHEDULER_STATE]


def test_state_lock_loses_no_change_under_concurrency(root, monkeypatch):
    """Two changes at once with a delay between load and write: both arrive (SCH15)."""
    original = stored.load_scheduler_state

    def slow(root_):
        payload = original(root_)
        time.sleep(0.1)
        return payload
    monkeypatch.setattr(scheduler.stored, "load_scheduler_state", slow)
    monkeypatch.setattr(scheduler, "LOCK_WAIT", 5)
    from upb_sync_core.output.log import Log
    from upb_sync_core.secret.register import SecretRegister
    context = scheduler.Context(root, SecretRegister(), Log.only_stderr(SecretRegister(), strict=False),
                                threading.Event(), [], None, None, None)
    results = []

    def reserve(st):
        refusal, new, seq = schedule_plan.reserve(st, START, None, manual=True, force=True)
        return new, seq

    def change():
        results.append(context.update(reserve))
    threads = [threading.Thread(target=change) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [1, 2]
    assert state(root)["next_seq"] == 3


# Codex code review round 1, SCI-R1: a signal while waiting for the state lock ends like any other signal, never as an
# internal error; an interrupted result save keeps the reservation.

def _sigterm_soon():
    timer = threading.Timer(0.3, os.kill, (os.getpid(), signal.SIGTERM))
    timer.start()
    return timer


class _HoldStateAtSpawn(World):
    """The state lock is taken by someone else while the child runs; SIGTERM arrives during the result save."""

    def spawn(self, args, env, fds):
        child = super().spawn(args, env, fds)
        self.held = lock.take(self.root, lock.SCHEDULER_STATE, wait_time=0)
        self.timer = _sigterm_soon()
        return child


@pytest.mark.parametrize("manual", [False, True])
def test_signal_while_waiting_for_the_state_lock_before_the_reservation_sci_r1(root, monkeypatch, capsys, manual):
    monkeypatch.setattr(scheduler, "LOCK_WAIT", 10)
    world = World(root, START, [0], manual=manual)
    with lock.take(root, lock.SCHEDULER_STATE, wait_time=0):
        timer = _sigterm_soon()
        code = run(world, ["--once"] if manual else [])
        timer.join()
    out = lines(capsys)
    assert not any("internal_error" in line for line in out), out
    assert world.spawned == [] and state(root) is None
    if manual:
        assert code == 143
    else:
        assert code == 0 and out[-1] == "[upb-sync][INFO] step=scheduler_stop comparison=sigterm"


@pytest.mark.parametrize("manual", [False, True])
def test_signal_while_waiting_for_the_state_lock_at_the_result_keeps_the_reservation_sci_r1(
        root, monkeypatch, capsys, manual):
    monkeypatch.setattr(scheduler, "LOCK_WAIT", 10)
    world = _HoldStateAtSpawn(root, START, [0], manual=manual)
    try:
        code = run(world, ["--once"] if manual else [])
    finally:
        world.timer.join()
        world.held.release()
    out = lines(capsys)
    assert not any("internal_error" in line for line in out), out
    assert len(world.spawned) == 1
    st = state(root)
    assert st == world.spawned[0]["state"]  # the reservation, unchanged: result unknown
    assert st["applied_seq"] == 0 and st["login_not_before"] == "2026-11-09T13:00:00Z"
    if manual:
        assert code == 143
    else:
        assert code == 0 and out[-1] == "[upb-sync][INFO] step=scheduler_stop comparison=sigterm"


# D470 (plan login-backoff): the block follows the login state the child reports

@pytest.mark.parametrize("code, logins, block", [
    (143, ["attempt panda", "accepted panda"], None),  # aborted after the login
    (143, ["attempt panda", "accepted panda", "attempt paul", "accepted paul"], None),  # after both logins
    (-9, ["attempt panda", "accepted panda"], None),  # crashed after the login
    (143, ["attempt panda", "accepted panda", "attempt paul"], "2026-11-09T13:00:00Z"),  # during PAUL's login
    (143, ["attempt panda"], "2026-11-09T13:00:00Z"),  # during PANDA's login
    (143, [], "2026-11-09T13:00:00Z"),  # before the login
    (-9, ["attempt panda", "accepted panda", "attempt paul", "refused paul"], "2026-11-09T22:00:00Z"),
    (3, ["attempt panda", "refused panda"], "2026-11-09T22:00:00Z"),
])
def test_service_block_after_the_reported_login(root, monkeypatch, capsys, code, logins, block):
    monkeypatch.setenv("SYNC_SCHEDULE", "0 * * * *")
    world = World(root, START, [code, 0], until=START + timedelta(hours=1, minutes=30), logins=[logins, []])
    assert run(world) == 0
    st = state(root)
    if block is None:
        assert [c["at"] for c in world.spawned] == [START, START + timedelta(hours=1)]  # the next slot runs
    else:
        assert len(world.spawned) == 1 and st["login_not_before"] == block
        assert any("comparison=login_backoff" in line for line in lines(capsys))


def test_login_note_is_saved_before_the_result(root, monkeypatch, capsys):
    saved = []
    original = stored.save_scheduler_state

    def save(storage, payload):
        saved.append((payload["applied_seq"], payload["login_not_before"]))
        original(storage, payload)
    monkeypatch.setattr(scheduler.stored, "save_scheduler_state", save)
    world = World(root, START, [143], logins=[["attempt panda", "accepted panda"]])
    assert run(world) == 0
    assert saved == [(0, "2026-11-09T13:00:00Z"), (0, None), (1, None)]
