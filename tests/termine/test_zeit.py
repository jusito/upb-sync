from datetime import UTC, date, datetime

import pytest

from panda_sync.termine.modell import Datum, Unbekannt
from panda_sync.termine.zeit import aus_ortszeit, aus_unix, aus_utc, ganztags, unbekannt


@pytest.mark.parametrize('utc,erwartet', [('2026-10-25T00:30:00+00:00','2026-10-25T02:30:00+02:00'),
    ('2026-10-25T01:30:00+00:00','2026-10-25T02:30:00+01:00'),
    ('2027-03-28T00:59:00+00:00','2027-03-28T01:59:00+01:00'),
    ('2027-03-28T01:00:00+00:00','2027-03-28T03:00:00+02:00')])
def test_utc_und_unix(utc,erwartet):
    dt = datetime.fromisoformat(utc)
    assert aus_utc(dt).start.isoformat() == erwartet
    assert aus_unix(dt.timestamp()) == aus_utc(dt)


def test_ortszeit_fold_und_luecke():
    a = aus_ortszeit(datetime(2026,10,25,2,30),'doppelt')
    assert a.start.isoformat() == '2026-10-25T02:30:00+02:00'
    assert a.mehrdeutig
    assert aus_ortszeit(datetime(2027,3,28,2,30),'Lücke') == Unbekannt('Lücke')
    assert not aus_ortszeit(datetime(2026,11,8,10),'normal').mehrdeutig
    assert ganztags(date(2026,12,24),date(2026,12,26)) == Datum(date(2026,12,24),date(2026,12,26))
    assert unbekannt('k.Terminbuchung') == Unbekannt('k.Terminbuchung')


def test_keine_angenommene_zone():
    with pytest.raises(ValueError):
        aus_utc(datetime(2026,1,1))
    with pytest.raises(ValueError):
        aus_ortszeit(datetime(2026,1,1,tzinfo=UTC),'falsch')
