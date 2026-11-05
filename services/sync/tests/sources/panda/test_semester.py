from datetime import UTC, date, datetime

from upb_sync.sources.panda.course_list import CourseEntry
from upb_sync.sources.panda.semester import attribution
from upb_sync_core.events.semester import SemesterBoundary


def test_priority_override_abbreviation_start_date():
    k = CourseEntry(980011, 'L.999.00001.WS2627', 'Kurs', 0, True)
    assert attribution(k, {'semester': 'SS2027'}) == 'SS2027'
    assert attribution(k) == 'WS2026-27'
    k = CourseEntry(980011, 'Langzeitkurs', 'Kurs', int(datetime(2026, 9, 20, tzinfo=UTC).timestamp()), True)
    assert attribution(k) == 'SS2026'
    assert attribution(k, boundaries=(SemesterBoundary('WS2026-27', date(2026,9,1), date(2027,3,31)),)) == 'WS2026-27'
    assert attribution(CourseEntry(980011, 'Kurs', 'Kurs', 0, False)) == 'unzugeordnet'
