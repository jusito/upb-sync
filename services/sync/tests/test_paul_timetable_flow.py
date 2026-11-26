"""Plan paul-timetable-fallback (TTF-R4): PAUL sessions across the ICS export and the month view, end to end with
the deletion phase (spec §5.6) and the calendar service: switching keeps IDs, a cancellation ("Termin entfällt") is
only a location change, a mass loss is deferred and marked, then confirmed by the next complete run and removed with
tombstones."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from test_deletion_kills import _calendar
from test_deletion_run import NOW, World
from upb_sync import deletion
from upb_sync.deletion import Readings
from upb_sync.sources.paul import MonthSessions, PaulRaw, prepare_paul, write_paul
from upb_sync.sources.paul_ics import SessionRaw
from upb_sync_calendar_sync import ical
from upb_sync_core.events import ids
from upb_sync_core.run import exit_code
from upb_sync_core.storage import state as status

PREPARED = datetime(2026, 10, 28, 10, tzinfo=UTC)
KEY = "timetable-WS2026-27"
AREA = "paul:sessions:2026-11"  # the test storage has no deadline rules: area `rules` ends incomplete (exit 1)
FOUR = [(f"Veranstaltung {n}", datetime(2026, 11, 2 + n, 10), datetime(2026, 11, 2 + n, 12), "A 1 101") for n in range(4)]


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    w.save()
    yield w
    w.log.close()


def _ics(events):
    lines = ["BEGIN:VCALENDAR", "BEGIN:VTIMEZONE", "TZID:CampusNetZeit",
             "BEGIN:STANDARD", "DTSTART:16011028T030000", "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10",
             "TZOFFSETFROM:+0200", "TZOFFSETTO:+0100", "END:STANDARD",
             "BEGIN:DAYLIGHT", "DTSTART:16010325T020000", "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=3",
             "TZOFFSETFROM:+0100", "TZOFFSETTO:+0200", "END:DAYLIGHT", "END:VTIMEZONE"]
    for n, (t, b, f, o) in enumerate(events):
        lines += ["BEGIN:VEVENT", f"UID:{999000000000700 + n}", f"SUMMARY:{t}",
                  b.strftime("DTSTART;TZID=CampusNetZeit:%Y%m%dT%H%M%S"), f.strftime("DTEND;TZID=CampusNetZeit:%Y%m%dT%H%M%S"),
                  f"LOCATION:{o}", "END:VEVENT"]
    return ("\r\n".join([*lines, "END:VCALENDAR", ""])).encode("utf-16-le")


def _view(events):
    return MonthSessions(tuple(SessionRaw(None, t, b, f, o) for t, b, f, o in events))


def _run(world, payload):
    """One full run of the PAUL source part as `PaulSource.sync` does it, then the deletion phase and the run record."""
    u = SimpleNamespace(storage=world.storage, register=world.register, log=world.log)
    plan = prepare_paul(u, PaulRaw({}, {(2026, 11): payload}), now=PREPARED)
    state = status.load(world.storage)
    areas = write_paul(u, plan, state, complete=plan.complete, delete=frozenset())
    status.save(world.storage, state)
    source = SimpleNamespace(name="paul", readings={}, events_plan=plan, listing=None)
    areas = deletion.run(world.storage, world.log, list(areas), Readings.of([source]), "full", now=NOW)
    code = exit_code(areas)
    status.record_run(world.storage, exit_code=code, scope="full")
    return code, {a.name: a for a in areas}


def _name(event):
    t, b, *_ = event
    return ical.item_name(KEY, ids.paul_session_key(b, t)) + ".ics"


def _sessions(world):
    data = json.loads((world.root / "data/WS2026-27/general/timetable.json").read_text())
    return {e["id"]: e for e in data["events"]}


def test_switch_cancellation_deferral_confirmation_tombstones(world):
    mock, round_, lines, log = _calendar(world.root)
    try:
        _run(world, _ics(FOUR))  # first run: baseline only (D286)
        round_()
        assert {n for n in mock.names("upb-sync/")} >= {_name(e) for e in FOUR}
        first = _sessions(world)

        cancelled = [*FOUR[:3], (*FOUR[3][:3], "Termin entfällt")]
        code, areas = _run(world, _view(cancelled))  # month view, one session cancelled: same IDs, only the location
        assert areas[AREA].status == "complete" and set(_sessions(world)) == set(first)
        assert _sessions(world)[ids.paul_session_key(FOUR[3][1], FOUR[3][0])]["location"] == "Termin entfällt"
        start = len(mock.requests)
        round_()
        writes = [r for r in mock.requests[start:] if r.method in ("PUT", "DELETE")]
        assert [(r.method, r.path.rsplit("/", 1)[1]) for r in writes if r.path.rsplit("/", 1)[1] == _name(FOUR[3])] == [("PUT", _name(FOUR[3]))]
        assert not any(r.method == "DELETE" for r in writes if "/upb-sync-tasks/" not in r.path)
        assert not any(b"STATUS:CANCELLED" in r.body for r in writes)
        # plan env-options §A: the week of that course has no session left that counts, its review task goes
        assert [r.method for r in writes if "/upb-sync-tasks/" in r.path] == ["DELETE"]

        code, areas = _run(world, _ics(FOUR[:1]))  # back to ICS, 3 of 4 gone: rule M defers them, nothing deleted
        assert areas[f"events:{KEY}"].status == "deferred" and areas[f"events:{KEY}"].error == "deletion_deferred"
        assert len(_sessions(world)) == 4
        start = len(mock.requests)
        round_()
        writes = [r for r in mock.requests[start:] if r.method in ("PUT", "DELETE")]
        marked = {r.path.rsplit("/", 1)[1] for r in writes if r.method == "PUT" and b"STATUS:CANCELLED" in r.body}
        assert marked == {_name(e) for e in FOUR[1:]} and not any(r.method == "DELETE" for r in writes)

        code, areas = _run(world, _view(FOUR[:1]))  # the next complete run confirms on its own and removes them
        assert areas[AREA].status == "complete"
        assert set(_sessions(world)) == {ids.paul_session_key(FOUR[0][1], FOUR[0][0])}
        removed = json.loads((world.root / "state/event-tombstones.json").read_text())["removed"][KEY]
        assert set(removed) == {ids.paul_session_key(b, t) for t, b, *_ in FOUR[1:]}
        start = len(mock.requests)
        round_()
        deletes = [r for r in mock.requests[start:] if r.method == "DELETE"]
        assert {r.path.rsplit("/", 1)[1] for r in deletes if "/upb-sync-tasks/" not in r.path} == {_name(e) for e in FOUR[1:]}
        assert len([r for r in deletes if "/upb-sync-tasks/" in r.path]) == 2  # the review tasks of FOUR[1], FOUR[2]
    finally:
        log.close()


def test_one_lost_session_is_deleted_at_once(world):
    _run(world, _ics(FOUR))
    _run(world, _ics(FOUR))
    _, _ = _run(world, _view(FOUR[1:]))
    assert _[AREA].status == "complete" and len(_sessions(world)) == 3
    removed = json.loads((world.root / "state/event-tombstones.json").read_text())["removed"][KEY]
    assert set(removed) == {ids.paul_session_key(FOUR[0][1], FOUR[0][0])}
