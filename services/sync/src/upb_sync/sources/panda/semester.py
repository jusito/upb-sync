"""Priority per spec §5.4 and the semester window (plan operator-config §3.2); the only date-based semester
calculator is AP C."""

import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from upb_sync_core.events.semester import semester_of

BERLIN = ZoneInfo("Europe/Berlin")


def attribution(course, *, boundaries=()):
    match = re.search(r"\.WS(\d{2})(\d{2})(?:\b|$)", course.shortname)
    if match and int(match[2]) == (int(match[1])+1) % 100:
        return f"WS20{match[1]}-{match[2]}"
    if course.startdate > 0:
        date_value = datetime.fromtimestamp(course.startdate, UTC).astimezone(BERLIN).date()
        return semester_of(date_value, boundaries)
    return "unassigned"


def berlin_date(now):
    return now.astimezone(BERLIN).date()


def _index(semester):
    """… SS2026 < WS2026-27 < SS2027 …: SS<y> = 2y, WS<y>-<yy> = 2y + 1."""
    return 2 * int(semester[2:6]) + (semester.startswith("WS"))


def in_scope(course, semester, *, today, semesters, extra, boundaries) -> bool:
    """D170, D171: extra course, in progress, unassigned, or the current semester, the N-1 before it and later."""
    if course.id in extra or course.inprogress or semester == "unassigned":
        return True
    return _index(semester) >= _index(semester_of(today, boundaries)) - (semesters - 1)


def oldest_in_window(today, *, semesters, boundaries) -> str:
    """The oldest semester the window keeps: the current one and the N-1 before it (plan deletion §5.1)."""
    index = _index(semester_of(today, boundaries)) - (semesters - 1)
    year = index // 2
    return f"WS{year}-{(year + 1) % 100:02d}" if index % 2 else f"SS{year}"
