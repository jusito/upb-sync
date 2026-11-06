"""Review phase of a quiz attempt (plan user-decisions §4.1, D155; UD3): pure functions without I/O."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from upb_sync_core.events.model import Attribution, Date, Event, EventType, Source, Subsource, Unknown
from upb_sync_core.events.panda import Page
from upb_sync_core.events.times import from_utc
from upb_sync.sources.panda.pages import ActivityDate
from upb_sync.sources.panda.review_phase import (
    AFTER_CLOSE, IMMEDIATELY_AFTER, LATER_WHILE_OPEN, close_time, current_phase, finished_time, margin, phase_at,
    reply_time, stamp)
from upb_sync.sources.panda.reviews import Review

CMID = 9900003
BERLIN = 'Europe/Berlin'
CLOSE = datetime(2026, 11, 2, 22, 59, tzinfo=UTC)  # Montag, 2. November 2026, 23:59 in Berlin
FINISHED = datetime(2026, 10, 24, 17, 13, tzinfo=UTC)
S = timedelta(seconds=1)


def date_line(label, value, cmid=CMID):
    return ActivityDate(cmid, 'quiz', Page.COURSE, 'Test', label, value)


def closes_event(when, *, id=f'panda:cm:{CMID}:closes', type=EventType.CLOSES, activity=CMID, time=None):
    return Event(id, Source.PANDA, frozenset({Subsource.PANDA_ICS}), type, 'Test schließt',
                 time or from_utc(when), True, Attribution.SAFE, datetime(2026, 10, 1, tzinfo=UTC), course=980011,
                 activity=activity)


def review(finished_label='Abgeschlossen', value='Samstag, 24. Oktober 2026, 19:13'):
    return Review(((finished_label, f'{value}'), ('Status', 'Beendet')), ())


# phase_at at every boundary

@pytest.mark.parametrize('offset,expected', [(119, LATER_WHILE_OPEN), (120, AFTER_CLOSE)])
def test_after_close_boundary_with_date(offset, expected):
    assert phase_at(CLOSE + offset * S, CLOSE, None, False, margin(True)) == expected


@pytest.mark.parametrize('offset,expected', [(179, IMMEDIATELY_AFTER), (180, LATER_WHILE_OPEN)])
def test_immediately_after_boundary(offset, expected):
    assert phase_at(FINISHED + offset * S, None, FINISHED, False, margin(True)) == expected


def test_finished_missing_counts_first_load_as_immediately_after():
    t = FINISHED + timedelta(days=3)
    assert phase_at(t, None, None, True, margin(True)) == IMMEDIATELY_AFTER
    assert phase_at(t, None, None, False, margin(True)) == LATER_WHILE_OPEN


def test_without_close_never_after_close():
    assert phase_at(datetime(2030, 1, 1, tzinfo=UTC), None, FINISHED, False, margin(True)) == LATER_WHILE_OPEN


# close_time: course page first, then the valid events inventory

def test_course_page_close_beats_events_json_later_and_earlier():
    payload = (date_line('Geöffnet:', 'Montag, 19. Oktober 2026, 08:00'),
               date_line('Schließt:', 'Montag, 2. November 2026, 23:59'))
    for other in (CLOSE + timedelta(days=2), CLOSE - timedelta(days=2)):
        assert close_time(CMID, payload, (closes_event(other),), BERLIN) == CLOSE


def test_only_events_json_gives_its_close():
    assert close_time(CMID, (), (closes_event(CLOSE),), BERLIN) == CLOSE
    assert close_time(CMID, (), (closes_event(CLOSE, id='panda:event:4711'),), BERLIN) == CLOSE
    assert close_time(CMID, (), (closes_event(CLOSE, activity=CMID + 1),), BERLIN) is None


@pytest.mark.parametrize('time', [Date(CLOSE.date(), CLOSE.date()), Unknown('bald')])
def test_date_or_unknown_event_is_no_close(time):
    assert close_time(CMID, (), (closes_event(CLOSE, time=time),), BERLIN) is None
    assert close_time(CMID, (), (closes_event(CLOSE, type=EventType.SUBMISSION),), BERLIN) is None


def test_other_labels_and_other_activities_give_no_close():
    payload = (date_line('Fällig:', 'Montag, 2. November 2026, 23:59'),
               date_line('Schließt:', 'Montag, 2. November 2026, 23:59', cmid=CMID + 1))
    assert close_time(CMID, payload, (), BERLIN) is None


def test_closed_label_in_english_and_profile_zone_not_berlin():
    payload = (date_line('Closed:', 'Monday, 2 November 2026, 23:59'),)
    assert close_time(CMID, payload, (), BERLIN) == CLOSE
    assert close_time(CMID, payload, (), 'America/New_York') is None
    assert close_time(CMID, payload, (closes_event(CLOSE),), 'America/New_York') == CLOSE


# finished_time: "Abgeschlossen"/"Completed", only with profile time zone Berlin

@pytest.mark.parametrize('label,value', [('Abgeschlossen', 'Samstag, 24. Oktober 2026, 19:13'),
                                         ('Completed', 'Saturday, 24 October 2026, 19:13')])
def test_finished_german_and_english(label, value):
    assert finished_time(review(label, value), BERLIN) == FINISHED


def test_finished_missing_or_other_zone():
    assert finished_time(review(), 'UTC') is None
    assert finished_time(Review((('Status', 'Aufgegeben'),), ()), BERLIN) is None
    assert finished_time(review(value='irgendwann'), BERLIN) is None


# Time base (F4): the Date header of the reply, else the local receive time with a margin

def test_reply_time_from_one_readable_date():
    received = datetime(2026, 11, 2, 23, 0, tzinfo=UTC)
    head = httpx.Headers({'Date': 'Mon, 02 Nov 2026 23:10:00 GMT'})
    assert reply_time(head, received) == (datetime(2026, 11, 2, 23, 10, tzinfo=UTC), True)


@pytest.mark.parametrize('values', [[], ['Mon, 02 Nov 2026 23:10:00 GMT', 'Mon, 02 Nov 2026 23:11:00 GMT'],
                                    ['gestern'], ['Mon, 02 Nov 2026 23:10:00']])
def test_duplicate_or_unreadable_date_is_without_date(values):
    received = datetime(2026, 11, 2, 23, 0, tzinfo=UTC)
    head = httpx.Headers([('Date', v) for v in values])
    assert reply_time(head, received) == (received, False)


@pytest.mark.parametrize('skew', [timedelta(minutes=-10), timedelta(0), timedelta(minutes=10)])
def test_local_clock_skew_does_not_change_the_stored_phase(skew):
    """The stored phase follows the Date of the reply, whatever the local clock says."""
    server = CLOSE + 125 * S
    received = server + skew
    t, has_date = reply_time(httpx.Headers({'Date': server.strftime('%a, %d %b %Y %H:%M:%S GMT')}), received)
    assert phase_at(t, CLOSE, FINISHED, False, margin(has_date)) == AFTER_CLOSE


def test_without_date_the_margin_delays_after_close():
    assert phase_at(CLOSE + 120 * S + timedelta(minutes=4), CLOSE, FINISHED, False, margin(False)) == LATER_WHILE_OPEN
    assert phase_at(CLOSE + 120 * S + timedelta(minutes=6), CLOSE, FINISHED, False, margin(False)) == AFTER_CLOSE


def test_render_delay_at_the_close_boundary():
    """N2: Date = close + 119 s → later_while_open, close + 120 s → after_close."""
    assert phase_at(CLOSE + 119 * S, CLOSE, FINISHED, False, margin(True)) == LATER_WHILE_OPEN
    assert phase_at(CLOSE + 120 * S, CLOSE, FINISHED, False, margin(True)) == AFTER_CLOSE


# Monotonic current phase (N1)

def entry(phase, close=CLOSE, finished=FINISHED):
    return {'phase': phase, **({'close': stamp(close)} if close else {}), **({'finished': stamp(finished)} if finished else {})}


def test_stored_after_close_without_close_in_this_run_stays():
    now = CLOSE + timedelta(days=1)
    assert current_phase(entry(AFTER_CLOSE), None, now, True) == AFTER_CLOSE


def test_margin_alone_never_lowers_the_phase():
    now = CLOSE + 150 * S  # after the boundary with Date, before it with a 5 min margin
    assert current_phase(entry(AFTER_CLOSE), CLOSE, now, False) == AFTER_CLOSE


def test_earlier_close_never_lowers():
    now = CLOSE + timedelta(hours=1)
    assert current_phase(entry(AFTER_CLOSE), CLOSE - timedelta(days=1), now, True) == AFTER_CLOSE


def test_later_close_lowers_with_zero_margin():
    """A new override: the quiz is open again → later_while_open, which differs from the entry (one P12)."""
    now = CLOSE + timedelta(hours=1)
    assert current_phase(entry(AFTER_CLOSE), CLOSE + timedelta(days=7), now, False) == LATER_WHILE_OPEN


def test_phase_rises_when_the_clock_passes_close():
    assert current_phase(entry(LATER_WHILE_OPEN), CLOSE, CLOSE + 120 * S, True) == AFTER_CLOSE
    assert current_phase(entry(IMMEDIATELY_AFTER), None, FINISHED + 180 * S, True) == LATER_WHILE_OPEN


def test_stamp_is_minute_precision_utc():
    assert stamp(datetime(2026, 11, 2, 23, 59, 59, tzinfo=UTC)) == '2026-11-02T23:59:00Z'


# Storing after a reload (code review round 1, UD-R2): monotonic like `current_phase`, a known close stays

def test_stored_phase_never_falls_below_and_keeps_a_known_close_ud_r2():
    from upb_sync.sources.panda.review_phase import stored_phase
    old = entry(AFTER_CLOSE)
    t = CLOSE + timedelta(days=2)
    # this run knows no close (course page without dates): the stored phase and close stay
    assert stored_phase(old, None, t, True, FINISHED) == (AFTER_CLOSE, CLOSE)
    # without Date, close + 2 min + 5 min margin not yet reached: no fall back either
    assert stored_phase(old, CLOSE, CLOSE + 150 * S, False, FINISHED) == (AFTER_CLOSE, CLOSE)
    # an earlier close never lowers
    assert stored_phase(old, CLOSE - timedelta(days=1), t, True, FINISHED)[0] == AFTER_CLOSE
    # a later close (new override) lowers with margin 0 and is stored
    later = CLOSE + timedelta(days=7)
    assert stored_phase(old, later, t, False, FINISHED) == (LATER_WHILE_OPEN, later)
    # first load: as before
    assert stored_phase(None, None, FINISHED + 60 * S, True, FINISHED) == (IMMEDIATELY_AFTER, None)
    assert stored_phase(None, None, FINISHED + 60 * S, True, None) == (IMMEDIATELY_AFTER, None)
