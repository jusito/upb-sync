"""EO-B to EO-E (plan env-options §B to §E; D586–D592): the switches of the calendar service in a round.

The store stays complete, a switch only decides what the calendar and the task list show; switching off removes the
entries at the next round (D8 would keep them otherwise), switching on again creates them again."""

from datetime import UTC, datetime

import pytest

from calendar_fixtures import World, event_json
from upb_sync_core.events import ids
from upb_sync_core.events.times import BERLIN
from upb_sync_calendar_sync import ical, service

TASKS = "upb-sync-tasks/"
TIMETABLE = "timetable-WS2026-27"
COURSE = "course-72243"
NOW = datetime(2026, 11, 5, 10, tzinfo=UTC)


def link(cmid, module="assign"):
    return f"https://panda.uni-paderborn.de/mod/{module}/view.php?id={cmid}"


def session_json(day=16):
    begin = datetime(2026, 11, day, 10, tzinfo=BERLIN)
    return event_json(ids.paul_session_key(begin, "Kryptographie"), "Kryptographie", day=day, source="paul",
                      subsources=["paul-ics"], type="course-event", location="E2.122", attribution="open")


def panda(n, type_, cmid, title, day, hour=23, module="assign"):
    return event_json(f"panda:event:{n}", title, day=day, hour=hour, type=type_, activity=cmid, course=72243,
                      url=link(cmid, module))


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    w = World(tmp_path)
    w.set_inventory(TIMETABLE, [session_json(16), session_json(18)])
    w.set_inventory(COURSE, [
        event_json("panda:event:1", "Vorlesung", day=3, type="other", course=72243),  # no deadline of an activity
        panda(2, "opens", 11, "Blatt 1 öffnet", 2, 8), panda(3, "submission", 11, "Blatt 1 fällig", 20),
        panda(4, "cutoff", 11, "Blatt 1 Stichtag", 22),
        panda(5, "opens", 12, "Test öffnet", 2, 8, "quiz"), panda(6, "closes", 12, "Test schließt", 21, 12, "quiz"),
        panda(7, "start", 13, "Zoom startet", 9, 14, "zoom"),
        panda(8, "grading-opens", 14, "Bewertung öffnet", 23, 8, "workshop"),
        panda(9, "grading-closes", 14, "Bewertung schließt", 28, 8, "workshop"),
    ])
    w.set_inventory("general-WS2026-27", [
        event_json("rules:WS2026-27:lv-phase-1", "LV-Anmeldung", day=20, type="registration", source="rules",
                   subsources=["rules"], binding=False, attribution="open"),
        event_json("paul:exam:1", "Klausur", day=25, source="paul", subsources=["paul-exams"], type="exam",
                   attribution="open")])
    yield w
    w.close()


def item(key, event_id):
    return ical.item_name(key, event_id) + ".ics"


def calendar_names(w):
    return set(w.mock.names())


def task_names(w):
    return set(w.mock.names(TASKS))


def session_names():
    return {item(TIMETABLE, session_json(d)["id"]) for d in (16, 18)}


# EO-B CALENDAR_SESSIONS

def test_sessions_on_by_default_b1(world):
    world.calendar().round(world.snapshot())
    assert session_names() <= calendar_names(world)


def test_sessions_off_shows_no_session_but_everything_else_b2(world):
    w = world
    w.calendar().round(w.snapshot())
    before = calendar_names(w)
    result = w.calendar(options={"sessions": False}).round(w.snapshot())
    assert calendar_names(w) == before - session_names()
    assert result.metrics["items_deleted"] == 2 and result.metrics["items_created"] == 0
    assert any(n for n in task_names(w))  # the review tasks do not depend on it
    again = w.calendar(options={"sessions": False}).round(w.snapshot())
    assert again.metrics["items_deleted"] == 0 and again.metrics["items_orphaned"] == 0


def test_sessions_off_from_the_start_and_on_again_b3(world):
    w = world
    w.calendar(options={"sessions": False}).round(w.snapshot())
    assert not session_names() & calendar_names(w)
    result = w.calendar().round(w.snapshot())
    assert session_names() <= calendar_names(w) and result.metrics["items_created"] == 2


def test_sessions_off_removes_a_remembered_session_that_left_the_store_b4(world):
    w = world
    calendar = w.calendar()
    calendar.round(w.snapshot())
    w.set_inventory(TIMETABLE, [session_json(18)])  # the session of the 16th is gone without a tombstone (D8)
    calendar.round(w.snapshot())
    assert item(TIMETABLE, session_json(16)["id"]) in calendar_names(w)
    w.calendar(options={"sessions": False}).round(w.snapshot())
    assert not any(n in calendar_names(w) for n in session_names() | {item(TIMETABLE, session_json(16)["id"])})


# EO-C CALENDAR_DEADLINES: both, start, end, off; only the events of PANDA activities

OPENING = {"panda:event:2", "panda:event:5", "panda:event:7", "panda:event:8"}  # opens, opens, start, grading-opens
CLOSING = {"panda:event:3", "panda:event:4", "panda:event:6", "panda:event:9"}  # submission, cutoff, closes, grading-closes
UNTOUCHED = {(COURSE, "panda:event:1"), ("general-WS2026-27", "rules:WS2026-27:lv-phase-1"),
             ("general-WS2026-27", "paul:exam:1")}


def course_names(ids_):
    return {item(COURSE, i) for i in ids_}


@pytest.mark.parametrize("mode, shown", [("both", OPENING | CLOSING), ("start", OPENING), ("end", CLOSING),
                                         ("off", set())])
def test_deadline_modes_show_the_matching_side_only_c1(world, mode, shown):
    w = world
    result = w.calendar(options={"deadlines": mode}).round(w.snapshot())
    names = calendar_names(w)
    assert {item(COURSE, i) for i in OPENING | CLOSING} & names == course_names(shown)
    assert {item(*k) for k in UNTOUCHED} <= names and session_names() <= names
    assert len(task_names(w)) == 4  # two activity tasks and two review weeks: no deadline switch touches a task
    assert result.metrics["items_created"] == len(names)


def test_switching_between_the_modes_removes_and_creates_c2(world):
    w = world
    w.calendar().round(w.snapshot())
    full = calendar_names(w)
    result = w.calendar(options={"deadlines": "end"}).round(w.snapshot())
    assert calendar_names(w) == full - course_names(OPENING) and result.metrics["items_deleted"] == 4
    result = w.calendar(options={"deadlines": "off"}).round(w.snapshot())
    assert calendar_names(w) == full - course_names(OPENING | CLOSING) and result.metrics["items_deleted"] == 4
    result = w.calendar(options={"deadlines": "start"}).round(w.snapshot())
    assert calendar_names(w) == full - course_names(CLOSING) and result.metrics["items_created"] == 4
    result = w.calendar().round(w.snapshot())
    assert calendar_names(w) == full and result.metrics["items_created"] == 4 and result.metrics["items_deleted"] == 0
