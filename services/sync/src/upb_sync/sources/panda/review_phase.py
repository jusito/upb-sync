"""Review phase of a quiz attempt (plan user-decisions §4.1, D155): pure functions, no I/O.

Moodle chooses what a review shows by the phase of the attempt (`quiz_attempt_state()`): directly after finishing
(2 min), later while the quiz is open, after it closed. A review is loaded again only when the phase may differ from
the one it was loaded in. Moodle decides with its own clock, so the time base is the `Date` header of a PANDA reply;
without one the local clock counts with a margin. In doubt the earlier phase holds.
"""

from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from upb_sync_core.events.model import EventType, TimePoint
from upb_sync_core.events.panda import _html_time

IMMEDIATELY_AFTER = 'immediately_after'
LATER_WHILE_OPEN = 'later_while_open'
AFTER_CLOSE = 'after_close'
PHASES = (IMMEDIATELY_AFTER, LATER_WHILE_OPEN, AFTER_CLOSE)  # in Moodle's order
_ORDER = {p: i for i, p in enumerate(PHASES)}

_MINUTE = timedelta(seconds=60)
_WINDOW = timedelta(seconds=180)  # 2 min of IMMEDIATELY_AFTER_PERIOD plus the minute the display hides
_MARGIN = timedelta(seconds=300)  # clock skew without a Date header
_BERLIN = ('Europa/Berlin', 'Europe/Berlin')
# lower(), not casefold(): casefold turns „ß“ into „ss“
_CLOSES = frozenset({'schließt', 'schliesst', 'geschlossen', 'closes', 'closed'})
_FINISHED = frozenset({'abgeschlossen', 'completed'})


def margin(has_date: bool) -> timedelta:
    return timedelta(0) if has_date else _MARGIN


def stamp(time: datetime) -> str:
    """UTC with minute precision, the form of `finished` and `close` in the manifest."""
    return time.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:00Z')


def from_stamp(text: str | None) -> datetime | None:
    return datetime.strptime(text, '%Y-%m-%dT%H:%M:00Z').replace(tzinfo=UTC) if text else None


def _minute(time: datetime | None) -> datetime | None:
    return from_stamp(stamp(time)) if time is not None else None


def _point(text: str) -> datetime | None:
    time = _html_time(text)
    return time.start.astimezone(UTC) if isinstance(time, TimePoint) else None


def close_time(cmid, payload, events, profile_timezone) -> datetime | None:
    """`closes` of this quiz from the course page of this run (`date_lines`), else from the valid events inventory
    (assumption i); else None. Only a point in time counts, never a date or an unknown time."""
    if profile_timezone in _BERLIN:
        for line in payload:
            if line.cmid == cmid and line.label.strip().rstrip(':').strip().lower() in _CLOSES:
                found = _point(line.val)
                if found is not None:
                    return _minute(found)
    found = [e.time.start.astimezone(UTC) for e in events
             if e.type == EventType.CLOSES and e.activity == cmid and isinstance(e.time, TimePoint)
             and (e.id.startswith('panda:event:') or e.id == f'panda:cm:{cmid}:closes')]
    return _minute(max(found)) if found else None


def finished_time(review, profile_timezone) -> datetime | None:
    """„Abgeschlossen“/„Completed“ of the review summary, only with profile time zone Berlin (spec §4.3)."""
    if profile_timezone not in _BERLIN:
        return None
    for label, value in review.summary:
        if label.strip().lower() in _FINISHED:
            return _point(BeautifulSoup(value, 'html.parser').get_text(' ', strip=True))
    return None


def reply_time(head, received: datetime) -> tuple[datetime, bool]:
    """The `Date` header of a reply when it occurs exactly once and is readable (RFC 9110, UTC); else the local
    receive time, marked as without Date."""
    values = head.get_list('date')
    if len(values) == 1:
        try:
            time = parsedate_to_datetime(values[0])
        except (TypeError, ValueError, IndexError):
            time = None
        if time is not None and time.tzinfo is not None:
            return time.astimezone(UTC), True
    return received, False


def phase_at(t: datetime, close: datetime | None, finished: datetime | None, first_load: bool, m: timedelta) -> str:
    """The phase at `t`, the earlier one in doubt: after close only from close + 2 min + margin (display minute and
    render delay, review round 2, N2); directly after finishing until finished + 3 min + margin."""
    if close is not None and t >= close + _MINUTE + _MINUTE + m:
        return AFTER_CLOSE
    if (finished is not None and t < finished + _WINDOW + m) or (finished is None and first_load):
        return IMMEDIATELY_AFTER
    return LATER_WHILE_OPEN


def current_phase(entry: dict, close: datetime | None, now: datetime, has_date: bool) -> str:
    """The phase of a stored review now (N1): never below the stored phase, unless this run knows a close later than
    the stored one (a new override); then with margin 0."""
    finished = from_stamp(entry.get('finished'))
    phase = phase_at(now, close, finished, False, margin(has_date))
    stored = entry.get('phase')
    if stored not in _ORDER or _ORDER[phase] >= _ORDER[stored]:
        return phase
    stored_close = from_stamp(entry.get('close'))
    if close is not None and stored_close is not None and close > stored_close:
        return phase_at(now, close, finished, False, timedelta(0))
    return stored


def stored_phase(entry: dict | None, close: datetime | None, time: datetime, has_date: bool,
                 finished: datetime | None) -> tuple[str, datetime | None]:
    """Phase and close to store after a load at `time` (code review round 1, UD-R2): the same monotonic rule as
    `current_phase`. A close known before stays when this run knows none (missing information never lowers);
    the phase never falls below the stored one unless this run knows a later close."""
    if entry is None:
        return phase_at(time, close, finished, True, margin(has_date)), close
    stored_close = from_stamp(entry.get('close'))
    known = close if close is not None else stored_close
    phase = phase_at(time, known, finished, False, margin(has_date))
    stored = entry.get('phase')
    if stored in _ORDER and _ORDER[phase] < _ORDER[stored]:
        if close is not None and stored_close is not None and close > stored_close:
            phase = phase_at(time, close, finished, False, timedelta(0))
        else:
            phase = stored
    return phase, known
