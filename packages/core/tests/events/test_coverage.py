from datetime import UTC, date, datetime, timedelta

from upb_sync_core.events.coverage import (WHOLE, Activities, Interval, covers,
    ics_window, months_to_read, month_intervals)
from upb_sync_core.events.model import Date, Unknown
from upb_sync_core.events.times import from_utc
from events.test_model import cal_event


def test_ics_window_and_month_lists():
    now = datetime(2026,11,8,12,tzinfo=UTC)
    assert ics_window(now) == (Interval(now-timedelta(days=4), now+timedelta(days=364)),)
    assert months_to_read(datetime(2026,11,1,tzinfo=UTC),date(2026,10,1),now)[0] == (2026,11)
    assert months_to_read(now-timedelta(days=21),date(2026,10,1),now)[0] == (2026,10)
    assert months_to_read(None,date(2026,10,1),now)[0] == (2026,10)
    assert months_to_read(None,date(2026,10,1),now)[-1] == (2027,11)


def test_autumn_month_and_25_hours_tag():
    oct = month_intervals([(2026,10)])
    assert oct == (Interval(datetime(2026,9,30,22,tzinfo=UTC),datetime(2026,10,31,23,tzinfo=UTC)),)
    for h in (0,1):
        assert covers(oct,cal_event(zeit=from_utc(datetime(2026,10,25,h,30,tzinfo=UTC))))
    t = cal_event(zeit=Date(date(2026,10,25),date(2026,10,25)))
    tag = (Interval(datetime(2026,10,24,22,tzinfo=UTC),datetime(2026,10,25,23,tzinfo=UTC)),)
    assert covers(tag,t)
    assert not covers((Interval(tag[0].from_,tag[0].until-timedelta(hours=1)),),t)
    assert not covers(oct,cal_event(zeit=Date(date(2026,10,31),date(2026,11,1))))


def test_all_day_over_adjacent_intervals_and_unknown():
    assert covers(month_intervals([(2026,10),(2026,11)]),cal_event(zeit=Date(date(2026,10,31),date(2026,11,1))))
    t = cal_event(aktivitaet=9900001,zeit=Unknown('unbekannt'))
    assert not covers(month_intervals([(2026,10)]),t)
    assert covers(WHOLE,t)
    assert covers(Activities(frozenset({9900001})),t)
    assert not covers(Activities(frozenset({9900002})),t)
