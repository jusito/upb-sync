"""Cron expression of `SYNC_SCHEDULE` in Europe/Berlin (plan scheduler §3.1, D190).

Five fields minute, hour, day, month, weekday; per field a comma list of `*`, `*/n`, `a`, `a-b`, `a-b/n` with ASCII
numbers. Exactly one minute value: at most one run per hour. Day and weekday as in Vixie cron: when neither field
starts with `*`, one of them is enough, otherwise both must match. A local time that the start of summer time skips
has no slot that day; a time that the end of summer time repeats counts only the first time. Pure functions, no
dependency; errors carry a fixed English rule text, never the value.
"""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from upb_sync_core.events.times import BERLIN

MAX_LENGTH = 120
RULE_FIELDS = "must be five cron fields: minute hour day month weekday"
RULE_NUMBERS = "must use numbers, *, a-b, lists and /n within the field limits"
RULE_ONE_MINUTE = "must name exactly one minute"
RULE_NEVER = "never matches a calendar day"
RULE_LENGTH = f"must not be longer than {MAX_LENGTH} characters"
RULES = (RULE_FIELDS, RULE_NUMBERS, RULE_ONE_MINUTE, RULE_NEVER, RULE_LENGTH)

_LIMITS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
_ELEMENT = re.compile(r"(?:(\*)|([0-9]{1,2})(?:-([0-9]{1,2}))?)(?:/([0-9]{1,2}))?", re.ASCII)
_SPACE = re.compile(r"[ \t]+")
_DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)  # February with 29
_SEARCH_DAYS = 9 * 366
MAX_COUNT = 10_000


class ScheduleInvalid(Exception):
    """`rule` is one of `RULES`; the expression itself never appears."""

    def __init__(self, rule: str):
        super().__init__(rule)
        self.rule = rule


@dataclass(frozen=True)
class Schedule:
    minute: int
    hours: tuple[int, ...]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]  # 0 = Sunday
    dom_star: bool
    dow_star: bool

    def day_matches(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        dom, dow = day.day in self.days, day.isoweekday() % 7 in self.weekdays
        if not self.dom_star and not self.dow_star:
            return dom or dow
        return dom and dow

    def next_after(self, instant: datetime) -> datetime | None:
        """The first slot strictly after `instant` (with time zone), in UTC; None within nine years."""
        if instant.tzinfo is None:
            raise ValueError("instant without time zone")
        first = instant.astimezone(BERLIN).date()
        for offset in range(_SEARCH_DAYS):
            day = first + timedelta(days=offset)
            if not self.day_matches(day):
                continue
            for hour in self.hours:
                naive = datetime(day.year, day.month, day.day, hour, self.minute)
                slot = naive.replace(tzinfo=BERLIN, fold=0).astimezone(UTC)
                if slot.astimezone(BERLIN).replace(tzinfo=None) != naive:
                    continue  # skipped by the start of summer time
                if slot > instant:
                    return slot
        return None

    def count_between(self, start: datetime, end: datetime) -> int:
        """Number of slots in (start, end], at most `MAX_COUNT`."""
        count, current = 0, start
        while count < MAX_COUNT:
            current = self.next_after(current)
            if current is None or current > end:
                break
            count += 1
        return count


def _field(text: str, low: int, high: int) -> set[int]:
    values: set[int] = set()
    for element in text.split(","):
        match = _ELEMENT.fullmatch(element)
        if match is None:
            raise ScheduleInvalid(RULE_NUMBERS)
        star, first, last, step = match.groups()
        if star:
            begin, end = low, high
        else:
            begin = int(first)
            end = int(last) if last is not None else begin
            if last is None and step is not None:  # `a/n` without a range
                raise ScheduleInvalid(RULE_NUMBERS)
        n = int(step) if step is not None else 1
        if not (low <= begin <= end <= high) or n < 1:
            raise ScheduleInvalid(RULE_NUMBERS)
        values.update(range(begin, end + 1, n))
    return values


def _possible(days: set[int], months: set[int]) -> bool:
    return any(d <= _DAYS_IN_MONTH[m - 1] for m in months for d in days)


def parse(text: str) -> Schedule:
    if len(text) > MAX_LENGTH:
        raise ScheduleInvalid(RULE_LENGTH)
    parts = _SPACE.split(text.strip(" \t"))
    if len(parts) != 5:
        raise ScheduleInvalid(RULE_FIELDS)
    minutes, hours, days, months, weekdays = (_field(p, *limits) for p, limits in zip(parts, _LIMITS))
    if len(minutes) != 1:
        raise ScheduleInvalid(RULE_ONE_MINUTE)
    dom_star, dow_star = parts[2].startswith("*"), parts[4].startswith("*")
    if not dom_star and dow_star and not _possible(days, months):
        raise ScheduleInvalid(RULE_NEVER)
    weekdays = {0 if w == 7 else w for w in weekdays}
    return Schedule(minute=minutes.pop(), hours=tuple(sorted(hours)), days=frozenset(days),
                    months=frozenset(months), weekdays=frozenset(weekdays), dom_star=dom_star, dow_star=dow_star)
