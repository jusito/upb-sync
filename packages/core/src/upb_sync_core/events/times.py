"""Europe/Berlin, without added times of day or implicit time zones."""

from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo('Europe/Berlin')


def from_utc(dt):
    from upb_sync_core.events.model import TimePoint
    if not isinstance(dt, datetime) or dt.utcoffset() is None or dt.utcoffset().total_seconds() != 0:
        raise ValueError('UTC expected')
    return TimePoint(dt.astimezone(BERLIN))


def from_unix(seconds):
    if type(seconds) not in (int, float):
        raise ValueError('Unix time')
    return from_utc(datetime.fromtimestamp(seconds, UTC))


def from_local_time(naive, raw_text):
    from upb_sync_core.events.model import TimePoint, Unknown
    if not isinstance(naive, datetime) or naive.tzinfo is not None:
        raise ValueError('naive local time expected')
    candidates = [naive.replace(tzinfo=BERLIN, fold=f) for f in (0, 1)]
    valid = [dt for dt in candidates if dt.astimezone(UTC).astimezone(BERLIN).replace(tzinfo=None) == naive]
    if not valid:
        return Unknown(raw_text)
    early = min(valid, key=lambda dt: dt.astimezone(UTC))
    return TimePoint(early, ambiguous=len({dt.utcoffset() for dt in valid}) > 1, raw_text=raw_text)


def all_day(start, end_incl):
    from upb_sync_core.events.model import Date
    return Date(start, end_incl)


def unknown(raw_text):
    from upb_sync_core.events.model import Unknown
    return Unknown(raw_text)


def sort_key(cal_event):
    from upb_sync_core.events.model import Date, Unknown
    when = cal_event.time
    if isinstance(when, Unknown):
        return (1, datetime.max.replace(tzinfo=UTC), cal_event.id)
    start = datetime.combine(when.start, time(), BERLIN) if isinstance(when, Date) else when.start
    return (0, start.astimezone(UTC), cal_event.id)
