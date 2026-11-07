"""CS1, CS2, CS8, CS11, CS13 (plan calendar-sync §3, §3b, §8, §10, §11) in process: start checks, disabled
mode, locks, schedule and error classes with a patched clock, logs."""

import io
import json
import os
import threading
import time

import httpx
import pytest

from calendar_fixtures import World, event_json
from helpers.dav_mock import ORIGIN, DavMock
from upb_sync_core.storage import lock
from upb_sync_calendar_sync import service, snapshot

ENV = {"DAV_SERVER": ORIGIN + "/", "DAV_USER": "upb-sync", "DAV_PASSWORD": "synthetic-dav-pass"}


@pytest.fixture
def root(tmp_path, monkeypatch):
    for name in ("logs", "state"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("SYNC_ROOT", str(tmp_path))
    return tmp_path


# CS1: start errors end with 4 before the log, without a request and without the value

@pytest.mark.parametrize("env, error", [
    ({"DAV_SERVER": "http://dav.example.org/"}, "dav_config_invalid"),
    ({"DAV_SERVER": "https://192.0.2.1/"}, "dav_config_invalid"),
    ({"DAV_SERVER": "https://u:p@dav.example.org/"}, "dav_config_invalid"),
    ({"DAV_SERVER": "https://dav.example.org/?q=1"}, "dav_config_invalid"),
    ({"DAV_SERVER": "https://paul.uni-paderborn.de/"}, "dav_config_invalid"),
    ({"DAV_SERVER": "https://youtu.be/"}, "dav_config_invalid"),
    ({"DAV_PASSWORD": ""}, "credentials_missing"),
    ({"DAV_PASSWORD": "abc"}, "secret_too_short"),
    ({"DAV_PASSWORD": "synthetic pass"}, "credentials_missing"),
    ({"DAV_SERVER": "", "DAV_PASSWORD": ""}, "dav_config_invalid"),
])
def test_invalid_configuration_exit_4_before_the_log_ten_starts(root, monkeypatch, capsys, env, error):
    calls = []
    monkeypatch.setattr("upb_sync_core.net.transport.Transport.send", lambda *a: calls.append(a))
    for _ in range(10):
        for name, value in {**ENV, **env}.items():
            monkeypatch.setenv(name, value)
        assert service.main([]) == 4
    err = capsys.readouterr().err
    assert err.count(f"error={error}") == 10 and calls == [] and list((root / "logs").glob("*.log")) == []
    for value in {**ENV, **env}.values():
        if len(value) >= 4 and value not in ("upb-sync",):
            assert value not in err
    assert "DAV_PASSWORD" not in os.environ


def test_arguments_and_unwritable_directories_exit_4(root, monkeypatch, capsys):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    assert service.main(["--x"]) == 4
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    (root / "state").rmdir()
    assert service.main([]) == 4
    assert "error=directory_missing" in capsys.readouterr().err and list((root / "logs").glob("*.log")) == []


def test_reads_no_imt_value(root, monkeypatch):
    """CS1: the calendar service neither reads nor registers IMT_* (the loader of the sync is not imported)."""
    import sys
    monkeypatch.setenv("IMT_PASS", "synthetic-imt-value")
    monkeypatch.setenv("DAV_USER", "upb-sync")
    assert service.main([]) == 4  # partly set → error before anything else
    assert os.environ["IMT_PASS"] == "synthetic-imt-value"
    assert "upb_sync_core.secret.credentials" not in {m for m in sys.modules if m.startswith("upb_sync_calendar")}


# CS2: disabled mode

def test_all_dav_empty_disabled_one_stderr_line_no_log_no_request_until_the_signal(root, monkeypatch, capsys):
    for name in ENV:
        monkeypatch.setenv(name, "")
    calls = []
    monkeypatch.setattr("upb_sync_core.net.transport.Transport.send", lambda *a: calls.append(a))
    import signal
    timer = threading.Timer(1.5, lambda: os.kill(os.getpid(), signal.SIGTERM))
    timer.start()
    begin = time.monotonic()
    assert service.main([]) == 0
    assert time.monotonic() - begin >= 1.4
    err = capsys.readouterr().err.splitlines()
    assert err == ["[upb-sync][INFO] step=calendar_disabled"] and calls == [] and list((root / "logs").glob("*.log")) == []


def test_only_dav_user_is_no_disabled_mode(root, monkeypatch, capsys):
    monkeypatch.setenv("DAV_USER", "upb-sync")
    assert service.main([]) == 4
    assert "calendar_disabled" not in capsys.readouterr().err and list((root / "logs").glob("*.log")) == []


# Loop with a patched clock (CS6 schedule, CS11)

class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    w.set_inventory("course-72243", [event_json("panda:event:1", "A", day=3), event_json("panda:event:2", "B", day=4)])
    yield w
    w.close()


def loop(world, mock_transport=None):
    clock = Clock()
    return service.Loop(world.calendar(mock_transport), world.root, threading.Event(), clock=clock), clock


def test_second_round_without_change_only_after_60_min_with_two_requests(world):
    l, clock = loop(world)
    l.tick()
    count = len(world.mock.requests)
    for minutes in range(1, 60):
        clock.t = 1000.0 + minutes * 60
        l.tick()
    assert len(world.mock.requests) == count
    clock.t = 1000.0 + 3600
    l.tick()
    assert [(r.method, r.headers.get("depth")) for r in world.mock.requests[count:]] == [("PROPFIND", "0"),
                                                                                      ("PROPFIND", "1")]


def test_changed_inventory_or_new_run_starts_a_round_at_the_next_tick(world):
    l, clock = loop(world)
    l.tick()
    count = len(world.mock.requests)
    world.runs.append({"time": "2026-11-05T11:00:00Z", "exit_code": 0, "scope": "full"})
    world.write_state()
    clock.t += 60
    l.tick()
    assert len(world.mock.requests) == count + 2


def test_log_does_not_grow_without_an_event(world):
    l, clock = loop(world)
    l.tick()
    size = len(world.lines())
    for minutes in range(1, 59):
        clock.t = 1000.0 + minutes * 60
        l.tick()
    assert len(world.lines()) == size


@pytest.mark.parametrize("status", [500, 503, 429])
def test_transient_errors_back_off_1_2_4_to_60_min(world, status):
    world.mock.status_for[("PROPFIND", "/")] = status
    l, clock = loop(world)
    attempts = []
    for minute in range(0, 600):
        clock.t = 1000.0 + minute * 60
        before = len(world.mock.requests)
        l.tick()
        if len(world.mock.requests) > before:
            attempts.append(minute)
    assert attempts[:7] == [0, 1, 3, 7, 15, 31, 63] and all(b - a == 60 for a, b in zip(attempts[6:], attempts[7:]))
    assert any(z.get("error") == "dav_status" and z.get("step") == "reconcile" for z in world.lines())


def test_retry_after_respected_up_to_60_min(world):
    world.mock.status_for[("PROPFIND", "/")] = [503]
    world.mock.retry_after = "1200"
    l, clock = loop(world)
    l.tick()
    count = len(world.mock.requests)
    clock.t += 19 * 60
    l.tick()
    assert len(world.mock.requests) == count
    clock.t += 60
    l.tick()
    assert len(world.mock.requests) > count


def test_auth_failure_next_attempt_only_after_60_min(world):
    world.mock.unauthorized = True
    l, clock = loop(world)
    l.tick()
    assert len(world.mock.requests) == 1
    for minutes in range(1, 60):
        clock.t = 1000.0 + minutes * 60
        l.tick()
    assert len(world.mock.requests) == 1
    clock.t = 1000.0 + 3600
    l.tick()
    assert len(world.mock.requests) == 2
    assert any(z.get("error") == "dav_auth_failed" for z in world.lines())


def test_unexpected_exception_is_a_service_error_and_the_loop_goes_on(world, monkeypatch):
    l, clock = loop(world)
    monkeypatch.setattr(snapshot, "read", int)  # int(root, wait=…) raises TypeError inside the loop
    waits = []

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 3:
            l.stop.set()
        return l.stop.is_set()
    monkeypatch.setattr(l.stop, "wait", wait)
    l.run()
    errors = [z for z in world.lines() if z.get("step") == "service_error"]
    assert len(waits) == 3 and len(errors) == 1  # the next ticks fall into the error backoff (1 min, then 2 …)
    assert all(z["error"] == "internal_error" and z["location"].startswith("upb_sync_calendar_sync") for z in errors)
    assert l.error_until is not None and l.errors >= 1


@pytest.mark.parametrize("change", ["missing", "migration", "version"])
def test_kh1_state_unavailable_no_request_and_one_waiting_line(world, change):
    path = world.root / "state" / "state.json"
    if change == "missing":
        path.unlink()
    elif change == "migration":
        (world.root / "state" / "migration.json").write_text("{}")
    else:
        path.write_text(json.dumps({"version": 1}))
    l, clock = loop(world)
    for _ in range(5):
        l.tick()
        clock.t += 60
    assert world.mock.requests == []
    waiting = [z for z in world.lines() if z.get("step") == "service_waiting"]
    assert len(waiting) == 1 and waiting[0]["comparison"] == "state_unavailable"


def test_kh1a_invalid_inventory_puts_but_no_delete(world):
    world.mock.add_calendar()
    world.mock.add_item("foreign.ics")
    (world.root / "state" / "events" / "course-1.json").write_text("{broken")
    l, _ = loop(world)
    l.tick()
    assert [r.method for r in world.mock.writes()] == ["PUT", "PUT"]
    assert any(z.get("error") == "events_inventory_invalid" for z in world.lines())


# CS8: locks

def test_snapshot_only_under_the_storage_lock_and_no_request_while_held(world, monkeypatch):
    taken = []
    original = lock.take

    def spy(root, name=lock.STORAGE, **kw):
        held = original(root, name, **kw)
        taken.append(name)
        release = held.release

        def released():
            taken.append(f"release {name}")
            release()
        held.release = released
        return held
    monkeypatch.setattr(lock, "take", spy)
    requests_at_release = []
    monkeypatch.setattr(snapshot, "_read_all", (lambda f: lambda root: (requests_at_release.append(
        len(world.mock.requests)), f(root))[1])(snapshot._read_all))
    l, _ = loop(world)
    l.tick()
    assert taken[:2] == [lock.STORAGE, f"release {lock.STORAGE}"] and requests_at_release == [0]


def test_sync_holding_the_storage_lock_20_min_service_waits_and_sends_nothing(world, monkeypatch):
    held = lock.take(world.root, lock.STORAGE)
    waits = []

    def fake_sleep(seconds):
        waits.append(seconds)
        assert world.mock.requests == []
        if len(waits) == 240:  # 20 min in 5 s steps
            held.release()
    monkeypatch.setattr(lock, "_sleep", fake_sleep)
    l, _ = loop(world)
    l.tick()
    assert len(waits) == 240 and set(waits) == {5.0} and len(world.mock.writes()) == 3


def test_stop_while_waiting_for_the_storage_lock(world, monkeypatch):
    held = lock.take(world.root, lock.STORAGE)
    l, _ = loop(world)
    monkeypatch.setattr(lock, "_sleep", lambda s: l.stop.set())
    with pytest.raises(service.Stopped):
        l.tick()
    held.release()
    assert world.mock.requests == []


# CS13: logs

def test_log_file_name_allowlist_and_fixed_host(world):
    l, _ = loop(world)
    l.tick()
    (file,) = (world.root / "logs").iterdir()
    assert file.name.startswith("calendar-") and file.name.endswith(".log")
    lines = world.lines()
    assert all(z.get("host") in (None, "dav") for z in lines)
    assert not any(z.get("error") == "log_field_inadmissible" for z in lines)
    text = file.read_text()
    assert "dav.example.org" not in text and "/upb-sync/" not in text and "Krypto" not in text
    request_lines = [z for z in lines if "rule" in z]
    assert request_lines and all({"rule", "method", "host"} <= set(z) for z in request_lines)


def test_calendar_log_is_no_evidence_for_the_live_check():
    import importlib.util
    from helpers.paths import SYNC_SCRIPTS
    spec = importlib.util.spec_from_file_location("live_check", SYNC_SCRIPTS / "live_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as directory:
        logs = Path(directory) / "logs"
        logs.mkdir()
        (logs / "20261105T100000Z.log").write_text("")
        (logs / "calendar-20261105T100001Z.log").write_text("")
        assert {p.name for p in module._logs(Path(directory))} == {"20261105T100000Z.log"}


# Plan deletion §6 (D289; DEL18): the snapshot reads retired_stores; a round deletes a retired store's events

def test_round_deletes_the_events_of_a_retired_store_del18(world):
    import json as _json
    from calendar_fixtures import event_json as _event

    world.set_inventory("course-1", [_event(f"panda:event:{10 + i}", day=5 + i) for i in range(3)])
    calendar = world.calendar()
    calendar.round(world.snapshot())
    assert len(world.mock.names()) == 5
    world.remove_inventory("course-1")
    state = _json.loads((world.root / "state/state.json").read_text())
    state["retired_stores"] = {"course-1": "2026-11-05T11:00:00Z"}
    (world.root / "state/state.json").write_text(_json.dumps(state))
    assert world.snapshot().retired == {"course-1"}
    calendar.round(world.snapshot())
    assert len(world.mock.names()) == 2
    assert not any(z.get("step") == "calendar_deletion_deferred" for z in world.lines())
    assert all("if-match" in r.headers for r in world.mock.writes() if r.method == "DELETE")
