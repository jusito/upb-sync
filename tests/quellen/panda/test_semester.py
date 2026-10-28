from datetime import UTC, date, datetime

from panda_sync.quellen.panda.kursliste import KursEintrag
from panda_sync.quellen.panda.semester import zuordnung
from panda_sync.termine.semester import Semestergrenze


def test_prioritaet_override_kuerzel_startdatum():
    k = KursEintrag(980011, 'L.999.00001.WS2627', 'Kurs', 0, True)
    assert zuordnung(k, {'semester': 'SS2027'}) == 'SS2027'
    assert zuordnung(k) == 'WS2026-27'
    k = KursEintrag(980011, 'Langzeitkurs', 'Kurs', int(datetime(2026, 9, 20, tzinfo=UTC).timestamp()), True)
    assert zuordnung(k) == 'SS2026'
    assert zuordnung(k, grenzen=(Semestergrenze('WS2026-27', date(2026,9,1), date(2027,3,31)),)) == 'WS2026-27'
    assert zuordnung(KursEintrag(980011, 'Kurs', 'Kurs', 0, False)) == 'unzugeordnet'
