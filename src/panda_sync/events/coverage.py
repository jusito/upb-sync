"""Vollständig gelesene Zeitfenster und Aktivitäten, unabhängig von Löschfreigaben."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import Enum

from panda_sync.events.model import Date, Unknown
from panda_sync.events.times import BERLIN


@dataclass(frozen=True)
class Interval:
    from_: datetime
    until: datetime

    def __post_init__(self):
        if any(not isinstance(d, datetime) or d.utcoffset() != timedelta(0) for d in (self.from_,self.until)) \
                or self.until <= self.from_:
            raise ValueError('UTC-Intervall')


class _Whole(Enum):
    WHOLE = 'ganz'


WHOLE = _Whole.WHOLE


@dataclass(frozen=True)
class Activities:
    cmids: frozenset[int]


Coverage = tuple[Interval, ...] | _Whole | Activities


def covers(coverage: Coverage, cal_event):
    if coverage is WHOLE:
        return True
    if isinstance(coverage, Activities):
        return cal_event.aktivitaet in coverage.cmids
    if isinstance(cal_event.zeit, Unknown):
        return False
    if isinstance(cal_event.zeit, Date):
        range_start = datetime.combine(cal_event.zeit.start, time(), BERLIN).astimezone(UTC)
        finish = datetime.combine(cal_event.zeit.finish+timedelta(days=1), time(), BERLIN).astimezone(UTC)
        # Benachbarte Monate decken gemeinsam einen mehrtägigen Termin.
        rest = range_start
        for interval in sorted(coverage, key=lambda i:i.from_):
            if interval.from_ > rest:
                break
            rest = max(rest, interval.until)
            if rest >= finish:
                return True
        return False
    start = cal_event.zeit.start.astimezone(UTC)
    return any(i.from_ <= start < i.until for i in coverage)


def ics_window(fetch):
    return (Interval(fetch-timedelta(days=4), fetch+timedelta(days=364)),)


def month_intervals(months):
    result = []
    for year, month in sorted(set(months)):
        range_start = datetime(year,month,1,tzinfo=BERLIN)
        finish = datetime(year+1,1,1,tzinfo=BERLIN) if month == 12 else datetime(year,month+1,1,tzinfo=BERLIN)
        result.append(Interval(range_start.astimezone(UTC),finish.astimezone(UTC)))
    return tuple(result)


def months_to_read(last_fetch, semester_start, now):
    start = last_fetch.astimezone(BERLIN).date() if last_fetch is not None else semester_start
    if isinstance(start, datetime):
        start = start.astimezone(BERLIN).date()
    finish = (now+timedelta(days=365)).astimezone(BERLIN).date()
    month = (start.year,start.month)
    result = []
    while month <= (finish.year,finish.month):
        result.append(month)
        year, number = month
        month = (year+1,1) if number == 12 else (year,number+1)
    return tuple(result)
