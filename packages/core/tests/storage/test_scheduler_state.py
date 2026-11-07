"""SCH8 in part (plan scheduler §4.6): scheduler state `state/sync-scheduler.json` with an allowlist; three locks."""

import copy
import fcntl
import io
import json
import os

import pytest

from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import lock, state
from upb_sync_core.storage.storage import SecretInOutput, Storage

T1, T2, T3 = "2026-11-07T02:00:00Z", "2026-11-07T02:00:05Z", "2026-11-07T02:10:00Z"


@pytest.fixture
def storage(tmp_path):
    for name in ("data", "state", "logs"):
        (tmp_path / name).mkdir()
    register = SecretRegister()
    log = Log.open_in(tmp_path / "logs", register, strict=True, stderr=io.StringIO())
    yield Storage(tmp_path, register, log)
    log.close()


def valid():
    return {"version": 1, "next_seq": 4, "applied_seq": 2,
            "last_run": {"seq": 3, "start": T2, "slot": T1, "end": T3, "exit_code": 3, "outcome": "login_refused"},
            "login_not_before": "2026-11-07T14:00:05Z",
            "streak": {"outcome": "login_refused", "first": T2, "last": T2, "runs": 1},
            "halted": None}


def test_new_state():
    assert state.new_scheduler_state() == {"version": 1, "next_seq": 1, "applied_seq": 0, "last_run": None,
                                           "login_not_before": None, "streak": None, "halted": None}
    state.check_scheduler_state(state.new_scheduler_state())
    state.check_scheduler_state(valid())


@pytest.mark.parametrize("outcome", ["ok", "error", "login_refused", "run_not_startable", "run_crashed", "aborted"])
def test_every_outcome_is_accepted(outcome):
    payload = valid()
    payload["last_run"]["outcome"] = outcome
    state.check_scheduler_state(payload)


def test_unknown_result_and_halt_are_accepted():
    payload = valid()
    payload["last_run"].update(end=None, exit_code=None, outcome=None)
    payload["halted"] = {"outcome": "run_crashed", "since": T3}
    state.check_scheduler_state(payload)


def _set(path, value):
    def change(d):
        target = d
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
    return change


def _drop(path):
    def change(d):
        target = d
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]
    return change


@pytest.mark.parametrize("change", [
    _set(("version",), 2), _set(("version",), True), _set(("extra",), 1), _drop(("version",)), _drop(("halted",)),
    _set(("next_seq",), 0), _set(("next_seq",), "4"), _set(("next_seq",), True), _set(("next_seq",), 4.0),
    _set(("applied_seq",), -1), _set(("applied_seq",), 4), _set(("applied_seq",), None),
    _set(("last_run",), {}), _set(("last_run", "seq"), 0), _set(("last_run", "seq"), 4),
    _drop(("last_run", "slot")), _set(("last_run", "extra"), 1),
    _set(("last_run", "start"), "2026-11-07T02:00:05.000000Z"), _set(("last_run", "start"), "2026-11-07 02:00:05"),
    _set(("last_run", "start"), "2026-13-07T02:00:05Z"), _set(("last_run", "slot"), None),
    _set(("last_run", "exit_code"), 256), _set(("last_run", "exit_code"), -65), _set(("last_run", "exit_code"), "3"),
    _set(("last_run", "outcome"), "unknown"), _set(("last_run", "end"), None), _set(("last_run", "outcome"), None),
    _set(("login_not_before",), "tomorrow"), _set(("login_not_before",), 0),
    _set(("streak",), {}), _set(("streak", "outcome"), "ok"), _set(("streak", "outcome"), "aborted"),
    _set(("streak", "first"), T3), _set(("streak", "runs"), 0), _set(("streak", "runs"), True),
    _drop(("streak", "last")),
    _set(("halted",), {"outcome": "error", "since": T3}), _set(("halted",), {"outcome": "login_refused"}),
    _set(("halted",), {"outcome": "run_crashed", "since": "x"}), _set(("halted",), "login_refused"),
])
def test_allowlist(change):
    payload = valid()
    change(payload)
    with pytest.raises(ValueError):
        state.check_scheduler_state(payload)


def test_round_trip_through_the_storage_write_path(storage):
    state.save_scheduler_state(storage, valid())
    path = storage.root / "state" / state.SCHEDULER_FILE
    assert path.name == "sync-scheduler.json"
    assert json.loads(path.read_text()) == valid()
    assert state.load_scheduler_state(storage.root) == valid()


def test_missing_is_none_invalid_is_invalid(storage):
    assert state.load_scheduler_state(storage.root) is None
    path = storage.root / "state" / state.SCHEDULER_FILE
    path.write_text("{")
    assert state.load_scheduler_state(storage.root) is state.INVALID
    payload = valid()
    payload["halted"] = {"outcome": "ok", "since": T3}
    path.write_text(json.dumps(payload))
    assert state.load_scheduler_state(storage.root) is state.INVALID
    path.write_bytes(b"\xff")
    assert state.load_scheduler_state(storage.root) is state.INVALID


def test_an_invalid_state_is_never_written(storage):
    payload = valid()
    payload["streak"]["runs"] = 0
    with pytest.raises(ValueError):
        state.save_scheduler_state(storage, payload)
    assert not (storage.root / "state" / state.SCHEDULER_FILE).exists()


def test_a_secret_is_never_written(storage):
    storage._register.remember("2026-11-07T02:00:05Z")  # pathological: a remembered value equal to a time
    with pytest.raises(SecretInOutput):
        state.save_scheduler_state(storage, copy.deepcopy(valid()))


@pytest.mark.parametrize("name, file", [(lock.SCHEDULER, ".sync-scheduler.lock"), (lock.RUN, ".sync-run.lock"),
                                        (lock.SCHEDULER_STATE, ".sync-scheduler-state.lock")])
def test_scheduler_locks_exclusive_and_cloexec(tmp_path, name, file):
    (tmp_path / "state").mkdir()
    assert name == file
    lock.check(tmp_path, name)
    with lock.take(tmp_path, name, wait_time=0) as held:
        assert fcntl.fcntl(held.fd, fcntl.F_GETFD) & fcntl.FD_CLOEXEC
        with pytest.raises(lock.Blocked):
            lock.take(tmp_path, name, wait_time=0)
        with lock.take(tmp_path, lock.STORAGE, wait_time=0):  # independent of the storage lock
            pass
    with lock.take(tmp_path, name, wait_time=0):
        pass
    assert os.path.exists(tmp_path / "state" / file)
