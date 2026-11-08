"""Tasks (VTODO) of the task list `UPB Sync Aufgaben` (plan calendar-confirmation §6; D313, D314, D316, D322, D323).

A task follows only from the event store and lives as long as its due event (review round 1, CCS-R2): per course
store and activity with a due event whose URL names the module `assign`, `quiz` or `workshop`, at most one task. The
manifest adds only the activity name and `submitted`, the reviews `finished`. Serialized by hand like the events
(`ical`), deterministic up to DTSTAMP, LAST-MODIFIED and, before the start, the prefix of option B.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime, time

from upb_sync_core.events.model import Date, Event, EventType, TimePoint, Unknown
from upb_sync_core.events.times import BERLIN, sort_key
from upb_sync_core.output import links
from upb_sync_core.secret.register import SecretRegister
from upb_sync_calendar_sync import ical
from upb_sync_calendar_sync.ical import Names

DOMAIN = "upb-sync-tasks-v1"  # another hash domain than the events (§6.2)
_COURSE_KEY = re.compile(r"course-([1-9][0-9]{0,17})")
_URL = re.compile(r"https://panda\.uni-paderborn\.de/mod/(assign|quiz|workshop)/view\.php\?id=([1-9][0-9]{0,17})")
DUE = {"assign": (EventType.SUBMISSION, EventType.CLOSES), "quiz": (EventType.CLOSES,),
       "workshop": (EventType.SUBMISSION,)}
DUE_TYPES = frozenset({"submission", "closes"})  # D1t: only a tombstone of these deletes a task (CCS-R5)
KINDS = {"assign": "Aufgabe", "quiz": "Test", "workshop": "Workshop-Abgabe"}


@dataclass(frozen=True)
class Task:
    key: str
    cmid: int
    module: str
    due: Event
    start: Event | None
    name: str  # activity name of the manifest, else the title of the due event
    completed: str | None  # UTC `YYYY-MM-DDThh:mm:00Z` (D323)
    marked: bool  # its due event is marked (§5.1)


def task_name(key: str, cmid: int) -> str:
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
    return found


def _instant(event: Event) -> datetime:
    when = event.time
    if isinstance(when, Date):
        return datetime.combine(when.start, time(), BERLIN).astimezone(UTC)
    return when.start.astimezone(UTC)


def _before_start(task: Task, now: datetime) -> bool:
    return task.start is not None and now.astimezone(UTC) < _instant(task.start)


def started(found: dict, now: datetime) -> list[str]:
    """Option B (D316): names of the tasks whose start is reached; part of the digest of a tick."""
    return sorted(task_name(t.key, t.cmid) for t in found.values() if t.start is not None and not _before_start(t, now))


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


def body(task: Task, names: Names, register: SecretRegister, now: datetime) -> bytes | None:
    """The resource body, or None when it exceeds 64 KiB."""
    name = task_name(task.key, task.cmid)
    course = int(_COURSE_KEY.fullmatch(task.key).group(1))
    course_name = names.course_name(course)
    summary = f"{course_name}: {task.name}" if course_name else task.name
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
    lines.append(f"CATEGORIES:{ical.escape(course_name or f'Kurs {course}')}")
    if url:
        lines.append(f"URL:{url}")
    description = [ical.CANCELED] if task.marked else []
    if task.start is not None:
        description.append(_start_line(task.start))
    description.append(f"Art: {KINDS[task.module]}")
    if course_name:
        description.append(f"Kurs: {course_name}")
    description.append("Quelle: PANDA")
    if isinstance(task.due.time, TimePoint) and task.due.time.ambiguous:
        description.append("Hinweis: Uhrzeit in der Zeitumstellung mehrdeutig")
    if url:
        description.append(f"Link: {url}")
    lines.append(f"DESCRIPTION:{ical.escape(chr(10).join(description))}")
    lines.append("STATUS:" + ("CANCELLED" if task.marked else "COMPLETED" if task.completed else "NEEDS-ACTION"))
    if task.completed:
        lines.append(f"COMPLETED:{datetime.strptime(task.completed, '%Y-%m-%dT%H:%M:%SZ'):%Y%m%dT%H%M%SZ}")
        lines.append("PERCENT-COMPLETE:100")
    lines.append("END:VTODO")
    text = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + ical.fold(f"PRODID:{ical.PRODID}") + "CALSCALE:GREGORIAN\r\n"
            + ical.VTIMEZONE + "".join(ical.fold(line) for line in lines) + "END:VCALENDAR\r\n")
    payload = text.encode("utf-8")
    return payload if len(payload) <= ical.MAX_BODY else None


def _start_day(event: Event) -> str:
    when = event.time
    day = when.start if isinstance(when, Date) else when.start.astimezone(BERLIN)
    return f"{day:%d.%m.}"


def item(task: Task, names: Names, register: SecretRegister, now: datetime) -> ical.Item | None:
    """None: skipped (`tasks_skipped`); ical.SecretInBody: never sent."""
    payload = body(task, names, register, now)
    if payload is None:
        return None
    if register.contains(payload):
        raise ical.SecretInBody
    return ical.Item(task_name(task.key, task.cmid) + ".ics", task.key, payload, ical.content_sha256(payload))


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
    return found
