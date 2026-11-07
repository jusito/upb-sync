"""Cron expression of `SYNC_SCHEDULE` (plan scheduler §3.1; SCH1–SCH3, D190)."""

import time
from datetime import UTC, date, datetime, timedelta

import pytest

from upb_sync_core import schedule
from upb_sync_core.schedule import ScheduleInvalid, parse

FIELDS = "must be five cron fields: minute hour day month weekday"
NUMBERS = "must use numbers, *, a-b, lists and /n within the field limits"
ONE_MINUTE = "must name exactly one minute"
NEVER = "never matches a calendar day"
LENGTH = "must not be longer than 120 characters"
RULES = {FIELDS, NUMBERS, ONE_MINUTE, NEVER, LENGTH}


def utc(*parts) -> datetime:
    return datetime(*parts, tzinfo=UTC)


# SCH1 grammar

@pytest.mark.parametrize("text", [
    "0 3 * * 0", "30 5 * * *", "0 3 * * 7", "0 0 1,15 * *", "0 8-18/2 * * 1-5", "00 03 * * 0", "*/60 * * * *",
    "0 0 29 2 *", "0\t3\t*\t*\t0", "0  3   * *  0", "  0 3 * * 0 ", "\t0 3 * * 0\t", "0 3 * * *", "0-0 * * * *",
])
def test_valid(text):
    assert isinstance(parse(text), schedule.Schedule)


@pytest.mark.parametrize("text, rule", [
    ("0 3 * *", FIELDS), ("0 3 * * 0 1", FIELDS), ("", FIELDS), ("   ", FIELDS), ("@weekly", FIELDS),
    ("* * * * *", ONE_MINUTE), ("*/15 * * * *", ONE_MINUTE), ("0,30 * * * *", ONE_MINUTE),
    ("60 * * * *", NUMBERS), ("0 24 * * *", NUMBERS), ("0 0 0 * *", NUMBERS), ("0 0 32 * *", NUMBERS),
    ("0 0 * 13 *", NUMBERS), ("0 0 * * 8", NUMBERS), ("5-1 * * * *", NUMBERS), ("0 */0 * * *", NUMBERS),
    ("0 5/2 * * *", NUMBERS), ("0 3 * * SUN", NUMBERS), ("0 3 ? * *", NUMBERS), ("0 3 L * *", NUMBERS),
    ("0 3 * * 1#2", NUMBERS), ("٣ 3 * * *", NUMBERS), ("0 3 * * 0,", NUMBERS), ("0 3 * * ,0", NUMBERS),
    ("-1 3 * * *", NUMBERS), ("0 3 * * 0\n", NUMBERS), ("0 3 * JAN *", NUMBERS), ("0 3 * * 001", NUMBERS),
    ("0 0 30 2 *", NEVER), ("0 0 31 4,6,9,11 *", NEVER), ("0 0 30 2 */1", NEVER),
    ("0 3 * * 0" + " " * 112, LENGTH), ("0" * 121, LENGTH),
])
def test_invalid_with_rule_and_without_value(text, rule):
    with pytest.raises(ScheduleInvalid) as raised:
        parse(text)
    assert raised.value.rule == rule
    assert raised.value.args == (rule,)
    assert str(raised.value) == rule
    assert repr(raised.value) == f"ScheduleInvalid({rule!r})"


def test_length_limit_is_120_characters():
    assert parse("0 3 * * 0" + " " * 111)  # 120 characters
    with pytest.raises(ScheduleInvalid):
        parse("0 3 * * 0" + " " * 112)


def test_every_rule_text_is_fixed():
    assert set(schedule.RULES) == RULES


def test_both_day_fields_restricted_means_or_otherwise_and():
    either = parse("0 0 10 * 5")
    assert either.day_matches(date(2026, 11, 10)) and either.day_matches(date(2026, 11, 13))
    assert not either.day_matches(date(2026, 11, 11))
    both = parse("0 0 10 * */5")  # weekday field starts with *: AND (Sunday or Friday, and the 10th)
    assert not both.day_matches(date(2026, 11, 10))
    assert both.day_matches(date(2027, 1, 10))
    sunday = parse("0 3 * * 7")
    assert sunday.day_matches(date(2026, 11, 8)) and not sunday.day_matches(date(2026, 11, 9))
    assert parse("0 3 * 2 *").day_matches(date(2027, 2, 1)) and not parse("0 3 * 2 *").day_matches(date(2027, 3, 1))


# SCH2 next slot

START = utc(2026, 11, 6, 10)


@pytest.mark.parametrize("text, expected", [
    ("0 3 * * *", utc(2026, 11, 7, 2)),  # default: daily 03:00 Europe/Berlin
    ("0 3 * * 0", utc(2026, 11, 8, 2)),
    ("30 5 * * *", utc(2026, 11, 7, 4, 30)),
    ("0 0 31 * *", utc(2026, 12, 30, 23)),
    ("0 0 29 2 *", utc(2028, 2, 28, 23)),
    ("0 0 10 * 5", utc(2026, 11, 9, 23)),
    ("0 0 10 * */5", utc(2027, 1, 9, 23)),
    ("0 0 1 1 *", utc(2026, 12, 31, 23)),
])
def test_next_after(text, expected):
    assert parse(text).next_after(START) == expected


def test_next_after_is_strictly_later_and_utc():
    daily = parse("0 3 * * *")
    slot = daily.next_after(START)
    assert slot.tzinfo is UTC
    assert daily.next_after(slot) == slot + timedelta(days=1)
    assert daily.next_after(slot - timedelta(seconds=1)) == slot


def test_next_after_over_the_year_end():
    assert parse("0 0 1 1 *").next_after(utc(2026, 12, 31, 23)) == utc(2027, 12, 31, 23)


def test_next_after_accepts_any_time_zone():
    from upb_sync_core.events.times import BERLIN

    assert parse("0 3 * * *").next_after(datetime(2026, 11, 7, 2, 59, tzinfo=BERLIN)) == utc(2026, 11, 7, 2)


def test_next_after_without_time_zone_is_rejected():
    with pytest.raises(ValueError):
        parse("0 3 * * *").next_after(datetime(2026, 11, 7))


def test_count_between_hourly_over_a_week():
    hourly = parse("0 * * * *")
    assert hourly.count_between(START, START + timedelta(days=7)) == 168
    assert hourly.count_between(START, START) == 0
    assert hourly.count_between(utc(2026, 11, 6, 9), utc(2026, 11, 6, 10)) == 1  # (start, end]


def test_count_between_is_bounded():
    assert parse("0 * * * *").count_between(START, START + timedelta(days=3650)) == 10_000


def test_worst_valid_case_is_fast():
    worst = parse("0 23 29 2 */7")  # Sunday, 29 February: years apart
    begin = time.perf_counter()
    slot = worst.next_after(START)
    assert time.perf_counter() - begin < 0.05
    assert slot == utc(2032, 2, 29, 22)


# SCH3 daylight saving time Europe/Berlin

def test_end_of_summer_time():
    day = utc(2026, 10, 24, 12)
    assert parse("0 3 * * 0").next_after(day) == utc(2026, 10, 25, 2)
    twice = parse("30 2 * * *")
    assert twice.next_after(day) == utc(2026, 10, 25, 0, 30)  # only the first 02:30
    assert twice.next_after(utc(2026, 10, 25, 0, 30)) == utc(2026, 10, 26, 1, 30)
    hourly = parse("0 * * * *")
    slots = [hourly.next_after(utc(2026, 10, 24, 22, 30))]
    for _ in range(3):
        slots.append(hourly.next_after(slots[-1]))
    assert slots == [utc(2026, 10, 24, 23), utc(2026, 10, 25, 0), utc(2026, 10, 25, 2), utc(2026, 10, 25, 3)]


def test_start_of_summer_time():
    day = utc(2027, 3, 27, 12)
    assert parse("0 3 * * 0").next_after(day) == utc(2027, 3, 28, 1)
    assert parse("30 2 * * *").next_after(day) == utc(2027, 3, 29, 0, 30)  # no 02:30 on 28 March
    hourly = parse("0 * * * *")
    first = hourly.next_after(utc(2027, 3, 27, 23, 30))
    assert first == utc(2027, 3, 28, 0)  # 01:00 CET
    assert hourly.next_after(first) == utc(2027, 3, 28, 1)  # 03:00 CEST
    missing = parse("0 2 28 3 *")
    assert missing.next_after(day) == utc(2028, 3, 28, 0)  # 2027 the day loses 02:00, 2028 has it
