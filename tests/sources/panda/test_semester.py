from datetime import UTC, date, datetime

from panda_sync.sources.panda.course_list import CourseEntry
from panda_sync.sources.panda.semester import zuordnung
from panda_sync.events.semester import SemesterBoundary


def test_priority_override_abbreviation_start_date():
    k = CourseEntry(980011, 'L.999.00001.WS2627', 'Kurs', 0, True)
    assert zuordnung(k, {'semester': 'SS2027'}) == 'SS2027'
    assert zuordnung(k) == 'WS2026-27'
    k = CourseEntry(980011, 'Langzeitkurs', 'Kurs', int(datetime(2026, 9, 20, tzinfo=UTC).timestamp()), True)
    assert zuordnung(k) == 'SS2026'
    assert zuordnung(k, boundaries=(SemesterBoundary('WS2026-27', date(2026,9,1), date(2027,3,31)),)) == 'WS2026-27'
    assert zuordnung(CourseEntry(980011, 'Kurs', 'Kurs', 0, False)) == 'unzugeordnet'
