"""EO-A (plan env-options §A; D586–D589): one review task per PAUL course and ISO week with a session that is not
cancelled; stable content, no reminders, switch `CALENDAR_REVIEW_TASKS`."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from calendar_fixtures import World, event_json
from upb_sync_core import env_checks
from upb_sync_core.events import ids
from upb_sync_core.events.model import Attribution, Caveat, Event, EventType, Source, Subsource, TimePoint
from upb_sync_core.events.times import BERLIN
from upb_sync_core.secret.register import SecretRegister
from upb_sync_calendar_sync import ical, service, tasks

NOW = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)
KEY = "timetable-WS2026-27"
FETCHED = datetime(2026, 11, 1, tzinfo=UTC)
NAMES = ical.Names(courses={}, activities={})
CANCELED = "Termin entfällt"
TASKS = "upb-sync-tasks/"


def session(day, hour=10, title="Kryptographie", *, month=11, year=2026, location="E2.122", minutes=90, **kw):
    begin = datetime(year, month, day, hour, 0, tzinfo=BERLIN)
    finish = begin + timedelta(minutes=minutes)
    values = dict(id=ids.paul_session_key(begin, title), source=Source.PAUL, subsources=frozenset({Subsource.PAUL_ICS}),
                  type=EventType.COURSE_EVENT, title=title, time=TimePoint(begin, finish), binding=True,
                  attribution=Attribution.OPEN, fetched=FETCHED, location=location)
    values.update(kw)
    return Event(**values)


def derive(events, key=KEY, marked=frozenset()):
    return {k: t for k, t in tasks.derive({key: tuple(events)}, NAMES, {}, marked).items() if t.module == "review"}


def vtodo(task, now=NOW):
    text = tasks.body(task, NAMES, SecretRegister(), now).decode()
    found = text.replace("\r\n ", "").split("\r\n")[:-1]
    result = {}
    for line in found[found.index("BEGIN:VTODO") + 1:found.index("END:VTODO")]:
        name, _, value = line.partition(":")
        result.setdefault(name, value)
    return result, text


def test_one_task_per_course_and_iso_week_a1():
    found = derive([session(16), session(18), session(17, title="Netze"), session(23)])
    assert sorted(t.name for t in found.values()) == ["Nacharbeiten: Kryptographie (KW 47)",
                                                      "Nacharbeiten: Kryptographie (KW 48)",
                                                      "Nacharbeiten: Netze (KW 47)"]
    assert all(key == KEY and t.module == "review" and not t.marked and t.completed is None
               for (key, _), t in found.items())
    assert len({tasks.task_name(*k) for k in found}) == 3


def test_cancelled_sessions_do_not_count_a2():
    assert derive([session(16, location=CANCELED)]) == {}
    only_one = derive([session(16, location=CANCELED), session(18)])
    assert [t.name for t in only_one.values()] == ["Nacharbeiten: Kryptographie (KW 47)"]
    assert len(derive([session(16, location=None)])) == 1


def test_only_paul_ics_sessions_of_timetable_stores_a3():
    exam = session(16, subsources=frozenset({Subsource.PAUL_EXAMS}), type=EventType.EXAM)
    panda = replace(session(16), source=Source.PANDA, subsources=frozenset({Subsource.PANDA_ICS}), id="panda:event:1")
    other_type = session(17, type=EventType.OTHER)
    assert derive([exam, panda, other_type]) == {}
    assert derive([session(16)], key="general-WS2026-27") == {}
    assert derive([session(16)], key="course-72243") == {}


def test_week_is_the_iso_week_in_berlin_a4():
    late_sunday = session(22, hour=23, minutes=30)  # 22:30 UTC, still Sunday: KW 47
    early_monday = session(23, hour=0, minutes=30)  # 23:30 UTC on Sunday, Monday in Berlin: KW 48
    assert sorted(t.name for t in derive([late_sunday, early_monday]).values()) == [
        "Nacharbeiten: Kryptographie (KW 47)", "Nacharbeiten: Kryptographie (KW 48)"]
    year_end = derive([session(31, month=12), session(1, month=1, year=2027)])  # both in KW 53 of 2026
    assert [t.name for t in year_end.values()] == ["Nacharbeiten: Kryptographie (KW 53)"]
    (task,) = year_end.values()
    assert (task.start.time.start.isoformat(), task.due.time.start.isoformat()) == ("2026-12-28", "2027-01-03")


def test_form_all_day_monday_to_sunday_without_reminder_a5():
    (task,) = derive([session(18)]).values()
    values, text = vtodo(task)
    assert values["DTSTART;VALUE=DATE"] == "20261116" and values["DUE;VALUE=DATE"] == "20261122"
    assert values["SUMMARY"] == "Nacharbeiten: Kryptographie (KW 47)" and values["STATUS"] == "NEEDS-ACTION"
    assert values["CATEGORIES"] == "Stundenplan" and "URL" not in values and "LOCATION" not in values
    assert values["DESCRIPTION"] == ("Art: Nacharbeiten\\nKurs: Kryptographie\\nWoche: KW 47 (16.11.–22.11.2026)\\n"
                                     "Quelle: PAUL")
    assert "VALARM" not in text and "COMPLETED" not in text
    assert tasks.alarms(task) == []


def test_content_is_stable_against_room_time_and_clock_a6():
    (first,) = derive([session(18, hour=10)]).values()
    (moved,) = derive([session(19, hour=14, location="Neuer Raum"), session(16, location=CANCELED)]).values()
    assert tasks.task_name(KEY, first.cmid) == tasks.task_name(KEY, moved.cmid)
    register = SecretRegister()
    before = tasks.item(first, NAMES, register, datetime(2026, 11, 10, 9, tzinfo=UTC))  # before the Monday
    after = tasks.item(moved, NAMES, register, datetime(2026, 11, 22, 9, tzinfo=UTC))  # inside the week
    assert before.name == after.name and before.sha256 == after.sha256
    assert b"[ab " not in before.body  # no prefix of option B


def test_caveats_and_secrets_stay_out_a7():
    (task,) = derive([session(18, caveats=frozenset({Caveat.ID_PROVISIONAL}))]).values()
    assert "Vorbehalt" not in vtodo(task)[0]["DESCRIPTION"]


def test_review_tasks_are_no_started_tasks_for_the_digest_a8():
    found = tasks.derive({KEY: (session(18),)}, NAMES, {}, frozenset())
    assert tasks.started(found, NOW) == []


# the service

def timetable_json(day, hour=10, title="Kryptographie", location="E2.122", month=11):
    begin = datetime(2026, month, day, hour, tzinfo=BERLIN)
    return event_json(ids.paul_session_key(begin, title), title, day=day, hour=hour, source="paul",
                      subsources=["paul-ics"], type="course-event", location=location, attribution="open")


@pytest.fixture
def review_world(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "utc_now", lambda: datetime(2026, 11, 20, 9, tzinfo=UTC))
    w = World(tmp_path)
    w.set_inventory(KEY, [timetable_json(16), timetable_json(18), timetable_json(23)])
    yield w
    w.close()


def review_names(w):
    """Task name (`Nacharbeiten: … (KW n)`) → resource name in the task list."""
    snap = w.snapshot()
    found = tasks.derive(snap.inventories, snap.names, {}, frozenset())
    return {t.name: tasks.task_name(*k) + ".ics" for k, t in found.items() if t.module == "review"}


def test_service_creates_the_review_tasks_in_the_task_list_a9(review_world):
    w = review_world
    result = w.calendar().round(w.snapshot())
    names = set(review_names(w).values())
    assert len(names) == 2 and set(w.mock.names(TASKS)) == names
    assert result.metrics["tasks_created"] == 2 and result.metrics["items_created"] == 3


def test_switch_off_creates_none_and_removes_the_remembered_ones_a10(review_world):
    w = review_world
    off = w.calendar(options={"review_tasks": False})
    off.round(w.snapshot())
    assert w.mock.names(TASKS) == {}
    w.calendar().round(w.snapshot())
    assert len(w.mock.names(TASKS)) == 2
    result = w.calendar(options={"review_tasks": False}).round(w.snapshot())  # off again: removed at the next round
    assert w.mock.names(TASKS) == {} and result.metrics["tasks_deleted"] == 2
    assert len(w.mock.names()) == 3  # the events stay


def test_checked_off_task_is_kept_and_not_reset_by_a_room_change_a11(review_world):
    w = review_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    name_47 = review_names(w)["Nacharbeiten: Kryptographie (KW 47)"]
    w.mock.user_edit(name_47)
    w.set_inventory(KEY, [timetable_json(16, location="Neuer Raum"), timetable_json(18, hour=14), timetable_json(23)])
    start = len(w.mock.requests)
    result = calendar.round(w.snapshot())
    assert not [r for r in w.mock.requests[start:] if r.method == "PUT" and "/upb-sync-tasks/" in r.path]
    assert result.metrics["tasks_kept_by_user"] == 1 and b"STATUS:COMPLETED" in w.mock.names(TASKS)[name_47][1]


def test_week_without_a_session_left_is_removed_a12(review_world):
    w = review_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.set_inventory(KEY, [timetable_json(16, location="Termin entfällt"), timetable_json(18, location="Termin entfällt"),
                          timetable_json(23)])  # KW 47 only cancelled sessions now
    result = calendar.round(w.snapshot())
    assert len(w.mock.names(TASKS)) == 1 and result.metrics["tasks_deleted"] == 1


def test_missing_timetable_store_deletes_no_task_a13(review_world):
    w = review_world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.remove_inventory(KEY)
    result = calendar.round(w.snapshot())
    assert len(w.mock.names(TASKS)) == 2 and result.metrics["tasks_deleted"] == 0
