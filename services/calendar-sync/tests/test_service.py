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
from upb_sync_calendar_sync import ical, service, snapshot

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
                                                                                      ("PROPFIND", "1")] * 2


def test_changed_inventory_or_new_run_starts_a_round_at_the_next_tick(world):
    l, clock = loop(world)
    l.tick()
    count = len(world.mock.requests)
    world.runs.append({"time": "2026-11-05T11:00:00Z", "exit_code": 0, "scope": "full"})
    world.write_state()
    clock.t += 60
    l.tick()
    assert len(world.mock.requests) == count + 4  # K1 and K3 per collection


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


def test_invalid_inventory_neither_put_nor_delete_for_it_others_normal_cc8(world):
    """CC8 (replaces KH1a): only the invalid store stays as it is; foreign resources go; the round is incomplete."""
    world.set_inventory("course-1", [event_json("panda:event:7", day=7)])
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.mock.add_item("foreign.ics")
    world.set_tombstones({"course-1": {"panda:event:7": "submission"}})
    (world.root / "state" / "events" / "course-1.json").write_text("{broken")
    world.set_inventory("course-72243", [event_json("panda:event:1", "A neu", day=3)])  # 2 removed with tombstone
    world.set_tombstones({"course-1": {"panda:event:7": "submission"}, "course-72243": {"panda:event:2": "submission"}})
    before = len(world.mock.requests)
    result = calendar.round(world.snapshot())
    writes = [(r.method, r.path.rsplit("/", 1)[1]) for r in world.mock.requests[before:] if r.method != "PROPFIND"]
    own = {ical.item_name(k, i) + ".ics" for k, i in (("course-72243", "panda:event:1"),
                                                      ("course-72243", "panda:event:2"))}
    assert sorted(writes) == sorted([("PUT", ical.item_name("course-72243", "panda:event:1") + ".ics"),
                                     ("DELETE", ical.item_name("course-72243", "panda:event:2") + ".ics"),
                                     ("DELETE", "foreign.ics")])
    assert ical.item_name("course-1", "panda:event:7") + ".ics" in world.mock.names() and own & set(world.mock.names())
    assert result.status == "incomplete"
    (line,) = [z for z in world.lines() if z.get("step") == "calendar_deletion_deferred"]
    assert line["comparison"] == "invalid" and line["error"] == "calendar_deletion_deferred"


def test_invalid_tombstone_file_no_d1_but_d2_to_d4_run_cc8(world):
    calendar = world.calendar()
    world.set_inventory("course-1", [event_json("panda:event:7", day=7)])
    calendar.round(world.snapshot())
    world.mock.add_item("foreign.ics")
    world.set_inventory("course-72243", [event_json("panda:event:1", "A", day=3)])
    world.remove_inventory("course-1")
    world.retired = {"course-1": "2026-11-05T11:00:00Z"}
    world.write_state()
    world.set_tombstones(raw="{kaputt")
    result = calendar.round(world.snapshot())
    names = set(world.mock.names())
    assert ical.item_name("course-72243", "panda:event:2") + ".ics" in names  # D1 suspended (D7)
    assert ical.item_name("course-1", "panda:event:7") + ".ics" not in names and "foreign.ics" not in names
    assert result.status == "incomplete"
    assert [z["comparison"] for z in world.lines() if z.get("step") == "calendar_deletion_deferred"] == ["invalid"]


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
    assert len(waits) == 240 and set(waits) == {5.0} and len(world.mock.writes()) == 4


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


# Plan calendar-confirmation §4, §5 (D326, D327): deletion only after the sync's explicit removals

def own(key, event_id):
    return ical.item_name(key, event_id) + ".ics"


def writes_since(world, start):
    return [(r.method, r.path.rsplit("/", 1)[1], r.headers.get("if-match")) for r in world.mock.requests[start:]
            if r.method in ("PUT", "DELETE")]


def test_scenario_3_runs_only_with_exit_1_six_tombstones_six_deletes_cc5(tmp_path):
    world = World(tmp_path)
    world.runs = [{"time": f"2026-11-0{d}T10:00:00Z", "exit_code": 1, "scope": "full"} for d in range(1, 5)]
    world.write_state()
    a = [event_json(f"panda:event:{i}", day=i) for i in range(1, 11)]
    b = [event_json(f"panda:event:{100 + i}", day=i) for i in range(1, 11)]
    world.set_inventory("course-1", a)
    world.set_inventory("course-2", b)
    calendar = world.calendar()
    calendar.round(world.snapshot())
    assert len(world.mock.names()) == 20
    world.set_inventory("course-2", b[:4])
    world.set_inventory("course-1", a[:7])  # A loses three without tombstones (e.g. read before the update)
    world.set_tombstones({"course-2": {e["id"]: "submission" for e in b[4:]}})
    start = len(world.mock.requests)
    result = calendar.round(world.snapshot())
    deletes = sorted(n for m, n, _ in writes_since(world, start) if m == "DELETE")
    assert deletes == sorted(own("course-2", e["id"]) for e in b[4:]) and result.status == "complete"
    assert {own("course-1", e["id"]) for e in a} <= set(world.mock.names())
    assert result.metrics["items_orphaned"] == 3
    world.close()


def test_whole_state_lost_or_store_missing_nothing_deleted_but_foreign_cc6(world):
    calendar = world.calendar()
    world.set_inventory("course-1", [event_json("panda:event:7", day=7)])
    calendar.round(world.snapshot())
    world.mock.add_item("foreign.ics")
    world.remove_inventory("course-1")  # store A missing, no retired_stores
    start = len(world.mock.requests)
    calendar.round(world.snapshot())
    assert [(m, n) for m, n, _ in writes_since(world, start)] == [("DELETE", "foreign.ics")]
    for path in (world.root / "state").rglob("*.json"):  # state/ lost: a fresh state.json, nothing else
        path.unlink()
    world.inventories.clear()
    world.write_state()
    start = len(world.mock.requests)
    result = calendar.round(world.snapshot())
    assert writes_since(world, start) == [] and len(world.mock.names()) == 3 and result.metrics["items_orphaned"] == 3


def test_lost_service_state_d1_d3_d4_unchanged_cc6(world):
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.mock.add_item("foreign.ics")
    (world.root / "state" / "calendar-sync.json").unlink()
    world.set_inventory("course-72243", [event_json("panda:event:1", "A", day=3, kind="unknown")])  # D3
    world.set_tombstones({"course-72243": {"panda:event:2": "submission"}})  # D1
    calendar.round(world.snapshot())
    assert world.mock.names() == {}


def test_unrepresentable_event_deleted_d3(world):
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.set_inventory("course-72243", [event_json("panda:event:1", "A", day=3, kind="unknown"),
                                         event_json("panda:event:2", "B", day=4)])
    start = len(world.mock.requests)
    calendar.round(world.snapshot())
    assert [(m, n) for m, n, _ in writes_since(world, start)] == [("DELETE", own("course-72243", "panda:event:1"))]


def test_tombstone_of_an_id_that_is_back_deletes_nothing_d5(world):
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.set_tombstones({"course-72243": {"panda:event:2": "submission"}})
    start = len(world.mock.requests)
    calendar.round(world.snapshot())
    assert writes_since(world, start) == []


def test_marking_lifecycle_cc10(world):
    calendar = world.calendar()
    calendar.round(world.snapshot())
    first = dict(world.mock.names())
    world.defer("event:course-72243:panda:event:2")
    start = len(world.mock.requests)
    result = calendar.round(world.snapshot())
    (put,) = writes_since(world, start)
    assert put[:2] == ("PUT", own("course-72243", "panda:event:2")) and put[2] == first[put[1]][0]
    body = world.mock.names()[put[1]][1]
    assert b"STATUS:CANCELLED\r\n" in body and b"DESCRIPTION:CANCELED\\nArt: Abgabe" in body
    assert result.metrics["items_marked"] == 1
    start = len(world.mock.requests)
    calendar.round(world.snapshot())
    assert writes_since(world, start) == []
    world.defer()  # the event came back: the sync dropped the deferral
    start = len(world.mock.requests)
    calendar.round(world.snapshot())
    (put,) = writes_since(world, start)
    assert put[0] == "PUT" and b"CANCEL" not in world.mock.names()[put[1]][1]
    world.defer("event:course-72243:panda:event:2")
    calendar.round(world.snapshot())
    world.defer()
    world.set_inventory("course-72243", [event_json("panda:event:1", "A", day=3)])
    world.set_tombstones({"course-72243": {"panda:event:2": "submission"}})
    start = len(world.mock.requests)
    calendar.round(world.snapshot())
    assert [(m, n) for m, n, _ in writes_since(world, start)] == [("DELETE", own("course-72243", "panda:event:2"))]


def test_course_and_semester_deferral_mark_every_event_then_retired_deletes_cc10(world):
    world.set_inventory("general-WS2026-27", [event_json("uni-web:WS2026-27:semester", kind="date", source="uni-web",
                                                         subsources=["uni-web"], type="semester")])
    world.set_inventory("timetable-WS2026-27", [event_json("paul:session:1", source="paul", subsources=["paul-ics"],
                                                           type="course-event")])
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.defer("course:72243", "semester:WS2026-27")
    calendar.round(world.snapshot())
    assert all(b"STATUS:CANCELLED\r\n" in body for _, body in world.mock.names().values())
    for key in ("course-72243", "general-WS2026-27", "timetable-WS2026-27"):
        world.remove_inventory(key)
    world.defer()
    world.retired = {k: "2026-11-05T11:00:00Z" for k in ("course-72243", "general-WS2026-27", "timetable-WS2026-27")}
    world.write_state()
    calendar.round(world.snapshot())
    assert world.mock.names() == {}


def test_missing_store_without_retired_stores_stays_cc11(world):
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.remove_inventory("course-72243")
    start = len(world.mock.requests)
    result = calendar.round(world.snapshot())
    assert writes_since(world, start) == [] and result.metrics["items_orphaned"] == 2


def _as_version_1(world):
    """The service state of a build before the package (version 1 with `deferred`)."""
    path = world.root / "state" / "calendar-sync.json"
    payload = json.loads(path.read_text())
    payload.pop("tasks")
    payload.update(version=1, deferred={own("course-72243", "panda:event:1"): {"since": "2026-11-05T10:00:00Z",
                                                                                "rule": "kh2"}})
    payload["last_round"]["status"] = "deferred"
    path.write_text(json.dumps(payload))


def test_update_from_version_1_no_put_no_delete_one_orphan_foreign_deleted_cc12_cc25(world):
    calendar = world.calendar()
    world.set_inventory("course-1", [event_json("panda:event:7", day=7)])
    calendar.round(world.snapshot())
    world.mock.add_item("foreign.ics")
    world.set_inventory("course-1", [])  # removed before the update: no tombstone
    _as_version_1(world)
    start = len(world.mock.requests)
    result = calendar.round(world.snapshot())
    assert [(m, n) for m, n, _ in writes_since(world, start)] == [("DELETE", "foreign.ics")]
    assert result.metrics["items_orphaned"] == 1 and result.metrics["items_unchanged"] == 2
    st = world.service_state()
    assert st["version"] == 2 and "deferred" not in st and st["tasks"]["items"] == {}
    assert own("course-1", "panda:event:7") in st["items"]


# Plan calendar-confirmation §6 (D313, D314, D316, D324): the task list beside the calendar

from upb_sync_calendar_sync import tasks as task_module  # noqa: E402

TASKS = "upb-sync-tasks/"
CMID = 3516727


def activity_events(cmid=CMID, module="assign", due="submission", base=500):
    link = f"https://panda.uni-paderborn.de/mod/{module}/view.php?id={cmid}"
    return [event_json(f"panda:event:{base}", "Öffnet", day=2, hour=8, type="opens", activity=cmid, url=link,
                       course=72243),
            event_json(f"panda:event:{base + 1}", "Fällig", day=20, type=due, activity=cmid, url=link, course=72243)]


def task(cmid=CMID, key="course-72243"):
    return task_module.task_name(key, cmid) + ".ics"


@pytest.fixture
def tasks_world(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "utc_now", lambda: datetime(2026, 11, 5, 10, tzinfo=UTC))
    w = World(tmp_path)
    w.set_inventory("course-72243", [event_json("panda:event:1", "A", day=3), *activity_events(),
                                     *activity_events(CMID + 1, "quiz", "closes", base=600)])
    yield w
    w.close()


from datetime import UTC, datetime  # noqa: E402


def test_task_list_created_with_two_tasks_beside_the_unchanged_calendar_cc18_cc21(tasks_world):
    w = tasks_world
    result = w.calendar().round(w.snapshot())
    mk = [r for r in w.mock.requests if r.method == "MKCALENDAR"]
    assert [r.path for r in mk] == ["/upb-sync/upb-sync/", "/upb-sync/upb-sync-tasks/"]
    assert b"<D:displayname>UPB Sync Aufgaben</D:displayname>" in mk[1].body and b'name="VTODO"' in mk[1].body
    assert b'name="VEVENT"' not in mk[1].body
    assert set(w.mock.names(TASKS)) == {task(), task(CMID + 1)} and len(w.mock.names()) == 5
    assert result.status == "complete" and result.metrics["tasks_created"] == 2
    st = w.service_state()
    assert set(st["tasks"]["items"]) == {task(), task(CMID + 1)}
    assert [l["step"] for l in w.lines() if l.get("step", "").startswith("tasks_")] == ["tasks_created"]
    order = [(r.method, r.path.split("/")[2]) for r in w.mock.requests if r.method in ("PUT", "DELETE")]
    assert order == sorted(order, key=lambda o: o[1] == "upb-sync-tasks")  # calendar first, then the task list


def test_existing_vtodo_list_adopted_and_vevent_only_list_invalid_calendar_reconciled_anyway_cc21(tmp_path,
                                                                                               monkeypatch):
    monkeypatch.setattr(service, "utc_now", lambda: datetime(2026, 11, 5, 10, tzinfo=UTC))
    for kind, expected in (("vtodo", "complete"), ("calendar", "incomplete")):
        w = World(tmp_path / kind)
        w.set_inventory("course-72243", activity_events())
        w.mock.add_calendar(kind, segment=TASKS)
        result = w.calendar().round(w.snapshot())
        assert [r.path for r in w.mock.requests if r.method == "MKCALENDAR"] == ["/upb-sync/upb-sync/"]
        assert len(w.mock.names()) == 2 and result.status == expected
        if kind == "calendar":
            assert w.mock.names(TASKS) == {}
            assert any(l.get("error") == "dav_calendar_invalid" and l.get("step") == "tasks" for l in w.lines())
        else:
            assert set(w.mock.names(TASKS)) == {task()}
            assert any(l.get("step") == "tasks_adopted" for l in w.lines())
        w.close()


def test_mkcalendar_of_the_task_list_fails_calendar_reconciled_kf7(tasks_world):
    w = tasks_world
    w.mock.status_for[("MKCALENDAR", "/upb-sync/upb-sync-tasks/")] = 403
    result = w.calendar().round(w.snapshot())
    assert result.status == "incomplete" and len(w.mock.names()) == 5 and w.mock.names(TASKS) == {}
    assert any(l.get("error") == "dav_calendar_create_failed" for l in w.lines())


def test_user_change_kept_until_ours_changes_deleted_task_created_again_cc20(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.mock.user_edit(task())
    for _ in range(3):
        start = len(w.mock.requests)
        result = calendar.round(w.snapshot())
        assert writes_since(w, start) == []
    assert result.metrics["tasks_kept_by_user"] == 1 and b"STATUS:COMPLETED" in w.mock.names(TASKS)[task()][1]
    events = w.inventories["course-72243"]
    events[2]["time"]["start"] = "2026-11-21T10:00:00+01:00"  # our side changes the due time
    w.set_inventory("course-72243", events)
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    writes = writes_since(w, start)
    assert ("PUT", task(), w.mock.requests[start:][-1].headers.get("if-match")) in writes
    assert b"STATUS:COMPLETED" in w.mock.names(TASKS)[task()][1]  # KC1 (D592): the user's checkmark stays
    del w.mock.items["/upb-sync/upb-sync-tasks/" + task()]  # the user deletes it
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    (put,) = [r for r in w.mock.requests[start:] if r.method == "PUT"]
    assert put.headers.get("if-none-match") == "*" and put.path.endswith(task())


def test_events_are_overwritten_in_the_calendar_as_before_cc20(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    path = "/upb-sync/upb-sync/" + own("course-72243", "panda:event:1")
    w.mock.items[path] = ('"user"', w.mock.items[path][1])
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert [(m, n, h) for m, n, h in writes_since(w, start)] == [("PUT", own("course-72243", "panda:event:1"),
                                                                  '"user"')]


def test_due_tombstone_deletes_the_task_opens_tombstone_never_cc18(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    events = w.inventories["course-72243"]
    w.set_inventory("course-72243", [e for e in events if e["id"] != "panda:event:600"])  # opens of the quiz
    w.set_tombstones({"course-72243": {"panda:event:600": {"at": "2026-11-05T09:00:00Z", "activity": CMID + 1,
                                                           "type": "opens"}}})
    calendar.round(w.snapshot())
    assert set(w.mock.names(TASKS)) == {task(), task(CMID + 1)}
    w.set_inventory("course-72243", [e for e in events if e["id"] not in ("panda:event:600", "panda:event:501")])
    w.set_tombstones({"course-72243": {"panda:event:600": {"at": "2026-11-05T09:00:00Z", "activity": CMID + 1,
                                                           "type": "opens"},
                                       "panda:event:501": {"at": "2026-11-05T09:00:00Z", "activity": CMID,
                                                           "type": "submission"}}})
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    deletes = sorted(n for m, n, _ in writes_since(w, start) if m == "DELETE")
    assert deletes == sorted([task(), own("course-72243", "panda:event:501")])
    assert set(w.mock.names(TASKS)) == {task(CMID + 1)}


def test_vanished_activity_with_a_deferred_due_event_stays_marked_then_tombstone_deletes_cc18(tasks_world):
    w = tasks_world
    w.manifest["activities"][str(CMID)] = {"course": 72243, "section": 1, "position": 1, "name": "Blatt 1",
                                           "module": "assign", "path": "data/WS2026-27/Krypto/A",
                                           "url": f"https://panda.uni-paderborn.de/mod/assign/view.php?id={CMID}",
                                           "submitted": "2026-11-04T08:00:00Z"}
    w.write_state()
    calendar = w.calendar()
    calendar.round(w.snapshot())
    assert b"STATUS:COMPLETED" in w.mock.names(TASKS)[task()][1]
    del w.manifest["activities"][str(CMID)]  # the deletion phase removed the activity entry
    w.defer("event:course-72243:panda:event:500", "event:course-72243:panda:event:501")
    calendar.round(w.snapshot())
    body = w.mock.names(TASKS)[task()][1]
    assert b"STATUS:CANCELLED" in body and b"SUMMARY:Krypto: F\xc3\xa4llig" in body and b"COMPLETED:" not in body
    w.defer()
    w.set_inventory("course-72243", [e for e in w.inventories["course-72243"] if e.get("activity") != CMID])
    w.set_tombstones({"course-72243": {"panda:event:500": "opens", "panda:event:501": {
        "at": "2026-11-05T09:00:00Z", "activity": CMID, "type": "submission"}}})
    calendar.round(w.snapshot())
    assert set(w.mock.names(TASKS)) == {task(CMID + 1)}


def test_due_event_missing_without_tombstone_task_stays_d8_cc18(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.set_inventory("course-72243", [e for e in w.inventories["course-72243"] if e["id"] != "panda:event:501"])
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot())
    assert writes_since(w, start) == [] and result.metrics["tasks_orphaned"] == 1
    events = w.inventories["course-72243"]
    w.set_inventory("course-72243", events + [event_json("panda:event:501", "Fällig", day=20, type="submission",
                                                         activity=CMID, kind="unknown", course=72243)])
    start = len(w.mock.requests)
    calendar.round(w.snapshot())  # unknown due time: the event goes (D3), the task stays (no D3 for tasks)
    assert [(m, n) for m, n, _ in writes_since(w, start)] == [("DELETE", own("course-72243", "panda:event:501"))]
    assert task() in w.mock.names(TASKS)


def test_retired_store_deletes_its_tasks_d2(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.remove_inventory("course-72243")
    w.retired = {"course-72243": "2026-11-05T11:00:00Z"}
    w.write_state()
    calendar.round(w.snapshot())
    assert w.mock.names(TASKS) == {} and w.mock.names() == {}


def test_kh4_per_collection_task_list_ends_calendar_goes_on_cc24(tasks_world):
    w = tasks_world
    w.set_inventory("course-72243", [*w.inventories["course-72243"],
                                     *activity_events(CMID + 2, base=700), *activity_events(CMID + 3, base=800)])
    calendar = w.calendar()
    w.mock.reject_vtodo = True
    w.mock.add_calendar()
    w.mock.add_item("foreign.ics")
    result = calendar.round(w.snapshot())
    assert result.status == "incomplete" and result.metrics["tasks_failed"] == 3
    assert result.metrics["items_created"] == 9 and "foreign.ics" not in w.mock.names()
    assert w.mock.names(TASKS) == {}


def test_start_reached_digest_changes_and_one_put_without_prefix_cc23(tmp_path, monkeypatch):
    clock_now = [datetime(2026, 11, 2, 6, 59, tzinfo=UTC)]  # 07:59 in Berlin, the start is 08:00
    monkeypatch.setattr(service, "utc_now", lambda: clock_now[0])
    w = World(tmp_path)
    w.set_inventory("course-72243", activity_events())
    l, clock = loop(w)
    l.tick()
    assert b"SUMMARY:[ab 02.11.] Krypto: F\xc3\xa4llig" in w.mock.names(TASKS)[task()][1]
    count = len(w.mock.requests)
    clock.t += 60
    l.tick()
    assert len(w.mock.requests) == count  # nothing changed: no round
    clock_now[0] = datetime(2026, 11, 2, 7, 0, tzinfo=UTC)
    clock.t += 60
    l.tick()
    puts = [r for r in w.mock.requests[count:] if r.method == "PUT"]
    assert len(puts) == 1 and puts[0].path.endswith(task()) and b"SUMMARY:Krypto: F\xc3\xa4llig" in puts[0].body
    count = len(w.mock.requests)
    for _ in range(3):
        clock.t += 60
        l.tick()
    assert len(w.mock.requests) == count
    w.close()


# KC1 (plan keep-checkmarks, D592): the user's checkmark stays when we write a task with new content

def reads_and_writes(world, start):
    return [(r.method, r.path.rsplit("/", 1)[1]) for r in world.mock.requests[start:]
            if r.method in ("GET", "PUT", "DELETE") and "/upb-sync-tasks/" in r.path]


def change_due(w, start="2026-11-21T10:00:00+01:00"):
    events = w.inventories["course-72243"]
    events[2]["time"]["start"] = start
    w.set_inventory("course-72243", events)


def test_user_checkmark_kept_when_our_content_changes_read_only_for_a_foreign_etag_kc1(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.mock.user_edit(task(), change=b"STATUS:COMPLETED\r\nCOMPLETED:20261110T120000Z")
    change_due(w)
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert reads_and_writes(w, start) == [("GET", task()), ("PUT", task())]  # one read, then the write
    body = w.mock.names(TASKS)[task()][1]
    assert b"\r\nSTATUS:COMPLETED\r\nCOMPLETED:20261110T120000Z\r\nPERCENT-COMPLETE:100\r\n" in body
    assert b"NEEDS-ACTION" not in body and b"VALARM" not in body and b"20261121T" in body  # the new due time
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot())  # nothing changed: neither read nor write
    assert reads_and_writes(w, start) == [] and result.metrics["tasks_unchanged"] == 2
    events = w.inventories["course-72243"]
    events[2]["title"] = "Fällig neu"  # our second change: the ETag is as we wrote it, the checkmark stays, no read
    w.set_inventory("course-72243", events)
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert reads_and_writes(w, start) == [("PUT", task())]
    again = w.mock.names(TASKS)[task()][1]
    assert "Fällig neu" in again.decode() and b"STATUS:COMPLETED\r\nCOMPLETED:20261110T120000Z" in again
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert reads_and_writes(w, start) == []


def test_checkmark_without_a_time_gets_ours_kc1(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.mock.user_edit(task())  # STATUS:COMPLETED only
    change_due(w)
    calendar.round(w.snapshot())
    assert b"STATUS:COMPLETED\r\nCOMPLETED:20261105T100000Z\r\n" in w.mock.names(TASKS)[task()][1]


def test_unticked_by_the_user_is_not_completed_again_kc1(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.mock.user_edit(task())
    change_due(w)
    calendar.round(w.snapshot())
    path = "/upb-sync/upb-sync-tasks/" + task()
    body = w.mock.items[path][1]
    open_again = body.replace(b"STATUS:COMPLETED", b"STATUS:NEEDS-ACTION")  # the user takes the tick back
    w.mock.items[path] = ('"unticked"', open_again)
    events = w.inventories["course-72243"]
    events[2]["title"] = "Fällig neu"
    w.set_inventory("course-72243", events)
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert reads_and_writes(w, start) == [("GET", task()), ("PUT", task())]
    assert b"STATUS:NEEDS-ACTION" in w.mock.items[path][1] and b"VALARM" in w.mock.items[path][1]


def test_no_read_without_a_foreign_etag_and_none_for_the_calendar_kc1(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    change_due(w)  # our change only; the user changed nothing
    events = w.inventories["course-72243"]
    events[0]["title"] = "Anderer Termin"  # and an event of the calendar
    w.set_inventory("course-72243", events)
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert [m for m, _ in reads_and_writes(w, start)].count("GET") == 0
    assert ("PUT", task()) in reads_and_writes(w, start) and b"STATUS:NEEDS-ACTION" in w.mock.names(TASKS)[task()][1]


def test_our_completed_stays_without_a_read_kc1(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.mock.user_edit(task(), change=b"STATUS:NEEDS-ACTION")  # a foreign ETag on an open task
    w.manifest["activities"][str(CMID)] = {
        "course": 72243, "section": 1, "position": 1, "name": "Blatt 1", "module": "assign",
        "path": "data/WS2026-27/Krypto/A", "url": f"https://panda.uni-paderborn.de/mod/assign/view.php?id={CMID}",
        "submitted": "2026-11-04T08:12:00Z"}
    w.write_state()
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert reads_and_writes(w, start) == [("PUT", task())]  # we say completed: no read needed
    assert b"STATUS:COMPLETED\r\nCOMPLETED:20261104T081200Z" in w.mock.names(TASKS)[task()][1]


@pytest.mark.parametrize("status, written", [(404, True), (403, False)])
def test_reading_fails_kc1(tasks_world, status, written):
    """404: the resource is gone, the write goes on (it fails or creates anew); another status: never overwrite
    what we could not read."""
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.mock.user_edit(task())
    change_due(w)
    w.mock.status_for[("GET", "/upb-sync/upb-sync-tasks/" + task())] = status
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot())
    assert (("PUT", task()) in reads_and_writes(w, start)) is written
    assert (b"STATUS:NEEDS-ACTION" if written else b"STATUS:COMPLETED") in w.mock.names(TASKS)[task()][1]
    assert result.metrics["tasks_failed"] == (0 if written else 1)


@pytest.mark.parametrize("broken", [b"", b"<html><body>Login</body></html>", b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"])
def test_unreadable_server_version_is_never_overwritten_kc_r1(tasks_world, broken):
    """KC-R1: HTTP 200 with a body that is no task: no PUT for this task, counted as failed."""
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    path = "/upb-sync/upb-sync-tasks/" + task()
    w.mock.user_edit(task())
    w.mock.items[path] = (w.mock.items[path][0], broken)
    change_due(w)
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot())
    assert reads_and_writes(w, start) == [("GET", task())] and w.mock.items[path][1] == broken
    assert result.metrics["tasks_failed"] == 1


def test_checkmark_set_after_an_open_put_without_an_etag_stays_kc_r2_round_2(tasks_world):
    """KC-R2, round 2: our PUT gave no strong ETag, the user ticks the task off, the next change must read first."""
    w = tasks_world
    w.mock.put_etag = "none"
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.mock.user_edit(task(), change=b"STATUS:COMPLETED\r\nCOMPLETED:20261110T120000Z")
    start = len(w.mock.requests)
    calendar.round(w.snapshot())  # unchanged round: the user's ETag is not taken over
    assert reads_and_writes(w, start) == []
    change_due(w)
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert reads_and_writes(w, start) == [("GET", task()), ("PUT", task())]
    assert b"STATUS:COMPLETED\r\nCOMPLETED:20261110T120000Z" in w.mock.names(TASKS)[task()][1]


def test_removed_checkmark_does_not_come_back_after_a_put_without_an_etag_kc_r2(tasks_world):
    """KC-R2: our PUT gave no strong ETag; the user takes the tick back; the next change reads and writes it open."""
    w = tasks_world
    w.mock.put_etag = "none"
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.mock.user_edit(task())
    change_due(w)
    calendar.round(w.snapshot())  # read, written completed, no ETag remembered
    path = "/upb-sync/upb-sync-tasks/" + task()
    assert b"STATUS:COMPLETED" in w.mock.items[path][1]
    w.mock.items[path] = ('"unticked"', w.mock.items[path][1].replace(b"STATUS:COMPLETED", b"STATUS:NEEDS-ACTION"))
    start = len(w.mock.requests)
    calendar.round(w.snapshot())  # unchanged round: nothing is taken over, nothing is sent
    assert reads_and_writes(w, start) == []
    events = w.inventories["course-72243"]
    events[2]["title"] = "Fällig neu"
    w.set_inventory("course-72243", events)
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert reads_and_writes(w, start) == [("GET", task()), ("PUT", task())]
    assert b"STATUS:NEEDS-ACTION" in w.mock.items[path][1] and b"STATUS:COMPLETED" not in w.mock.items[path][1]


# CC13 (plan calendar-confirmation §7; D149, D321): reconcile_end lines from a positive list, after a change only

def test_metrics_after_a_change_only_from_the_positive_list_cc13(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.defer("event:course-72243:panda:event:501")
    w.mock.add_item("foreign.ics")
    calendar.round(w.snapshot())
    lines = [z for z in w.lines() if z.get("step") == "reconcile_end"]
    assert all(z["metric"] in service.LOGGED or z["metric"] == "calendar_events" for z in lines)
    last = {z["metric"]: z["value"] for z in lines[lines.index([z for z in lines if z["metric"] == "calendar_events"][-1]):]}
    assert last == {"calendar_events": 5, "items_updated": 1, "items_deleted": 1, "items_marked": 1,
                    "tasks_events": 2, "tasks_updated": 1, "tasks_unchanged": 1, "tasks_marked": 1}
    def ends():
        return [z for z in w.lines() if z.get("step") == "reconcile_end"]
    count = len(ends())
    w.mock.user_edit(task(CMID + 1))
    result = calendar.round(w.snapshot())  # only the user changed something: one line
    assert result.metrics["tasks_kept_by_user"] == 1 and len(ends()) == count + 1
    assert not any(z.get("step") == "calendar_deletion_deferred" for z in w.lines())


def test_calendar_deletion_deferred_only_with_invalid_cc13(world):
    calendar = world.calendar()
    calendar.round(world.snapshot())
    (world.root / "state" / "events" / "course-1.json").write_text("{broken")
    world.set_tombstones(raw="{kaputt")
    calendar.round(world.snapshot())
    (line,) = [z for z in world.lines() if z.get("step") == "calendar_deletion_deferred"]
    assert (line["level"], line["comparison"], line["count"]) == ("warning", "invalid", 2)


def test_replaced_due_event_whose_successor_turns_unknown_keeps_the_task_and_the_tick_cci_r1(tasks_world):
    """Code review round 1, CCI-R1 with the regular writer: `panda:cm:<c>:submission` is replaced by a
    `panda:event:` successor (tombstone of the old ID, the task stays); then only the time of the successor becomes
    unknown. The task and the tick of the user stay (no D3 for tasks, D1t blocked by the remaining due event)."""
    from upb_sync_core.events.model import from_json
    from upb_sync_core.events.store import write
    from upb_sync_core.output.log import Log
    from upb_sync_core.secret.register import SecretRegister
    from upb_sync_core.storage.storage import Storage

    w = tasks_world
    register = SecretRegister()
    storage = Storage(w.root, register, Log.only_stderr(register, strict=True))
    data = w.root / "data/WS2026-27/Krypto/events.json"
    link = f"https://panda.uni-paderborn.de/mod/assign/view.php?id={CMID}"
    old = [e for e in w.inventories["course-72243"] if e["id"] != "panda:event:501"]
    cm = event_json(f"panda:cm:{CMID}:submission", "Fällig", day=20, type="submission", activity=CMID, url=link,
                    course=72243, subsources=["panda-html"])
    write(storage, register, "course-72243", data, from_json({"version": 2, "events": old + [cm]}))
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.mock.user_edit(task())
    successor = event_json("panda:event:999", "Fällig", day=20, type="submission", activity=CMID, url=link,
                           course=72243)
    write(storage, register, "course-72243", data, from_json({"version": 2, "events": old + [successor]}))
    assert f"panda:cm:{CMID}:submission" in json.loads((w.root / "state/event-tombstones.json").read_text())[
        "removed"]["course-72243"]
    calendar.round(w.snapshot())
    assert task() in w.mock.names(TASKS)
    unknown = event_json("panda:event:999", "Fällig", type="submission", activity=CMID, url=link, course=72243,
                         kind="unknown")
    write(storage, register, "course-72243", data, from_json({"version": 2, "events": old + [unknown]}))
    result = calendar.round(w.snapshot())
    assert result.metrics["tasks_deleted"] == 0 and task() in w.mock.names(TASKS)
    assert b"STATUS:COMPLETED" in w.mock.names(TASKS)[task()][1]  # the tick of the user stays


# CT4, CT5 (plan calendar-tweaks §3.2, §3.3; D341): markers, no semester, names per event and D1/D3 per name

GENERAL = "general-WS2026-27"
LECTURE_ID, SEMESTER_ID = "uni-web:WS2026-27:lecture-period", "uni-web:WS2026-27:semester"


def uni_web(event_id, type_, start, end):
    return {"id": event_id, "source": "uni-web", "subsources": ["uni-web"], "type": type_, "title": "Zeit",
            "time": {"kind": "date", "start": start, "end": end}, "binding": True, "attribution": "open",
            "fetched": "2026-11-01T00:00:00Z"}


def lecture(kind="date"):
    event = uni_web(LECTURE_ID, "lecture-period", "2026-10-12", "2027-02-05")
    if kind == "unknown":
        event["time"] = {"kind": "unknown", "raw_text": "irgendwann"}
    return event


def marker(part):
    return ical.marker_name(GENERAL, LECTURE_ID, part) + ".ics"


def test_semester_no_resource_lecture_period_two_markers_ct4(world):
    world.set_inventory(GENERAL, [uni_web(SEMESTER_ID, "semester", "2026-10-01", "2027-03-31"), lecture()])
    result = world.calendar().round(world.snapshot())
    assert set(world.mock.names()) == {own("course-72243", "panda:event:1"), own("course-72243", "panda:event:2"),
                                       marker("begin"), marker("end")}
    assert result.metrics["items_skipped"] == 0 and result.metrics["calendar_events"] == 4
    assert {world.service_state()["items"][marker(p)]["key"] for p in ("begin", "end")} == {GENERAL}
    world.defer(f"event:{GENERAL}:{LECTURE_ID}")
    world.calendar().round(world.snapshot())
    assert all(b"STATUS:CANCELLED\r\n" in world.mock.names()[marker(p)][1] for p in ("begin", "end"))


def test_old_resources_of_semester_and_lecture_period_deleted_d3_ct5(world):
    world.set_inventory(GENERAL, [uni_web(SEMESTER_ID, "semester", "2026-10-01", "2027-03-31"), lecture()])
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.mock.add_item(own(GENERAL, LECTURE_ID))  # the bar and the semester entry of a build before the package
    world.mock.add_item(own(GENERAL, SEMESTER_ID))
    start = len(world.mock.requests)
    result = calendar.round(world.snapshot())
    assert sorted((m, n) for m, n, _ in writes_since(world, start)) == sorted(
        [("DELETE", own(GENERAL, LECTURE_ID)), ("DELETE", own(GENERAL, SEMESTER_ID))])
    assert result.metrics["items_orphaned"] == 0


def test_tombstone_of_the_lecture_period_deletes_both_markers_d1_ct5(world):
    world.set_inventory(GENERAL, [lecture()])
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.set_inventory(GENERAL, [])
    world.set_tombstones({GENERAL: {LECTURE_ID: "lecture-period"}})
    start = len(world.mock.requests)
    calendar.round(world.snapshot())
    assert sorted((m, n) for m, n, _ in writes_since(world, start)) == sorted([("DELETE", marker("begin")),
                                                                                ("DELETE", marker("end"))])


def test_event_turns_unknown_releases_all_three_names_d3_ct5(world):
    world.set_inventory(GENERAL, [lecture()])
    calendar = world.calendar()
    calendar.round(world.snapshot())
    world.mock.add_item(own(GENERAL, LECTURE_ID))
    world.set_inventory(GENERAL, [lecture("unknown")])
    start = len(world.mock.requests)
    result = calendar.round(world.snapshot())
    assert sorted((m, n) for m, n, _ in writes_since(world, start)) == sorted(
        ("DELETE", n) for n in (own(GENERAL, LECTURE_ID), marker("begin"), marker("end")))
    assert result.metrics["items_skipped"] == 1


# CT6 (plan calendar-tweaks §3.3): the first round after the update writes only what changed in the comparison
# content. The fixture holds the bodies the service built before the package (base pkg/calendar-tweaks/start, made
# with .local/agents/scratch/calendar-tweaks/make_before_fixture.py); a seeding round puts them as that build would.

from pathlib import Path  # noqa: E402

from upb_sync_calendar_sync import reconcile  # noqa: E402

BEFORE = json.loads((Path(__file__).parent / "fixtures" / "before-calendar-tweaks.json").read_text(encoding="utf-8"))
TIMETABLE = "timetable-WS2026-27"


def _seeded(part):
    return {name: reconcile.Desired(v["key"], v["body"].encode(), ical.content_sha256(v["body"].encode()))
            for name, v in BEFORE[part].items()}


def before_world(tmp_path, monkeypatch):
    w = World(tmp_path)
    w.manifest = BEFORE["manifest"]
    for key, events in BEFORE["inventories"].items():
        w.set_inventory(key, events)
    w.defer(*BEFORE["deferred"])
    with monkeypatch.context() as patched:
        patched.setattr(service.Calendar, "_desired", lambda self, snap, now, metrics: (_seeded("calendar"), set()))
        patched.setattr(service.Calendar, "_tasks_desired", lambda self, found, snap, now, metrics: _seeded("tasks"))
        w.calendar().round(w.snapshot(), now=datetime(2026, 11, 4, 10, tzinfo=UTC))
    assert set(w.mock.names()) == set(BEFORE["calendar"]) and set(w.mock.names(TASKS)) == set(BEFORE["tasks"])
    return w


def writes_by_part(world, start):
    """(collection, method, name, form): form `update` (If-Match), `create` (If-None-Match) or `delete`."""
    found = set()
    for r in world.mock.requests[start:]:
        if r.method in ("PUT", "DELETE"):
            form = "delete" if r.method == "DELETE" else "update" if "if-match" in r.headers else "create"
            found.add((r.path.split("/")[2], r.method, r.path.rsplit("/", 1)[1], form))
    return found


def expected_transition():
    calendar = {("upb-sync", "PUT", own(k, i), "update") for k, i in [
        (TIMETABLE, "paul:session:abc"), (GENERAL, "rules:WS2026-27:lv-phase-2"),
        *(("course-72243", f"panda:event:{n}") for n in (500, 501, 600, 700))]}
    calendar |= {("upb-sync", "PUT", marker(p), "create") for p in ("begin", "end")}
    calendar |= {("upb-sync", "DELETE", own(GENERAL, i), "delete") for i in (SEMESTER_ID, LECTURE_ID)}
    task_list = {("upb-sync-tasks", "PUT", task_module.task_name(GENERAL, i) + ".ics", "create")  # step 4 (§4)
                 for i in ("rules:WS2026-27:lv-phase-2", "rules:WS2026-27:pruefung-phase-2")}
    task_list.add(("upb-sync-tasks", "PUT", task(3516727), "update"))  # step 5 (§6): the open task gets reminders
    return calendar | task_list  # the completed (3516728) and the marked task (3516729) stay without a request


def test_transition_writes_only_a_changed_comparison_content_ct6(tmp_path, monkeypatch):
    w = before_world(tmp_path, monkeypatch)
    unchanged = {own(GENERAL, "uni-web:WS2026-27:lecture-free-christmas"), own(GENERAL, "rules:WS2026-27:pruefung-phase-2"),
                 own(GENERAL, "rules:WS2026-27:lv-abmeldung"), own("course-72243", "panda:event:800")}
    assert unchanged <= set(BEFORE["calendar"])
    calendar = w.calendar()
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot(), now=NOW_CT6)
    found = writes_by_part(w, start)
    snap = w.snapshot()
    derived = task_module.derive(snap.inventories, snap.names, snap.finished, snap.marked)
    reviews = {("upb-sync-tasks", "PUT", task_module.task_name(*k) + ".ics", "create")  # plan env-options §A
               for k, t in derived.items() if t.module == task_module.REVIEW}
    assert len(reviews) == 1
    assert found == expected_transition() | reviews
    assert not {name for _, _, name, _ in found} & unchanged
    assert result.status == "complete" and result.metrics["items_failed"] == 0
    start = len(w.mock.requests)
    calendar.round(w.snapshot(), now=NOW_CT6)
    assert writes_by_part(w, start) == set()
    w.close()


NOW_CT6 = datetime(2026, 11, 5, 10, tzinfo=UTC)


# CT8 (plan calendar-tweaks §4.3; D348): registration tasks are created and deleted like the calendar decides

PHASE_ID = "rules:WS2026-27:lv-phase-2"


def rule(event_id=PHASE_ID, type_="registration", kind="time-point"):
    time = {"kind": "time-point", "start": "2026-11-02T08:00:00+01:00", "end": "2026-11-30T23:59:00+01:00"}
    if kind == "unknown":
        time = {"kind": "unknown", "raw_text": "irgendwann"}
    return {"id": event_id, "source": "rules", "subsources": ["rules"], "type": type_, "title": "Anmeldung",
            "time": time, "binding": False, "attribution": "open", "fetched": "2026-11-01T00:00:00Z",
            "scope": "general"}


def phase_task(event_id=PHASE_ID, key=GENERAL):
    return task_module.task_name(key, event_id) + ".ics"


@pytest.fixture
def phase_world(tasks_world):
    tasks_world.set_inventory(GENERAL, [rule(), rule("rules:WS2026-27:lv-abmeldung", "deregistration")])
    return tasks_world


def test_registration_gives_a_task_deregistration_none_ct8(phase_world):
    w = phase_world
    result = w.calendar().round(w.snapshot())
    assert set(w.mock.names(TASKS)) == {task(), task(CMID + 1), phase_task()}
    assert result.metrics["tasks_created"] == 3
    body = w.mock.names(TASKS)[phase_task()][1]
    assert b"STATUS:NEEDS-ACTION\r\n" in body and b"Art: Anmeldung" in body and b"CATEGORIES:Allgemein\r\n" in body
    assert own(GENERAL, PHASE_ID) in w.mock.names()  # the bar stays in the calendar as well


@pytest.mark.parametrize("change", ["tombstone", "retired", "unknown"])
def test_registration_task_deleted_by_tombstone_retired_store_or_without_task_ct8(phase_world, change):
    w = phase_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    if change == "tombstone":
        w.set_inventory(GENERAL, [rule("rules:WS2026-27:lv-abmeldung", "deregistration")])
        w.set_tombstones({GENERAL: {PHASE_ID: "registration"}})
    elif change == "retired":
        w.remove_inventory(GENERAL)
        w.retired = {GENERAL: "2026-11-05T11:00:00Z"}
        w.write_state()
    else:
        w.set_inventory(GENERAL, [rule(kind="unknown"), rule("rules:WS2026-27:lv-abmeldung", "deregistration")])
    start = len(w.mock.requests)
    calendar.round(w.snapshot())
    assert ("tasks", "DELETE", phase_task()) in {(c.split("-")[-1], m, n) for c, m, n, _ in writes_by_part(w, start)}
    assert phase_task() not in w.mock.names(TASKS) and {task(), task(CMID + 1)} <= set(w.mock.names(TASKS))


def test_registration_task_stays_without_tombstone_ct8(phase_world):
    w = phase_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.set_inventory(GENERAL, [])
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot())
    assert writes_by_part(w, start) == set() and result.metrics["tasks_orphaned"] == 1
    assert phase_task() in w.mock.names(TASKS)


def test_invalid_store_neither_put_nor_delete_for_its_tasks_ct8(phase_world):
    w = phase_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    (w.root / "state" / "events" / f"{GENERAL}.json").write_text("{", encoding="utf-8")
    w.set_inventory("general-SS2027", [rule("rules:SS2027:lv-phase-1")])
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot())
    found = writes_by_part(w, start)
    assert {(c, m, n) for c, m, n, _ in found} == {("upb-sync", "PUT", own("general-SS2027", "rules:SS2027:lv-phase-1")),
                                                    ("upb-sync-tasks", "PUT",
                                                     phase_task("rules:SS2027:lv-phase-1", "general-SS2027"))}
    assert result.status == "incomplete" and phase_task() in w.mock.names(TASKS)


def test_invalid_tombstone_file_only_d1_waits_for_tasks_ct8(phase_world):
    w = phase_world
    calendar = w.calendar()
    w.set_inventory("general-SS2027", [rule("rules:SS2027:lv-phase-1")])
    calendar.round(w.snapshot())
    w.set_inventory(GENERAL, [rule("rules:WS2026-27:lv-abmeldung", "deregistration")])  # lv-phase-2 removed
    w.set_inventory("general-SS2027", [rule("rules:SS2027:lv-phase-1", kind="unknown"), rule("rules:SS2027:lv-phase-2")])
    w.set_inventory("general-SS2028", [])
    w.set_tombstones(raw="{")
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot())
    found = {(c, m, n) for c, m, n, _ in writes_by_part(w, start) if c == "upb-sync-tasks"}
    assert found == {("upb-sync-tasks", "DELETE", phase_task("rules:SS2027:lv-phase-1", "general-SS2027")),  # D3
                     ("upb-sync-tasks", "PUT", phase_task("rules:SS2027:lv-phase-2", "general-SS2027"))}
    assert phase_task() in w.mock.names(TASKS) and result.status == "incomplete"


def test_marked_registration_task_cancelled_ct8(phase_world):
    w = phase_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    for deferral in (f"event:{GENERAL}:{PHASE_ID}", "semester:WS2026-27"):
        w.defer(deferral)
        calendar.round(w.snapshot())
        assert b"STATUS:CANCELLED\r\n" in w.mock.names(TASKS)[phase_task()][1], deferral
        w.defer()
        calendar.round(w.snapshot())
        assert b"STATUS:NEEDS-ACTION\r\n" in w.mock.names(TASKS)[phase_task()][1], deferral


# CT11, CT12 (plan calendar-tweaks §6.3; D345, D347): a passing reminder sends nothing; the user's reminders stay
# until our content changes

def task_puts(world, start):
    return [r for r in world.mock.requests[start:] if r.method == "PUT" and "/upb-sync-tasks/" in r.path]


def test_passing_reminders_change_neither_digest_nor_calendar_ct11(tasks_world):
    w = tasks_world  # F 20.11. 09:00Z, the one reminder (one day before) 19.11. 09:00Z
    calendar = w.calendar()
    first = datetime(2026, 11, 5, 10, tzinfo=UTC)
    calendar.round(w.snapshot(), now=first)
    body = w.mock.names(TASKS)[task()][1]
    assert body.count(b"BEGIN:VALARM") == 1 and b"TRIGGER;VALUE=DATE-TIME:20261119T090000Z\r\n" in body
    snap = w.snapshot()
    later = [datetime(2026, 11, d, 10, tzinfo=UTC) for d in (20, 21, 22)]  # the reminder has passed
    assert {calendar.digest(snap, now) for now in [first, *later]} == {calendar.digest(snap, first)}
    start = len(w.mock.requests)
    for now in later:
        calendar.round(w.snapshot(), now=now)
    assert writes_since(w, start) == []
    events = w.inventories["course-72243"]
    events[2]["time"]["start"] = "2026-11-22T10:00:00+01:00"  # F 22.11. 09:00Z; its reminder 21.11. has passed, too
    w.set_inventory("course-72243", events)
    start = len(w.mock.requests)
    calendar.round(w.snapshot(), now=later[-1])
    (put,) = task_puts(w, start)
    assert put.path.endswith(task()) and b"VALARM" not in put.body


def test_user_changed_reminder_kept_then_overwritten_with_ours_ct12(tasks_world):
    w = tasks_world
    calendar = w.calendar()
    now = datetime(2026, 11, 5, 10, tzinfo=UTC)
    calendar.round(w.snapshot(), now=now)
    path = "/upb-sync/upb-sync-tasks/" + task()
    snoozed = w.mock.items[path][1].replace(b"20261119T090000Z", b"20261120T090000Z")
    w.mock.items[path] = ('"snoozed"', snoozed)
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot(), now=now)
    assert writes_since(w, start) == [] and result.metrics["tasks_kept_by_user"] == 1
    events = w.inventories["course-72243"]
    events[2]["title"] = "Fällig neu"
    w.set_inventory("course-72243", events)
    start = len(w.mock.requests)
    calendar.round(w.snapshot(), now=now)
    (put,) = task_puts(w, start)
    assert put.headers.get("if-match") == '"snoozed"'
    assert b"TRIGGER;VALUE=DATE-TIME:20261119T090000Z\r\n" in put.body and b"20261120T090000Z" not in put.body
