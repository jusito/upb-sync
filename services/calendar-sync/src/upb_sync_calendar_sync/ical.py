"""Event → one VCALENDAR with one VEVENT (plan calendar-sync §5; D99, D104; RFC 5545, RFC 4791 §4.1).

Serialized by hand, deterministic up to DTSTAMP and LAST-MODIFIED. Text comes only from fields the sync
wrote under its register and with the link rule (`title`, `location`, `url`, manifest names and URLs) and from
fixed German labels (D89); never from `raw_text`, `related` or source IDs.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from upb_sync_core.events.model import Date, Event, EventType, Source, Subsource, TimePoint, Unknown
from upb_sync_core.events.times import BERLIN
from upb_sync_core.output import links
from upb_sync_core.secret.register import SecretRegister

DOMAIN = "upb-sync-calendar-v1"  # D104 hash domain, project name after D128 (D147)
UID_SUFFIX = "@upb-sync"
PRODID = "-//upb-sync//calendar-sync//EN"
MAX_BODY = 64 * 1024
TZID = "Europe/Berlin"
# EU rule since 1996: DAYLIGHT from the last Sunday in March 02:00 (+0100 → +0200), STANDARD from the last
# Sunday in October 03:00 (+0200 → +0100).
VTIMEZONE = (
    "BEGIN:VTIMEZONE\r\nTZID:Europe/Berlin\r\n"
    "BEGIN:DAYLIGHT\r\nTZOFFSETFROM:+0100\r\nTZOFFSETTO:+0200\r\nTZNAME:CEST\r\nDTSTART:19700329T020000\r\n"
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU\r\nEND:DAYLIGHT\r\n"
    "BEGIN:STANDARD\r\nTZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100\r\nTZNAME:CET\r\nDTSTART:19701025T030000\r\n"
    "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU\r\nEND:STANDARD\r\n"
    "END:VTIMEZONE\r\n"
)
TYPES = {
    EventType.SUBMISSION: "Abgabe", EventType.OPENS: "Öffnet", EventType.CLOSES: "Schließt",
    EventType.CUTOFF: "Letzte Abgabemöglichkeit", EventType.START: "Beginn", EventType.EXAM: "Prüfung",
    EventType.COURSE_EVENT: "Veranstaltung", EventType.REGISTRATION: "Anmeldung",
    EventType.DEREGISTRATION: "Abmeldung", EventType.LECTURE_PERIOD: "Vorlesungszeit",
    EventType.SEMESTER: "Semester", EventType.OTHER: "Sonstiges", EventType.GRADING_OPENS: "Bewertung öffnet",
    EventType.GRADING_CLOSES: "Bewertung schließt", EventType.LECTURE_FREE: "Vorlesungsfrei",
}
SOURCES = {Source.PANDA: "PANDA", Source.PAUL: "PAUL", Source.UNI_WEB: "Uni-Web", Source.RULES: "Regel (unverbindlich)"}
CAVEATS = {"cutoff-date-unclear": "Stichtag unklar", "id-provisional": "ID vorläufig"}
# Plan calendar-tweaks §3.1 (D340, D343, D344, D350): busy only for these as a time point with a duration; deadlines
# are a point in time; phases an all-day bar.
APPOINTMENTS = frozenset({EventType.COURSE_EVENT, EventType.EXAM, EventType.START, EventType.OTHER})
DEADLINES = frozenset({EventType.SUBMISSION, EventType.OPENS, EventType.CLOSES, EventType.CUTOFF,
                       EventType.GRADING_OPENS, EventType.GRADING_CLOSES})
# Plan env-options §C (D588): the side of a PANDA activity event, from the types `events.panda` gives it: `open`,
# `opensubmission`, `openassessment`, "Anmeldebeginn" and "startet" open or begin something; `close`,
# `closesubmission`, `closeassessment`, "fällig", "schließt" and the cut-off date end it.
OPENING = frozenset({EventType.OPENS, EventType.START, EventType.GRADING_OPENS})
CLOSING = frozenset({EventType.CLOSES, EventType.SUBMISSION, EventType.CUTOFF, EventType.GRADING_CLOSES})
PHASES = frozenset({EventType.REGISTRATION, EventType.DEREGISTRATION})
MARKERS = {"begin": "Vorlesungsbeginn", "end": "Vorlesungsende"}  # D341: fixed titles of the two markers
CANCELED = "CANCELED"  # the first description line of a marked resource, spelled as the user wrote it (D312, F-CC3)
_COURSE_KEY = re.compile(r"course-([1-9][0-9]{0,17})")
_TIMETABLE_KEY = re.compile(r"timetable-.+")
_STAMP = re.compile(rb"^(?:DTSTAMP|LAST-MODIFIED)[:;][^\r\n]*\r\n", re.M)


@dataclass(frozen=True)
class Item:
    name: str  # resource name `<32 hex>.ics`
    key: str
    body: bytes
    sha256: str


def is_timetable_key(key: str) -> bool:
    return _TIMETABLE_KEY.fullmatch(key) is not None


def is_session(key: str, event: Event) -> bool:
    """A session of the PAUL timetable (plan env-options §B; the export and the month view write the same events)."""
    return is_timetable_key(key) and event.source == Source.PAUL and Subsource.PAUL_ICS in event.subsources \
        and event.type == EventType.COURSE_EVENT


def deadline_hidden(mode: str, key: str, event: Event) -> bool:
    """CALENDAR_DEADLINES (plan env-options §C): only an event of a PANDA activity in a course store has a side;
    `start` hides the closing side, `end` the opening side, `off` both."""
    if _COURSE_KEY.fullmatch(key) is None or event.source != Source.PANDA:
        return False
    return event.type in CLOSING and mode in ("start", "off") or event.type in OPENING and mode in ("end", "off")


def item_name(key: str, event_id: str) -> str:
    """32 lowercase hex digits; unique per calendar because IDs are only unique per inventory (D104)."""
    return hashlib.sha256(f"{DOMAIN}\0{key}\0{event_id}".encode("utf-8")).hexdigest()[:32]


def marker_name(key: str, event_id: str, part: str) -> str:
    """A marker of the lecture period (plan calendar-tweaks §3.2, D341): `part` is `begin` or `end`; a third NUL
    keeps it apart from `item_name`."""
    return hashlib.sha256(f"{DOMAIN}\0{key}\0{event_id}\0{part}".encode("utf-8")).hexdigest()[:32]


def event_names(key: str, event_id: str) -> set[str]:
    """The three possible resource names of an event, whatever its type (plan calendar-tweaks §3.2, §3.3)."""
    return {item_name(key, event_id) + ".ics", *(marker_name(key, event_id, p) + ".ics" for p in MARKERS)}


def content_sha256(body: bytes) -> str:
    """SHA-256 of the body without DTSTAMP and LAST-MODIFIED (plan §6.4)."""
    return hashlib.sha256(_STAMP.sub(b"", body)).hexdigest()


def escape(text: str) -> str:
    """RFC 5545 §3.3.11 TEXT; CR and LF become `\\n`."""
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return text.replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n")


def fold(line: str) -> str:
    """At most 75 octets per line, never inside a UTF-8 character (RFC 5545 §3.1)."""
    out, current, size = [], "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > 75:
            out.append(current)
            current, size = " ", 1
        current += char
        size += width
    out.append(current)
    return "\r\n".join(out) + "\r\n"


def _last_sunday(year: int, month: int) -> date:
    day = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return day - timedelta(days=(day.weekday() + 1) % 7)


def rule_offset(local: datetime) -> timedelta:
    """Offset the fixed VTIMEZONE gives a naive local time; a doubled hour means the first occurrence."""
    year = local.year
    begin = datetime.combine(_last_sunday(year, 3), datetime.min.time()).replace(hour=3)
    end = datetime.combine(_last_sunday(year, 10), datetime.min.time()).replace(hour=3)
    return timedelta(hours=2) if begin <= local < end else timedelta(hours=1)


def _date_time(dt: datetime) -> str:
    """Local time with TZID when the fixed VTIMEZONE means the same instant, otherwise UTC (before 1996, or the
    second occurrence of a doubled hour)."""
    local = dt.astimezone(BERLIN).replace(tzinfo=None, fold=0)
    if local - rule_offset(local) == dt.astimezone(UTC).replace(tzinfo=None):
        return f";TZID={TZID}:{local:%Y%m%dT%H%M%S}"
    return f":{dt.astimezone(UTC):%Y%m%dT%H%M%SZ}"


def local_text(dt: datetime) -> str:
    """`TT.MM.JJJJ hh:mm` in Europe/Berlin (plan calendar-tweaks §3.1)."""
    return f"{dt.astimezone(BERLIN):%d.%m.%Y %H:%M}"


def _days(time: TimePoint | Date) -> tuple[date, date]:
    """First and last day in Europe/Berlin; without an end (or an end before the start) the first day."""
    if isinstance(time, Date):
        return time.start, max(time.finish, time.start)
    first = time.start.astimezone(BERLIN).date()
    return first, max(time.finish.astimezone(BERLIN).date(), first) if time.finish is not None else first


def _period(time: TimePoint) -> str:
    if time.finish is None:
        return f"Ab: {local_text(time.start)}"
    return f"Zeitraum: {local_text(time.start)} – {local_text(time.finish)}"


@dataclass(frozen=True)
class Names:
    """Names and links from the manifest (state.json `manifest`); only the parts the calendar uses."""

    courses: dict  # id → {"path", "url"}
    activities: dict  # id → {"url"}

    def course_name(self, course_id) -> str | None:
        entry = self.courses.get(str(course_id)) if course_id is not None else None
        return entry["path"].rsplit("/", 1)[-1] if entry else None


def _url(event: Event, names: Names, register: SecretRegister) -> str | None:
    candidates = [event.url]
    if event.activity is not None:
        candidates.append((names.activities.get(str(event.activity)) or {}).get("url"))
    if event.course is not None:
        candidates.append((names.courses.get(str(event.course)) or {}).get("url"))
    for url in candidates:
        if url:
            return url if links.canonical(url, register) == url else None
    return None


def _course_id(key: str, event: Event) -> int | None:
    m = _COURSE_KEY.fullmatch(key)
    return int(m.group(1)) if m else event.course


def body(key: str, event: Event, names: Names, register: SecretRegister, now: datetime, *,
         marked: bool = False, part: str | None = None) -> bytes | None:
    """The resource body, or None when the event has no point in time (`unknown`) or exceeds 64 KiB. `marked`: the
    sync defers its deletion (plan calendar-confirmation §5.2; D312): `STATUS:CANCELLED` instead of any other
    status and the first description line `CANCELED`; an unmarked body stays byte-equal to the one before. `part`:
    one marker of a lecture period (`begin`, `end`; plan calendar-tweaks §3.1), one free day with a fixed title."""
    if isinstance(event.time, Unknown):
        return None
    name = item_name(key, event.id) if part is None else marker_name(key, event.id, part)
    course = _course_id(key, event)
    course_name = names.course_name(course)
    summary = f"{course_name}: {event.title}" if _COURSE_KEY.fullmatch(key) and course_name else event.title
    if part is not None:
        summary = MARKERS[part]
    if key.startswith("general-"):
        category = "Allgemein"
    elif key.startswith("timetable-"):
        category = "Stundenplan"
    else:
        category = course_name or f"Kurs {course}"
    url = _url(event, names, register)
    stamp = f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}"
    lines = ["BEGIN:VEVENT", f"UID:{name}{UID_SUFFIX}", f"DTSTAMP:{stamp}", f"LAST-MODIFIED:{stamp}"]
    time = event.time
    period = None
    lasting = isinstance(time, TimePoint) and time.finish is not None and \
        time.finish.astimezone(UTC) > time.start.astimezone(UTC)
    busy = lasting and event.type in APPOINTMENTS
    if part is not None:
        first, last = _days(time)
        day = first if part == "begin" else last
        lines.append(f"DTSTART;VALUE=DATE:{day:%Y%m%d}")
        lines.append(f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}")
        period = f"Zeitraum: {first:%d.%m.%Y} – {last:%d.%m.%Y}"
    elif event.type in PHASES or isinstance(time, Date):
        first, last = _days(time)
        lines.append(f"DTSTART;VALUE=DATE:{first:%Y%m%d}")
        lines.append(f"DTEND;VALUE=DATE:{last + timedelta(days=1):%Y%m%d}")
        if isinstance(time, TimePoint):
            period = _period(time)
    else:
        lines.append(f"DTSTART{_date_time(time.start)}")
        if lasting and event.type not in DEADLINES:
            lines.append(f"DTEND{_date_time(time.finish)}")
    lines.append(f"SUMMARY:{escape(summary)}")
    lines.append(f"CATEGORIES:{escape(category)}")
    if event.location:
        lines.append(f"LOCATION:{escape(event.location)}")
    if url:
        lines.append(f"URL:{url}")
    description = [CANCELED] if marked else []
    description.append(f"Art: {TYPES[event.type]}")
    if period:
        description.append(period)
    if course_name:
        description.append(f"Kurs: {course_name}")
    description.append(f"Quelle: {SOURCES[event.source]}")
    description += [f"Vorbehalt: {CAVEATS[c]}" for c in sorted(event.caveats)]
    if isinstance(time, TimePoint) and time.ambiguous:
        description.append("Hinweis: Uhrzeit in der Zeitumstellung mehrdeutig")
    if url:
        description.append(f"Link: {url}")
    lines.append(f"DESCRIPTION:{escape(chr(10).join(description))}")
    if marked:
        lines.append("STATUS:CANCELLED")  # RFC 5545 §3.8.1.11, at most once per component
    elif not event.binding:
        lines.append("STATUS:TENTATIVE")
    lines.append("TRANSP:OPAQUE" if busy else "TRANSP:TRANSPARENT")  # always explicit: RFC 5545 default is OPAQUE
    lines.append("END:VEVENT")
    text = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + fold(f"PRODID:{PRODID}") + "CALSCALE:GREGORIAN\r\n" + VTIMEZONE
            + "".join(fold(line) for line in lines) + "END:VCALENDAR\r\n")
    payload = text.encode("utf-8")
    return payload if len(payload) <= MAX_BODY else None


class SecretInBody(Exception):
    """The body contains a registered secret: no PUT (`secret_in_output`, plan §5)."""


def item(key: str, event: Event, names: Names, register: SecretRegister, now: datetime, *,
         marked: bool = False, part: str | None = None) -> Item | None:
    """None: skipped (`items_skipped`); SecretInBody: never sent."""
    payload = body(key, event, names, register, now, marked=marked, part=part)
    if payload is None:
        return None
    if register.contains(payload):
        raise SecretInBody
    name = item_name(key, event.id) if part is None else marker_name(key, event.id, part)
    return Item(name + ".ics", key, payload, content_sha256(payload))


def items(key: str, event: Event, names: Names, register: SecretRegister, now: datetime, *,
          marked: bool = False) -> list[Item] | None:
    """The resources of one event (plan calendar-tweaks §3.1, D341): none for a semester, the two markers for a
    lecture period, otherwise one. None: skipped (`items_skipped`); SecretInBody: never sent."""
    if event.type == EventType.SEMESTER:
        return []
    found = [item(key, event, names, register, now, marked=marked, part=part)
             for part in (MARKERS if event.type == EventType.LECTURE_PERIOD else (None,))]
    return None if None in found else found


def mkcalendar_body(displayname: str, component: str = "VEVENT") -> bytes:
    """Fixed K2 body (plan §4 item 4): display name, only `component` (VEVENT; VTODO for the task list, plan
    calendar-confirmation §6.6), the Europe/Berlin VTIMEZONE."""
    timezone = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:" + PRODID + "\r\n" + VTIMEZONE + "END:VCALENDAR\r\n"
    timezone = timezone.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<C:mkcalendar xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav"><D:set><D:prop>'
            f'<D:displayname>{displayname}</D:displayname>'
            f'<C:supported-calendar-component-set><C:comp name="{component}"/></C:supported-calendar-component-set>'
            f'<C:calendar-timezone>{timezone}</C:calendar-timezone>'
            '</D:prop></D:set></C:mkcalendar>\n').encode("utf-8")
