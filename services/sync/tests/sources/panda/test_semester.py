import inspect
from datetime import UTC, date, datetime

import pytest

from upb_sync.sources.panda import PandaSource
from upb_sync.sources.panda.course_list import CourseEntry
from upb_sync.sources.panda.semester import attribution, berlin_date, in_scope
from upb_sync_core.events.semester import SemesterBoundary


def test_priority_abbreviation_start_date():
    k = CourseEntry(980011, 'L.999.00001.WS2627', 'Kurs', 0, True)
    assert attribution(k) == 'WS2026-27'
    k = CourseEntry(980011, 'Langzeitkurs', 'Kurs', int(datetime(2026, 9, 20, tzinfo=UTC).timestamp()), True)
    assert attribution(k) == 'SS2026'
    assert attribution(k, boundaries=(SemesterBoundary('WS2026-27', date(2026,9,1), date(2027,3,31)),)) == 'WS2026-27'
    assert attribution(CourseEntry(980011, 'Kurs', 'Kurs', 0, False)) == 'unassigned'


def test_no_semester_override_any_more_d213():
    """D213: config/kurse.yaml is gone with the date exception and the semester override."""
    assert 'override' not in inspect.signature(attribution).parameters
    assert 'course_options' not in inspect.signature(PandaSource).parameters
    assert not hasattr(PandaSource(), 'course_options')


# OC4 (plan operator-config §3.2; D170): the window of the current semester and the N-1 before it.

TODAY = date(2026, 11, 5)  # WS2026-27


def course(inprogress=False, cid=7):
    return CourseEntry(cid, 'Kurs', 'Kurs', 0, inprogress)


@pytest.mark.parametrize('semesters, semester, expected', [
    (1, 'WS2026-27', True), (1, 'SS2027', True), (1, 'WS2027-28', True), (1, 'SS2026', False),
    (1, 'WS2025-26', False), (1, 'unassigned', True),
    (2, 'SS2026', True), (2, 'WS2025-26', False),
    (3, 'WS2025-26', True), (3, 'SS2025', False),
    (99, 'SS1980', True),
])
def test_window_table_oc4(semesters, semester, expected):
    assert in_scope(course(), semester, today=TODAY, semesters=semesters, extra=frozenset(), boundaries=()) is expected


def test_inprogress_and_extra_courses_are_always_in_scope_oc4():
    assert in_scope(course(inprogress=True), 'SS2026', today=TODAY, semesters=1, extra=frozenset(), boundaries=())
    assert in_scope(course(cid=12), 'SS2025', today=TODAY, semesters=1, extra=frozenset({12}), boundaries=())
    assert not in_scope(course(cid=13), 'SS2025', today=TODAY, semesters=1, extra=frozenset({12}), boundaries=())


@pytest.mark.parametrize('today, current', [
    (date(2027, 3, 31), 'WS2026-27'), (date(2027, 4, 1), 'SS2027'),
    (date(2026, 12, 31), 'WS2026-27'), (date(2027, 1, 1), 'WS2026-27'),  # the year change stays in the winter
    (date(2026, 9, 30), 'SS2026'), (date(2026, 10, 1), 'WS2026-27'),
])
def test_boundaries_without_uni_web_oc4(today, current):
    def window(semester):
        return in_scope(course(), semester, today=today, semesters=1, extra=frozenset(), boundaries=())
    assert window(current)
    previous = {'WS2026-27': 'SS2026', 'SS2027': 'WS2026-27', 'SS2026': 'WS2025-26'}[current]
    assert not window(previous)


def test_boundaries_from_uni_web_that_differ_oc4():
    boundaries = (SemesterBoundary('SS2027', date(2027, 3, 15), date(2027, 9, 30)),
                  SemesterBoundary('WS2026-27', date(2026, 10, 1), date(2027, 3, 14)))
    assert not in_scope(course(), 'WS2026-27', today=date(2027, 3, 20), semesters=1, extra=frozenset(),
                        boundaries=boundaries)
    assert in_scope(course(), 'WS2026-27', today=date(2027, 3, 20), semesters=1, extra=frozenset(), boundaries=())


def test_today_is_the_date_in_berlin_oc4():
    late = datetime(2027, 3, 31, 23, 30, tzinfo=UTC)  # Europe/Berlin: already 1 April (summer time)
    assert berlin_date(late) == date(2027, 4, 1)
    assert not in_scope(course(), 'WS2026-27', today=berlin_date(late), semesters=1, extra=frozenset(), boundaries=())
    assert berlin_date(datetime(2027, 3, 31, 21, 30, tzinfo=UTC)) == date(2027, 3, 31)
