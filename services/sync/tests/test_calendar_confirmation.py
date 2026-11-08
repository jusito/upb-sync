"""CC6, CC7, CC14 (plan calendar-confirmation §4.3, §8; D310, D311, D326, D327): the sync and the calendar service end
to end.

The sync part is the real one from the write of the PANDA events on: `prepare_panda`, `write_panda`, the deletion
phase and `record_run`, as `PandaSource.sync` and the CLI do it; the source input is the raw month view and ICS
(the request layer is covered by the source tests). The calendar service runs against the CalDAV mock.
"""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from test_deletion_kills import _calendar
from test_deletion_run import EVENTS_NOW, NOW, World, moodle_event
from upb_sync import deletion
from upb_sync.deletion import Readings
from upb_sync_core.events import tombstones
from upb_sync_core.events.panda import PandaDestinations, PandaEventsRaw, prepare_panda, write_panda
from upb_sync_core.events.store import read as read_store
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import Area, AreaStatus, exit_code
from upb_sync_core.storage import state as status
from upb_sync_calendar_sync import ical, tasks

A, B = 980002, 980001
SHORT = "L.999.00001.WS2627"


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    w.save()
    yield w
    w.log.close()


def _raw(month=(), ics=(), *, months=True):
    """Month view events (id, course) in October; ICS events (id) in November with the category of course B."""
    found = [moodle_event(i, course, datetime(2026, 10, 5 + i % 20, 10, tzinfo=UTC)) for i, course in month]
    lines = ["BEGIN:VCALENDAR"]
    for i in ics:
        start = EVENTS_NOW + timedelta(days=10 + i % 20)
        lines += ["BEGIN:VEVENT", f"UID:{i}@panda.uni-paderborn.de", "SUMMARY:Termin",
                  start.strftime("DTSTART:%Y%m%dT%H%M%SZ"), f"CATEGORIES:{SHORT}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    view = {(2026, 10): {"weeks": [{"days": [{"events": found}]}]}} if months else None
    return PandaEventsRaw("\n".join(lines).encode(), EVENTS_NOW, view, EVENTS_NOW, ())


def _run(world, raw, *, skipped=False):
    """One full run: the source writes the events, the deletion phase decides, the run is recorded. `skipped`: an
    unknown activity page in course A (D234) makes the run end with exit 1."""
    u = SimpleNamespace(storage=world.storage, register=world.register, log=world.log)
    targets = PandaDestinations({c: world.root / f"data/WS2026-27/K{c}" for c in (A, B)}, {SHORT: B})
    plan = prepare_panda(u, raw, targets, now=EVENTS_NOW)
    state = status.load(world.storage)
    areas = write_panda(u, plan, state, complete=plan.complete, delete=frozenset())
    status.save(world.storage, state)
    if skipped:
        areas = [*areas, Area(f"panda:course:{A}", AreaStatus.INCOMPLETE, ErrorCode.PAGE_UNRECOGNIZED)]
    source = SimpleNamespace(name="panda", readings={}, events_plan=plan, listing=None)
    areas = deletion.run(world.storage, world.log, list(areas), Readings.of([source]), "full", now=NOW)
    code = exit_code(areas)
    status.record_run(world.storage, exit_code=code, scope="full")
    return code


def _names(mock, segment="upb-sync/"):
    return set(mock.names(segment))


def _event(key, n):
    return ical.item_name(key, f"panda:event:{n}") + ".ics"


def _task(key, n):
    return tasks.task_name(key, 9900000 + n % 1000) + ".ics"


B_IDS = list(range(9000001, 9000011))
A_IDS = list(range(9000101, 9000104))


def _scenario_3(world):
    mock, round_, lines, log = _calendar(world.root)
    month = [(i, B) for i in B_IDS] + [(i, A) for i in A_IDS]
    assert _run(world, _raw(month), skipped=True) == 1  # baselines; A has an unknown activity page
    round_()
    assert len(_names(mock)) == 13 and len(_names(mock, "upb-sync-tasks/")) == 13
    kept = [(i, B) for i in B_IDS[:4]] + [(i, A) for i in A_IDS]
    assert _run(world, _raw(kept), skipped=True) == 1  # B loses 6 of 10: the sync defers them (mass rule)
    start = len(mock.requests)
    round_()
    writes = [r for r in mock.requests[start:] if r.method in ("PUT", "DELETE")]
    assert [r.method for r in writes] == ["PUT"] * 12  # 6 events and their 6 tasks marked, nothing deleted
    assert all(b"STATUS:CANCELLED" in r.body for r in writes)
    return mock, round_, lines, log, kept


def test_scenario_3_marks_then_deletes_although_every_run_ends_with_exit_1_cc14(world):
    mock, round_, lines, log, kept = _scenario_3(world)
    try:
        before_a = {n: mock.names()[n] for n in (_event(f"course-{A}", i) for i in A_IDS)}
        assert _run(world, _raw(kept), skipped=True) == 1  # confirmed: removed with tombstones
        runs = json.loads((world.root / "state/state.json").read_text())["runs"]
        assert {r["exit_code"] for r in runs} == {1}
        start = len(mock.requests)
        round_()
        deleted = {r.path.rsplit("/", 1)[1] for r in mock.requests[start:] if r.method == "DELETE"}
        gone = B_IDS[4:]
        assert deleted == {_event(f"course-{B}", i) for i in gone} | {_task(f"course-{B}", i) for i in gone}
        assert {n: mock.names()[n] for n in before_a} == before_a  # A unchanged
        assert not any(r.method == "PUT" for r in mock.requests[start:])
    finally:
        log.close()


def test_scenario_3_events_back_unmarked_nothing_deleted_cc14(world):
    mock, round_, lines, log, kept = _scenario_3(world)
    try:
        month = [(i, B) for i in B_IDS] + [(i, A) for i in A_IDS]
        assert _run(world, _raw(month), skipped=True) == 1  # the events come back: the sync drops the deferral
        start = len(mock.requests)
        round_()
        writes = [r for r in mock.requests[start:] if r.method in ("PUT", "DELETE")]
        assert [r.method for r in writes] == ["PUT"] * 12 and not any(b"CANCEL" in r.body for r in writes)
        assert len(_names(mock)) == 13 and len(_names(mock, "upb-sync-tasks/")) == 13
    finally:
        log.close()


def test_lasting_missing_month_view_deletes_what_ics_covers_and_the_sync_removes_cc7(world):
    """The month view fails in every run: an event the ICS covers and the sync removes goes in the calendar, too;
    an event of the month view only stays in both."""
    mock, round_, lines, log = _calendar(world.root)
    try:
        ics = list(range(9000201, 9000211))
        assert _run(world, _raw([(9000301, B)], ics)) == 0  # baselines
        round_()
        month_only = _event(f"course-{B}", 9000301)
        assert month_only in _names(mock) and all(_event(f"course-{B}", i) in _names(mock) for i in ics)
        for _ in range(3):  # the month view fails from now on; one ICS event vanished
            _run(world, _raw(ics=ics[:-1], months=False))
            round_()
        store = _store_ids(world, f"course-{B}")
        assert f"panda:event:{ics[-1]}" not in store and "panda:event:9000301" in store
        assert _event(f"course-{B}", ics[-1]) not in _names(mock)
        assert month_only in _names(mock) and all(_event(f"course-{B}", i) in _names(mock) for i in ics[:-1])
    finally:
        log.close()


def _store_ids(world, key):
    return {e.id for e in read_store(world.storage, key, world.root / "data/x/events.json").events}


def test_partly_rebuilt_store_keeps_its_future_event_and_old_tombstones_never_survive_cc6(world):
    """Store A (here B) lost and rebuilt by a pilot without the month view: its future event X stays over further
    full runs; an old tombstone of X from before the loss is dropped by the rebuild (CCS-R1, CCS-R5)."""
    mock, round_, lines, log = _calendar(world.root)
    try:
        ics = list(range(9000201, 9000206))
        x = 9000301
        _run(world, _raw([(x, B), (9000302, B)], ics))  # baselines
        round_()
        book = world.root / "state" / tombstones.FILE
        book.write_text(json.dumps({"version": 1, "removed": {f"course-{B}": {f"panda:event:{x}": {
            "at": "2026-11-06T10:00:00Z", "activity": 9900000 + x % 1000, "type": "submission"}}}}))
        (world.root / f"state/events/course-{B}.json").unlink()
        (world.root / f"data/WS2026-27/K{B}/events.json").unlink()
        u = SimpleNamespace(storage=world.storage, register=world.register, log=world.log)
        targets = PandaDestinations({c: world.root / f"data/WS2026-27/K{c}" for c in (A, B)}, {SHORT: B})
        plan = prepare_panda(u, _raw(ics=ics, months=False), targets, now=EVENTS_NOW)  # a pilot: no deletion phase
        state = status.load(world.storage)
        write_panda(u, plan, state, complete=plan.complete, delete=frozenset())
        status.save(world.storage, state)
        assert f"course-{B}" not in json.loads(book.read_text())["removed"]
        before = len(mock.requests)
        round_()
        for _ in range(2):
            _run(world, _raw(ics=ics, months=False))
            round_()
        assert not any(r.method == "DELETE" for r in mock.requests[before:])
        assert _event(f"course-{B}", x) in _names(mock) and _task(f"course-{B}", x) in _names(mock, "upb-sync-tasks/")
    finally:
        log.close()
