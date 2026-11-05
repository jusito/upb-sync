from datetime import date

import pytest

from upb_sync_core.events.semester import SemesterBoundary, name, semester_of


def test_semester_names_and_boundaries():
    assert name('WS',2026) == 'WS2026-27'
    assert name('SS',2027) == 'SS2027'
    for d, n in [(date(2026,10,1),'WS2026-27'),(date(2027,3,31),'WS2026-27'),
                 (date(2027,4,1),'SS2027'),(date(2027,9,30),'SS2027')]:
        assert semester_of(d) == n
    boundary = SemesterBoundary('SS2027',date(2027,3,15),date(2027,9,30))
    assert SemesterBoundary.from_json(boundary.to_json()) == boundary
    assert semester_of(date(2027,3,20),(boundary,)) == 'SS2027'
    with pytest.raises(ValueError):
        SemesterBoundary.from_json({**boundary.to_json(), 'fremd':1})
