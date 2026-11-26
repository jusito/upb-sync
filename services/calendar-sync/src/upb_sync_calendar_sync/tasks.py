"""Tasks (VTODO) of the task list `UPB Sync Aufgaben` (plan calendar-confirmation §6; D313, D314, D316, D322, D323).

A task follows only from the event store and lives as long as its due event (review round 1, CCS-R2): per course
store and activity with a due event whose URL names the module `assign`, `quiz` or `workshop`, at most one task. The
manifest adds only the activity name and `submitted`, the reviews `finished`. Per general store every registration
phase with a point in time is a task as well (plan calendar-tweaks §4; D343, D348), due at the end of the phase. Per
timetable store, PAUL course (session title) and ISO week with a session that is not cancelled there is a review task
(plan env-options §A; D587): all day, Monday to Sunday, content only from course and week. Serialized by hand like the events
(`ical`), deterministic up to DTSTAMP, LAST-MODIFIED and, before the start, the prefix of option B.
"""

import hashlib
import re
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta

from upb_sync_core.events import ics as rfc5545
from upb_sync_core.events.model import Date, Event, EventType, TimePoint, Unknown
from upb_sync_core.events.times import BERLIN, sort_key
from upb_sync_core.output import links
from upb_sync_core.secret.register import SecretRegister
from upb_sync_calendar_sync import ical
from upb_sync_calendar_sync.ical import Names

DOMAIN = "upb-sync-tasks-v1"  # another hash domain than the events (§6.2)
_COURSE_KEY = re.compile(r"course-([1-9][0-9]{0,17})")
_GENERAL_KEY = re.compile(r"general-.+")
REVIEW = "review"  # the module of a review task
BLANK = {"caveats": frozenset(), "location": None, "url": None}  # what a review task takes from no session
CANCELED_LOCATION = "Termin entfällt"  # how the PAUL export marks a cancelled session (plan paul-timetable-fallback)
_URL = re.compile(r"https://panda\.uni-paderborn\.de/mod/(assign|quiz|workshop)/view\.php\?id=([1-9][0-9]{0,17})")
DUE = {"assign": (EventType.SUBMISSION, EventType.CLOSES), "quiz": (EventType.CLOSES,),
       "workshop": (EventType.SUBMISSION,)}
DUE_TYPES = frozenset({"submission", "closes"})  # D1t: only a tombstone of these deletes a task (CCS-R5)
ALARM_HOUR = time(8)  # a date without a time counts as 08:00 Europe/Berlin for reminders (D347 (1), F-CT3)
DEFAULT_REMINDER_DAYS = 1  # CALENDAR_REMINDER_DAYS: one reminder this many days before the due time; 0 = none
KINDS = {"assign": "Aufgabe", "quiz": "Test", "workshop": "Workshop-Abgabe", "registration": "Anmeldung",
         REVIEW: "Nacharbeiten"}


@dataclass(frozen=True)
class Task:
    key: str
    cmid: int | str  # the activity; for a registration phase the event ID (always with `:`, a cmid never)
    module: str  # `assign`, `quiz`, `workshop`, or `registration` for a phase of a general store
    due: Event
    start: Event | None
    name: str  # activity name of the manifest, else the title of the due event
    completed: str | None  # UTC `YYYY-MM-DDThh:mm:00Z` (D323)
    marked: bool  # its due event is marked (§5.1)


def task_name(key: str, cmid: int | str) -> str:
    return hashlib.sha256(f"{DOMAIN}\0{key}\0{cmid}".encode("utf-8")).hexdigest()[:32]


def _module(event: Event) -> str | None:
    m = _URL.fullmatch(event.url or "")
    return m.group(1) if m and int(m.group(2)) == event.activity else None


def derive(inventories: dict, names: Names, finished: dict, marked: frozenset) -> dict[tuple[str, int], Task]:
    """(key, cmid) → task for every course store and activity with a due event that has a point in time."""
    found = {}
    for key in sorted(inventories):
        if _COURSE_KEY.fullmatch(key) is None:
            continue
        by_activity: dict[int, list[Event]] = {}
        for event in inventories[key]:
            if event.activity is not None and not isinstance(event.time, Unknown):
                by_activity.setdefault(event.activity, []).append(event)
        for cmid, events in sorted(by_activity.items()):
            events = sorted(events, key=sort_key)  # the earliest of a type counts (D322)
            modules = {_module(e) for e in events if e.type in DUE_TYPES} - {None}
            if len(modules) != 1:
                continue
            (module,) = modules
            due = next((e for t in DUE[module] for e in events if e.type == t and _module(e) == module), None)
            if due is None:
                continue
            start = next((e for e in events if e.type == EventType.OPENS), None)
            entry = names.activities.get(str(cmid)) or {}
            completed = None
            if module == "assign":
                completed = entry.get("submitted")
            elif module == "quiz" and finished.get(cmid):
                completed = finished[cmid][0]
            found[(key, cmid)] = Task(key, cmid, module, due, start, entry.get("name") or due.title, completed,
                                      (key, due.id) in marked)
    for key in sorted(inventories):
        if _GENERAL_KEY.fullmatch(key) is None:
            continue
        for event in inventories[key]:
            if event.type == EventType.REGISTRATION and not isinstance(event.time, Unknown):
                found[(key, event.id)] = _phase(key, event, (key, event.id) in marked)
    for key in sorted(inventories):
        if ical.is_timetable_key(key):
            found.update(_reviews(key, inventories[key]))
    return found


def is_review_key(key: str) -> bool:
    """Only review tasks have a timetable store as their key."""
    return ical.is_timetable_key(key)


def _reviews(key: str, events) -> dict[tuple[str, str], Task]:
    """Plan env-options §A: one task per (title, ISO week in Europe/Berlin) with a PAUL ICS session that is not
    cancelled; the due event is a stand-in of such a session with the Sunday, the start event one with the Monday, no
    location, URL or caveat, so that nothing but course and week reaches the body."""
    weeks = {}
    for event in events:
        if not ical.is_session(key, event) or isinstance(event.time, Unknown) or event.location == CANCELED_LOCATION:
            continue
        when = event.time
        day = when.start if isinstance(when, Date) else when.start.astimezone(BERLIN).date()
        year, week, _ = day.isocalendar()
        weeks.setdefault((event.title, year, week), event)
    found = {}
    for (title, year, week), event in sorted(weeks.items(), key=lambda item: item[0]):
        monday = date.fromisocalendar(year, week, 1)
        sunday = monday + timedelta(days=6)
        plain = replace(event, **BLANK)
        cmid = f"{REVIEW}:{hashlib.sha256(title.encode('utf-8')).hexdigest()[:16]}:{year}-W{week:02d}"
        found[(key, cmid)] = Task(key, cmid, REVIEW, replace(plain, time=Date(sunday, sunday)),
                                  replace(plain, time=Date(monday, monday)), f"Nacharbeiten: {title} (KW {week})",
                                  None, False)
    return found


def _phase(key: str, event: Event, marked: bool) -> Task:
    """A registration phase: due at its end (else its start), begins at its start (plan calendar-tweaks §4.2); the
    due and start events carry one point in time each, so the PANDA helpers below apply unchanged."""
    when = event.time
    if isinstance(when, Date):
        due, start = Date(when.finish, when.finish), Date(when.start, when.start)
    else:
        due = TimePoint(when.finish or when.start, None, when.ambiguous)
        start = TimePoint(when.start)
    return Task(key, event.id, "registration", replace(event, time=due), replace(event, time=start), event.title,
                None, marked)


def _instant(event: Event) -> datetime:
    when = event.time
    if isinstance(when, Date):
        return datetime.combine(when.start, time(), BERLIN).astimezone(UTC)
    return when.start.astimezone(UTC)


def _before_start(task: Task, now: datetime) -> bool:
    """Not for a review task: its content must not change when its week begins (the user's tick, D314)."""
    return task.module != REVIEW and task.start is not None and now.astimezone(UTC) < _instant(task.start)


def started(found: dict, now: datetime) -> list[str]:
    """Option B (D316): names of the tasks whose start is reached; part of the digest of a tick."""
    return sorted(task_name(t.key, t.cmid) for t in found.values()
                  if t.module != REVIEW and t.start is not None and not _before_start(t, now))


def alarms(task: Task, days: int = DEFAULT_REMINDER_DAYS) -> list[datetime]:
    """The one reminder of the rule, whatever the clock (plan env-options §E; D589, replaces D345 and D347): only an
    open task, `days` days before the due time F (UTC); a date without a time counts as 08:00 Europe/Berlin on the
    day `days` before, a point in time as F − days × 24 h. 0: none; a review task never has one."""
    if task.marked or task.completed or task.module == REVIEW or days == 0:
        return []
    when = task.due.time
    if isinstance(when, Date):
        return [datetime.combine(when.finish - timedelta(days=days), ALARM_HOUR, BERLIN).astimezone(UTC)]
    return [when.start.astimezone(UTC) - timedelta(days=days)]


def _value(event: Event, *, due: bool) -> str:
    """`;TZID=…:` or `:…Z` for a point in time, `;VALUE=DATE:` for a date (the due day is the inclusive end)."""
    when = event.time
    if isinstance(when, Date):
        return f";VALUE=DATE:{(when.finish if due else when.start):%Y%m%d}"
    return ical._date_time(when.start)


def _start_line(event: Event) -> str:
    when = event.time
    if isinstance(when, Date):
        return f"Ab: {when.start:%d.%m.%Y}"
    return f"Ab: {when.start.astimezone(BERLIN):%d.%m.%Y %H:%M}"


def body(task: Task, names: Names, register: SecretRegister, now: datetime, *, every_alarm: bool = False,
         reminder_days: int = DEFAULT_REMINDER_DAYS) -> bytes | None:
    """The resource body, or None when it exceeds 64 KiB. It holds only the reminders after `now`; `every_alarm`:
    all of them, the comparison form of the hash (plan calendar-tweaks §6.3, D347 (5))."""
    name = task_name(task.key, task.cmid)
    course_key = _COURSE_KEY.fullmatch(task.key)
    course = int(course_key.group(1)) if course_key else None
    course_name = names.course_name(course) if course_key else None
    summary = f"{course_name}: {task.name}" if course_name else task.name
    reminder = summary  # the reminder text: the title without the prefix of option B
    if _before_start(task, now):
        summary = f"[ab {_start_day(task.start)}] " + summary
    url = task.due.url if task.due.url and links.canonical(task.due.url, register) == task.due.url else None
    stamp = f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}"
    lines = ["BEGIN:VTODO", f"UID:{name}{ical.UID_SUFFIX}", f"DTSTAMP:{stamp}", f"LAST-MODIFIED:{stamp}"]
    due = _value(task.due, due=True)
    if task.start is not None:
        start = _value(task.start, due=False)
        # RFC 5545 §3.8.2.3: the same value type, both local or both UTC, and earlier than DUE
        (start_form, _, start_value), (due_form, _, due_value) = start.partition(":"), due.partition(":")
        if start_form == due_form and start_value < due_value:
            lines.append(f"DTSTART{start}")
    lines.append(f"DUE{due}")
    lines.append(f"SUMMARY:{ical.escape(summary)}")
    category = (course_name or f"Kurs {course}") if course_key else "Stundenplan" if task.module == REVIEW \
        else "Allgemein"
    lines.append(f"CATEGORIES:{ical.escape(category)}")
    if url:
        lines.append(f"URL:{url}")
    description = [ical.CANCELED] if task.marked else []
    if task.start is not None and task.module != REVIEW:
        description.append(_start_line(task.start))
    description.append(f"Art: {KINDS[task.module]}")
    if course_name:
        description.append(f"Kurs: {course_name}")
    if task.module == REVIEW:
        monday, sunday = task.start.time.start, task.due.time.start
        description += [f"Kurs: {task.due.title}",
                        f"Woche: KW {monday.isocalendar().week} ({monday:%d.%m.}–{sunday:%d.%m.%Y})"]
    description.append(f"Quelle: {ical.SOURCES[task.due.source]}")
    description += [f"Vorbehalt: {ical.CAVEATS[c]}" for c in sorted(task.due.caveats)]
    if isinstance(task.due.time, TimePoint) and task.due.time.ambiguous:
        description.append("Hinweis: Uhrzeit in der Zeitumstellung mehrdeutig")
    if url:
        description.append(f"Link: {url}")
    lines.append(f"DESCRIPTION:{ical.escape(chr(10).join(description))}")
    lines.append("STATUS:" + ("CANCELLED" if task.marked else "COMPLETED" if task.completed else "NEEDS-ACTION"))
    if task.completed:
        lines.append(f"COMPLETED:{datetime.strptime(task.completed, '%Y-%m-%dT%H:%M:%SZ'):%Y%m%dT%H%M%SZ}")
        lines.append("PERCENT-COMPLETE:100")
    for instant in alarms(task, reminder_days):
        if every_alarm or instant > now.astimezone(UTC):  # RFC 5545 §3.6.6, §3.8.6.3: absolute in UTC (D346)
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER;VALUE=DATE-TIME:{instant:%Y%m%dT%H%M%SZ}",
                      f"DESCRIPTION:{ical.escape(reminder)}", "END:VALARM"]
    lines.append("END:VTODO")
    text = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + ical.fold(f"PRODID:{ical.PRODID}") + "CALSCALE:GREGORIAN\r\n"
            + ical.VTIMEZONE + "".join(ical.fold(line) for line in lines) + "END:VCALENDAR\r\n")
    payload = text.encode("utf-8")
    return payload if len(payload) <= ical.MAX_BODY else None


def _start_day(event: Event) -> str:
    when = event.time
    day = when.start if isinstance(when, Date) else when.start.astimezone(BERLIN)
    return f"{day:%d.%m.}"


def item(task: Task, names: Names, register: SecretRegister, now: datetime, *,
         reminder_days: int = DEFAULT_REMINDER_DAYS) -> ical.Item | None:
    """None: skipped (`tasks_skipped`); ical.SecretInBody: never sent. The hash is the one of the body with every
    reminder, so a reminder that passes changes nothing and sends nothing (D347 (5))."""
    payload = body(task, names, register, now, reminder_days=reminder_days)
    compared = body(task, names, register, now, every_alarm=True, reminder_days=reminder_days)
    if payload is None or compared is None:
        return None
    if register.contains(payload):
        raise ical.SecretInBody
    return ical.Item(task_name(task.key, task.cmid) + ".ics", task.key, payload, ical.content_sha256(compared))


OPEN = b"\r\nSTATUS:NEEDS-ACTION\r\n"  # in the body of a task that nobody has completed
_STAMP = re.compile(r"[0-9]{8}T[0-9]{6}Z")
_ALARM = re.compile(rb"BEGIN:VALARM\r\n.*?END:VALARM\r\n", re.DOTALL)


def checkmark(server: bytes, now: datetime) -> str | None:
    """The user's checkmark in the server's version of a task (D592): the COMPLETED time `YYYYMMDDTHHMMSSZ` of the
    version, `now` when it has none (or none we could read); None when the version is not completed. ValueError when
    the reply is no VCALENDAR with exactly one VTODO as RFC 5545 reads it (empty, HTML, broken, wrongly nested, a
    property twice): it says nothing about the checkmark (KC-R1)."""
    todos = [c for c in rfc5545.read(server).components if c.name == "VTODO"]  # IcsInvalid is a ValueError
    if len(todos) != 1:
        raise ValueError("not exactly one VTODO")
    status, completed = todos[0].one("STATUS", required=False), todos[0].one("COMPLETED", required=False)
    if status is None or status.val.upper() != "COMPLETED":
        return None
    if completed is not None and _STAMP.fullmatch(completed.val):
        return completed.val
    return f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}"


def with_checkmark(body: bytes, completed: str) -> bytes:
    """Our body of an open task, completed at `completed` the way the rule of D314 writes it: STATUS, COMPLETED and
    PERCENT-COMPLETE, and no reminder (`alarms`: only an open task has one). Other bodies stay as they are."""
    if OPEN not in body:
        return body
    return _ALARM.sub(b"", body).replace(
        OPEN, f"\r\nSTATUS:COMPLETED\r\nCOMPLETED:{completed}\r\nPERCENT-COMPLETE:100\r\n".encode(), 1)


def released(tombstones: dict, stores: dict, derivable: set) -> set[str]:
    """D1t: a tombstone of a due event (`submission`, `closes`) with activity c in a present, valid store (`stores`:
    key → events) that no longer holds the ID, no task (key, c) derivable any more, and no due event of c left in the
    store, whatever its time (code review round 1, CCI-R1: D3 never reaches a task). Tombstones of other events
    never delete a task."""
    found = set()
    for key, removed in tombstones.items():
        if key not in stores or _COURSE_KEY.fullmatch(key) is None:
            continue
        held = {e.id for e in stores[key]}
        due_left = {e.activity for e in stores[key] if e.type in DUE_TYPES and e.activity is not None}
        for event_id, entry in removed.items():
            cmid = entry["activity"]
            if entry["type"] in DUE_TYPES and cmid is not None and event_id not in held \
                    and (key, cmid) not in derivable and cmid not in due_left:
                found.add(task_name(key, cmid) + ".ics")
    for key, removed in tombstones.items():  # registration tasks (plan calendar-tweaks §4.3 (1))
        if key in stores and _GENERAL_KEY.fullmatch(key):
            held = {e.id for e in stores[key]}
            found |= {task_name(key, i) + ".ics" for i in removed if i not in held and (key, i) not in derivable}
    return found


def without_task(stores: dict, derivable: set) -> set[str]:
    """Plan calendar-tweaks §4.3 (3): the names of events of valid general stores (`stores`: key → events) that give
    no task in this round (time `unknown`, another type); also with an invalid tombstone file (D7)."""
    return {task_name(key, e.id) + ".ics" for key, events in stores.items() if _GENERAL_KEY.fullmatch(key)
            for e in events if (key, e.id) not in derivable}
