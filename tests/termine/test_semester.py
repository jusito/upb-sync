from datetime import date

import pytest

from panda_sync.termine.semester import Semestergrenze, name, semester_von


def test_semester_namen_und_grenzen():
    assert name('WS',2026) == 'WS2026-27'
    assert name('SS',2027) == 'SS2027'
    for d, n in [(date(2026,10,1),'WS2026-27'),(date(2027,3,31),'WS2026-27'),
                 (date(2027,4,1),'SS2027'),(date(2027,9,30),'SS2027')]:
        assert semester_von(d) == n
    grenze = Semestergrenze('SS2027',date(2027,3,15),date(2027,9,30))
    assert Semestergrenze.von_json(grenze.zu_json()) == grenze
    assert semester_von(date(2027,3,20),(grenze,)) == 'SS2027'
    with pytest.raises(ValueError):
        Semestergrenze.von_json({**grenze.zu_json(), 'fremd':1})
