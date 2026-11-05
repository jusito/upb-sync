from datetime import UTC, date, datetime

import pytest

from upb_sync_core.events.model import Date, Unknown
from upb_sync_core.events.times import from_local_time, from_unix, from_utc, all_day, unknown


@pytest.mark.parametrize('utc,expected', [('2026-10-25T00:30:00+00:00','2026-10-25T02:30:00+02:00'),
    ('2026-10-25T01:30:00+00:00','2026-10-25T02:30:00+01:00'),
    ('2027-03-28T00:59:00+00:00','2027-03-28T01:59:00+01:00'),
    ('2027-03-28T01:00:00+00:00','2027-03-28T03:00:00+02:00')])
def test_utc_and_unix(utc,expected):
    dt = datetime.fromisoformat(utc)
    assert from_utc(dt).start.isoformat() == expected
    assert from_unix(dt.timestamp()) == from_utc(dt)


def test_local_time_fold_and_gap():
    a = from_local_time(datetime(2026,10,25,2,30),'doppelt')
    assert a.start.isoformat() == '2026-10-25T02:30:00+02:00'
    assert a.ambiguous
    assert from_local_time(datetime(2027,3,28,2,30),'Lücke') == Unknown('Lücke')
    assert not from_local_time(datetime(2026,11,8,10),'normal').ambiguous
    assert all_day(date(2026,12,24),date(2026,12,26)) == Date(date(2026,12,24),date(2026,12,26))
    assert unknown('k.Terminbuchung') == Unknown('k.Terminbuchung')


def test_no_assumed_zone():
    with pytest.raises(ValueError):
        from_utc(datetime(2026,1,1))
    with pytest.raises(ValueError):
        from_local_time(datetime(2026,1,1,tzinfo=UTC),'falsch')
