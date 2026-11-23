"""Offline mapping of the PANDA data read by B; no requests."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from upb_sync_core.storage.storage import SecretInOutput
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import Area, AreaStatus
from upb_sync_core.events import ids
from upb_sync_core.events.coverage import WHOLE, Activities, ics_window, month_intervals
from upb_sync_core.events.ics import IcsInvalid, read as read_ics
from upb_sync_core.events.model import (Date, Source, Subsource, Event, EventType, Unknown,
                                      TimePoint, Attribution)
from upb_sync_core.events.times import from_local_time, from_unix, from_utc
from upb_sync_core.events.semester import SemesterBoundary, semester_of
from upb_sync_core.output import views
from upb_sync_core.events.store import Inventory, read, write
from upb_sync_core.events.merge import Resolution, check_executable, merge
from upb_sync_core.moodle_text import plain_text


EVENTS = 'events.json'
EVENTS_MD = 'events.md'
TIMETABLE = 'timetable.json'
GENERAL = 'general'


class Page(StrEnum):
    COURSE = 'course'
    ASSIGNMENT = 'assignment'


@dataclass(frozen=True)
class ActivityDate:
    cmid: int
    module_name: str
    page: Page
    activity_name: str
    label: str
    val: str


@dataclass(frozen=True)
class CourseEventsRaw:
    course: int
    complete: bool
    cmids: frozenset[int]
    assignment_pages: frozenset[int]
    profile_timezone: str
    payload: tuple[ActivityDate, ...]
    fetched: datetime


@dataclass(frozen=True)
class PandaEventsRaw:
    ics: bytes | None
    ics_fetched: datetime
    months: Mapping[tuple[int,int], Mapping] | None
    months_fetched: datetime
    courses: tuple[CourseEventsRaw, ...]


@dataclass(frozen=True)
class PandaDestinations:
    courses: Mapping[int, Path]
    short_name: Mapping[str,int]
    boundaries: tuple[SemesterBoundary, ...] = ()


@dataclass(frozen=True)
class Projection:
    events: tuple[Event, ...]
    warnings: tuple[ErrorCode, ...] = ()
    complete: bool = True
    unknown_labels: tuple[tuple[int, str], ...] = ()  # (cmid, module) per date line with an unknown label (D571)


def _event(id, subsources, title, time, fetch, **kwargs):
    return Event(id,Source.PANDA,frozenset({subsources}),kwargs.pop('type',EventType.OTHER),
                  title,time,True,kwargs.pop('attribution',Attribution.OPEN),fetch,**kwargs)


def _ics_time(property):
    if property.parameter == {'VALUE':'DATE'}:
        if not re.fullmatch(r'[0-9]{8}',property.val):
            raise IcsInvalid('ICS date')
        return datetime.strptime(property.val,'%Y%m%d').date()
    if property.parameter or not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z',property.val):
        raise IcsInvalid('ICS UTC')
    return datetime.strptime(property.val,'%Y%m%dT%H%M%SZ').replace(tzinfo=UTC)


def build_ics(payload, fetched, short_names):
    result, seen = [], set()
    try:
        calendar = read_ics(payload)
        for event in calendar.components:
            if event.name != 'VEVENT' or event.components:
                raise IcsInvalid('PANDA component')
            uid = event.one('UID').val
            if not (match := re.fullmatch(r'([0-9]{1,18})@panda\.uni-paderborn\.de',uid)) or uid in seen:
                raise IcsInvalid('PANDA-UID')
            seen.add(uid)
            start = _ics_time(event.one('DTSTART'))
            end_property = event.one('DTEND',required=False)
            finish = _ics_time(end_property) if end_property else None
            if type(start) is date:
                if finish is not None and (type(finish) is not date or finish <= start):
                    raise IcsInvalid('ICS date end')
                time = Date(start,finish-timedelta(days=1) if finish else start)
            else:
                if finish is not None and (type(finish) is not datetime or finish < start):
                    raise IcsInvalid('ICS time end')
                time = TimePoint(from_utc(start).start,from_utc(finish).start if finish and finish != start else None)
            # D572: RFC 5545 first, then exactly one HTML level (`&amp\;` → `&amp;` → `&`); the course list is plain too
            category = event.one('CATEGORIES',required=False)
            course = short_names.get(plain_text(category.text)) if category else None
            result.append(_event(ids.panda_event(int(match[1])),Subsource.PANDA_ICS,
                plain_text(event.one('SUMMARY').text),time,fetched,course=course,
                url=f'https://panda.uni-paderborn.de/course/view.php?id={course}' if course else None))
        return tuple(result)
    except (ValueError, TypeError, OverflowError) as exc:
        raise IcsInvalid('PANDA-ICS') from exc


_EVENT_TYPE = {'open':EventType.OPENS,'close':EventType.CLOSES,
              'opensubmission':EventType.OPENS,'closesubmission':EventType.SUBMISSION,
              'openassessment':EventType.GRADING_OPENS,'closeassessment':EventType.GRADING_CLOSES}


def _event_type(module_name, eventtype):
    if module_name == 'assign' and eventtype == 'due':
        return EventType.SUBMISSION
    if eventtype in ('open','close') or module_name == 'workshop':
        return _EVENT_TYPE.get(eventtype,EventType.OTHER)
    return EventType.OTHER


def _cmid(url, module_name):
    if not isinstance(url,str) or not module_name:
        return None
    try:
        u = urlsplit(url)
        values = parse_qs(u.query).get('id',[])
        if u.hostname != 'panda.uni-paderborn.de' or u.path != f'/mod/{module_name}/view.php' or len(values) != 1 \
                or not re.fullmatch(r'[0-9]{1,18}',values[0]):
            return None
        cmid = int(values[0])
        return cmid if cmid > 0 else None
    except ValueError:
        return None


def build_month(unparsed, fetched):
    result = {}
    try:
        if not isinstance(unparsed, Mapping) or not isinstance(unparsed['weeks'],list):
            raise ValueError('month structure')
        for week in unparsed['weeks']:
            if not isinstance(week['days'],list):
                raise ValueError('day structure')
            for tag in week['days']:
                if not isinstance(tag['events'],list):
                    raise ValueError('event structure')
                for e in tag['events']:
                    id = ids.panda_event(e['id'])
                    if type(e['timestart']) is not int or type(e['timeduration']) is not int or e['timeduration'] < 0 \
                            or not isinstance(e['name'],str) or not isinstance(e['eventtype'],str):
                        raise ValueError('event fields')
                    module_name = e.get('modulename','')
                    if not isinstance(module_name,str):
                        raise ValueError('module')
                    course = e.get('course')
                    if course is not None:
                        if not isinstance(course,Mapping) or type(course['id']) is not int or course['id'] < 0:
                            raise ValueError('course')
                        course = course['id'] if course['id'] > 1 else None
                    activity = _cmid(e.get('url'),module_name)
                    start = from_unix(e['timestart']).start
                    finish = from_unix(e['timestart']+e['timeduration']).start if e['timeduration'] else None
                    url = f'https://panda.uni-paderborn.de/mod/{module_name}/view.php?id={activity}' if activity \
                        else f'https://panda.uni-paderborn.de/course/view.php?id={course}' if course else None
                    t = _event(id,Subsource.PANDA_MONTH_VIEW,plain_text(e['name']),TimePoint(start,finish),fetched,
                        type=_event_type(module_name,e['eventtype']),course=course,activity=activity,url=url,
                        attribution=Attribution.SAFE if not module_name or (course and activity) else Attribution.OPEN)
                    if id in result and result[id] != t:
                        raise ValueError('contradicting event ID')
                    result[id] = t
        return tuple(result.values())
    except (KeyError,TypeError,AttributeError,OverflowError,OSError) as exc:
        raise ValueError('month view unknown') from exc


# Moodle 4.5 modules and those seen on PANDA (plan moodle-coverage §5.3, D244): only these name a module in the log.
KNOWN_MODULES = frozenset({'assign', 'bigbluebuttonbn', 'book', 'chat', 'choice', 'data', 'feedback', 'folder', 'forum',
                           'glossary', 'h5pactivity', 'imscp', 'label', 'lesson', 'lti', 'page', 'quiz', 'resource',
                           'scorm', 'subsection', 'survey', 'url', 'wiki', 'workshop', 'vimp', 'zoom', 'grouptool'})
_LABELS = {
    'öffnet':EventType.OPENS,'geöffnet':EventType.OPENS,'opens':EventType.OPENS,'opened':EventType.OPENS,
    'fällig':EventType.SUBMISSION,'due':EventType.SUBMISSION,'schließt':EventType.CLOSES,'geschlossen':EventType.CLOSES,
    'closes':EventType.CLOSES,'closed':EventType.CLOSES,
}
_MODULE_LABELS = {
    'assign': {'letzte abgabemöglichkeit':EventType.CUTOFF,'cut-off date':EventType.CUTOFF},
    # Moodle 4.5 switches to the past tense once a date has passed (`mod/workshop/classes/dates.php`, D568).
    'workshop': {'abgaben öffnen':EventType.OPENS,'submissions open':EventType.OPENS,
        'abgaben geöffnet':EventType.OPENS,'submissions opened':EventType.OPENS,
        'abgaben schließen':EventType.SUBMISSION,'submissions close':EventType.SUBMISSION,
        'abgaben geschlossen':EventType.SUBMISSION,'submissions closed':EventType.SUBMISSION,
        'beurteilungen öffnen':EventType.GRADING_OPENS,'assessments open':EventType.GRADING_OPENS,
        'beurteilungen geöffnet':EventType.GRADING_OPENS,'assessments opened':EventType.GRADING_OPENS,
        'beurteilungen schließen':EventType.GRADING_CLOSES,'assessments close':EventType.GRADING_CLOSES,
        'beurteilungen geschlossen':EventType.GRADING_CLOSES,'assessments closed':EventType.GRADING_CLOSES},
    'grouptool': {'anmeldebeginn':EventType.OPENS,'registration starts':EventType.OPENS,
        'anmeldeende':EventType.CLOSES,'registration ends':EventType.CLOSES},
    'zoom': {'startet':EventType.START,'starts':EventType.START},
}
_MONTHS = dict(zip(('januar','februar','märz','april','mai','juni','juli','august','september',
                   'oktober','november','dezember'),range(1,13)))
_MONTHS.update(zip(('january','february','march','april','may','june','july','august','september',
                   'october','november','december'),range(1,13)))


def _html_time(text):
    match = re.fullmatch(r'(?:[^,]+,\s*)?([0-9]{1,2})\.?\s+([^\W\d_]+)\s+([0-9]{4})(?:,?\s+([0-9]{1,2}):([0-9]{2}))?',text.strip())
    if not match:
        return Unknown(text)
    tag,month,year,hour,minute = match.groups()
    try:
        date_value = date(int(year),_MONTHS[month.casefold()],int(tag))
        return from_local_time(datetime(date_value.year,date_value.month,date_value.day,int(hour),int(minute)),text) \
            if hour is not None else Date(date_value,date_value,text)
    except (ValueError,KeyError):
        return Unknown(text)


def build_activity_data(unparsed):
    events, warnings, unknown = [], set(), []
    complete = unparsed.complete
    for date_value in unparsed.payload:
        label = date_value.label.strip().rstrip(':').lower()
        type = _MODULE_LABELS.get(date_value.module_name,{}).get(label,_LABELS.get(label))
        if type is None:
            warnings.add(ErrorCode.EVENT_LABEL_UNKNOWN)
            unknown.append((date_value.cmid,date_value.module_name))
            complete = False
            continue
        if unparsed.profile_timezone not in ('Europa/Berlin','Europe/Berlin'):
            time = Unknown(date_value.val)
            warnings.add(ErrorCode.TIMEZONE_UNKNOWN)
            complete = False
        else:
            time = _html_time(date_value.val)
            if isinstance(time,Unknown):
                warnings.add(ErrorCode.DATE_UNREADABLE)
        subsource = Subsource.PANDA_ASSIGNMENT_PAGE if date_value.page == Page.ASSIGNMENT else Subsource.PANDA_HTML
        events.append(_event(ids.panda_cm(date_value.cmid,type),subsource,date_value.activity_name,time,unparsed.fetched,
            type=type,course=unparsed.course,activity=date_value.cmid,attribution=Attribution.SAFE,
            url=f'https://panda.uni-paderborn.de/mod/{date_value.module_name}/view.php?id={date_value.cmid}'))
    return Projection(tuple(events),tuple(sorted(warnings)),complete,tuple(unknown))


def _simultaneous(a,b):
    if type(a) is not type(b):
        return False
    if isinstance(a,TimePoint):
        return (a.start.astimezone(UTC),a.finish.astimezone(UTC) if a.finish else None) == \
               (b.start.astimezone(UTC),b.finish.astimezone(UTC) if b.finish else None)
    if isinstance(a,Date):
        return (a.start,a.finish) == (b.start,b.finish)
    return a == b


def join(ics, months, html, inventory):
    """Joins source data; the inventory contains only events that are to be kept."""
    delivered = {t.id:t for t in ics}
    warnings = set()
    for t in months:
        if t.id in delivered:
            i = delivered[t.id]
            t = replace(t,title=i.title,time=i.time,subsources=i.subsources|t.subsources)
        delivered[t.id] = t
    # Events that were not delivered may still take HTML data, e.g. outside the window.
    candidates = {t.id:t for t in inventory if t.id.startswith('panda:event:')}
    candidates.update(delivered)
    html_groups = {}
    for t in html:
        if t.id in html_groups:
            old = html_groups[t.id]
            if not _simultaneous(old.time,t.time):
                warnings.add(ErrorCode.EVENT_TIME_DEVIATION)
            winner = t if Subsource.PANDA_ASSIGNMENT_PAGE in t.subsources else old
            t = replace(winner,subsources=old.subsources|t.subsources)
        html_groups[t.id] = t
    for t in html_groups.values():
        matching = [e for e in candidates.values() if e.activity == t.activity and e.type == t.type]
        if matching:
            if len(matching)>1:
                warnings.add(ErrorCode.EVENT_AMBIGUOUS)
            equal = [e for e in matching if _simultaneous(e.time,t.time)]
            event = min(equal or matching,key=lambda e:int(e.id.rsplit(':',1)[1]))
            if not _simultaneous(event.time,t.time):
                warnings.add(ErrorCode.EVENT_TIME_DEVIATION)
            event = replace(event,subsources=event.subsources|t.subsources,fetched=max(t.fetched,event.fetched))
            delivered[event.id] = event
            candidates[event.id] = event
        else:
            delivered[t.id] = t
    return Projection(tuple(delivered.values()),tuple(sorted(warnings)))


@dataclass(frozen=True)
class FilePlan:
    path: Path
    inventory: Inventory
    new: tuple[Event, ...]
    coverage: Mapping
    html: tuple[Event, ...] = ()


@dataclass(frozen=True)
class PandaPlan:
    files: Mapping[str, FilePlan]
    complete: frozenset[Subsource]
    areas: tuple[Area, ...]
    fetches: Mapping[str, tuple[Subsource, dict]]
    metrics: Mapping[Subsource, int]


def _iso(dt):
    return dt.astimezone(UTC).isoformat().replace('+00:00','Z')


def _fetch(time, intervals):
    return {'fetched':_iso(time),'from':_iso(min(i.from_ for i in intervals)),
            'until':_iso(max(i.until for i in intervals))}


def prepare_panda(environment, unparsed, destinations, *, now):
    """Reads and plans; changes neither payload data nor state."""
    storage = environment.storage
    files = {f'course-{course}':dir/EVENTS for course,dir in destinations.courses.items()}
    # Existing general files belong to the run; excluded courses do not.
    for path in (storage.root/'data').glob(f'*/{GENERAL}/{EVENTS}'):
        entry_key = f'general-{path.parent.parent.name}'
        if re.fullmatch(r'general-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})',entry_key):
            files[entry_key] = path
    for path in (storage.root/'state'/'events').glob('general-*.json'):
        if re.fullmatch(r'general-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})',path.stem):
            sem = path.stem.removeprefix('general-')
            files.setdefault(path.stem,storage.root/'data'/sem/GENERAL/EVENTS)
    inventories = {s:read(storage,s,p) for s,p in files.items()}
    areas, full, fetches, metrics = [], set(), {}, {}
    ics, months, html, course_coverage = (), [], [], {}
    warnings, unknown_labels = set(), []
    try:
        if unparsed.ics is None:
            raise IcsInvalid('ICS missing')
        ics = build_ics(unparsed.ics,unparsed.ics_fetched,destinations.short_name)
        full.add(Subsource.PANDA_ICS)
        fetches['panda-ics'] = (Subsource.PANDA_ICS,_fetch(unparsed.ics_fetched,ics_window(unparsed.ics_fetched)))
        areas.append(Area('panda:events-ics',AreaStatus.COMPLETE))
    except IcsInvalid:
        warnings.add(ErrorCode.ICS_INVALID)
        areas.append(Area('panda:events-ics',AreaStatus.INCOMPLETE,ErrorCode.ICS_INVALID))
    metrics[Subsource.PANDA_ICS] = len(ics)
    months_ok = bool(unparsed.months)
    was_read = []
    if unparsed.months is not None:
        for month, payload in sorted(unparsed.months.items()):
            try:
                month_intervals([month])  # also validate the month key
                months.extend(build_month(payload,unparsed.months_fetched))
                was_read.append(month)
            except ValueError:
                months_ok = False
    if months_ok:
        # An event can occur on several days or in several months.
        deduplicated = {}
        for t in months:
            if t.id in deduplicated and deduplicated[t.id] != t:
                months_ok = False
            deduplicated[t.id] = t
        months = list(deduplicated.values())
    if months_ok:
        full.add(Subsource.PANDA_MONTH_VIEW)
        fetches['panda-month-view'] = (Subsource.PANDA_MONTH_VIEW,_fetch(unparsed.months_fetched,month_intervals(was_read)))
        areas.append(Area('panda:events-month-view',AreaStatus.COMPLETE))
    else:
        warnings.add(ErrorCode.MONTH_VIEW_UNKNOWN)
        areas.append(Area('panda:events-month-view',AreaStatus.INCOMPLETE,ErrorCode.MONTH_VIEW_UNKNOWN))
    metrics[Subsource.PANDA_MONTH_VIEW] = len({t.id for t in months})
    for course in unparsed.courses:
        if course.course not in destinations.courses:
            continue
        r = build_activity_data(course)
        html.extend(r.events)
        warnings.update(r.warnings)
        unknown_labels.extend((course.course,cmid,module) for cmid,module in r.unknown_labels)
        if r.complete:
            full.update({Subsource.PANDA_HTML,Subsource.PANDA_ASSIGNMENT_PAGE})
            old = inventories[f'course-{course.course}'].events
            vanished = {t.activity for t in old if t.activity is not None} - course.cmids
            course_coverage[course.course] = {
                Subsource.PANDA_HTML:WHOLE,
                Subsource.PANDA_ASSIGNMENT_PAGE:Activities(course.assignment_pages|frozenset(vanished))}
            fetches[f'panda-html:{course.course}'] = (Subsource.PANDA_HTML,{'fetched':_iso(course.fetched)})
        error = next((f for f in r.warnings if f in (ErrorCode.TIMEZONE_UNKNOWN,ErrorCode.EVENT_LABEL_UNKNOWN)),None)
        areas.append(Area(f'panda:events-html:{course.course}',
            AreaStatus.COMPLETE if r.complete else AreaStatus.INCOMPLETE,error))
    for source in (Subsource.PANDA_HTML,Subsource.PANDA_ASSIGNMENT_PAGE):
        metrics[source] = sum(source in t.subsources for t in html)
    # HTML stays raw: current and kept events must compete together for the time match.
    connected = join(ics,months,(),())
    warnings.update(connected.warnings)
    delivered = {}
    for t in connected.events:
        if t.course is not None:
            if t.course not in destinations.courses:
                continue
            entry_key = f'course-{t.course}'
        else:
            if isinstance(t.time,Unknown):
                continue  # HTML without a time is always assigned to a course.
            date_value = t.time.start.date() if isinstance(t.time,TimePoint) else t.time.start
            sem = semester_of(date_value,destinations.boundaries)
            entry_key = f'general-{sem}'
            if entry_key not in files:
                files[entry_key] = storage.root/'data'/sem/GENERAL/EVENTS
                inventories[entry_key] = read(storage,entry_key,files[entry_key])
        delivered.setdefault(entry_key,[]).append(t)
    plan_files = {}
    html_per_file = {}
    for event in html:
        html_per_file.setdefault(f'course-{event.course}',[]).append(event)
    for entry_key,path in sorted(files.items()):
        coverage = {}
        if Subsource.PANDA_ICS in full:
            coverage[Subsource.PANDA_ICS] = ics_window(unparsed.ics_fetched)
        if Subsource.PANDA_MONTH_VIEW in full:
            coverage[Subsource.PANDA_MONTH_VIEW] = month_intervals(was_read)
        if entry_key.startswith('course-'):
            coverage.update(course_coverage.get(int(entry_key.removeprefix('course-')),{}))
        plan_files[entry_key] = FilePlan(path,inventories[entry_key],tuple(delivered.get(entry_key,())),
                                           coverage,tuple(html_per_file.get(entry_key,())))
        if inventories[entry_key].status == 'locked':
            areas.append(Area(f'panda:events-inventory:{entry_key}',AreaStatus.INCOMPLETE,
                                    ErrorCode.EVENTS_INVENTORY_INVALID))
    for error in sorted(warnings):
        if error == ErrorCode.EVENT_LABEL_UNKNOWN:  # logged below per date line (D571)
            continue
        environment.log.event(level='error' if error in (ErrorCode.ICS_INVALID,ErrorCode.MONTH_VIEW_UNKNOWN,
            ErrorCode.TIMEZONE_UNKNOWN) else 'warning',source='panda',error=error,
            location='upb_sync_core.events.panda:prepare_panda')
    # D571: one line per unknown date line, value-free: course, cmid and the module name, never the label text.
    for course,cmid,module in unknown_labels:
        environment.log.event(level='warning',source='panda',error=ErrorCode.EVENT_LABEL_UNKNOWN,ids=[course,cmid],
            location='upb_sync_core.events.panda:prepare_panda',
            comparison=module if module in KNOWN_MODULES else 'other')
    return PandaPlan(plan_files,frozenset(full),tuple(areas),fetches,metrics)


def _join_kept_events(plan, delete, executable=None):
    destinations = {t.id:s for s,d in plan.files.items() for t in d.inventory.events}
    destinations.update({t.id:s for s,d in plan.files.items() for t in d.html})
    destinations.update({t.id:s for s,d in plan.files.items() for t in d.new})
    delivered = [t for d in plan.files.values() for t in d.new]
    kept = [t for s,d in plan.files.items() for t in merge(
        d.inventory.events,d.new,{h:a for h,a in d.coverage.items() if h in delete},
        executable=None if executable is None else executable.get(s,frozenset())).events]
    connected = join(delivered,(),[t for d in plan.files.values() for t in d.html],kept)
    new = {}
    for event in connected.events:
        new.setdefault(destinations[event.id],[]).append(event)
    return {s:replace(d,new=tuple(new.get(s,()))) for s,d in plan.files.items()},connected.warnings



# Log metric per subsource (plan english-contracts §4.4): the Subsource value stays (state.json),
# the metric name is fixed here.
_METRICS = {Subsource.PANDA_ICS: 'events_panda_ics', Subsource.PANDA_MONTH_VIEW: 'events_panda_month_view',
            Subsource.PANDA_HTML: 'events_panda_html', Subsource.PANDA_ASSIGNMENT_PAGE: 'events_panda_assignment_page'}

def _events_md(environment, state, course, path, events):
    """`events.md` beside the course's events.json, with the same completeness (plan readability §6.4)."""
    manifest = state.manifest
    fullname = manifest['courses'].get(str(course),{}).get('fullname',str(course))
    names = {int(k):a['name'] for k,a in manifest['activities'].items() if a['course'] == course}
    text = views.events_md(fullname,events,names)
    environment.storage.put(path.parent/EVENTS_MD,None if text is None else text.encode())


def resolve_panda(plan, delete, executable=None):
    """Target state of every store that is not locked, without writing (plan deletion §3.5, DS-R8, DS-R9): the HTML
    join with the kept events, phase 1 (replacements, moved events kept in their old store via `protected`) and
    phase 2 (the old copies of moved events whose target store is not locked). Returns (store → Resolution,
    warnings)."""
    check_executable(plan, executable)
    files,warnings = _join_kept_events(plan,delete,executable)
    owner = {t.id:s for s,d in files.items() for t in d.new}
    moodle_events = {t.id:t for d in files.values() for t in d.new if t.id.startswith('panda:event:')}
    phase_one, replaced = {}, {}
    for entry_key,d in files.items():
        if d.inventory.status == 'locked':
            continue
        coverage = {h:a for h,a in d.coverage.items() if h in delete}
        superseded = frozenset(t.id for t in d.inventory.events if t.id.startswith('panda:cm:') and any(
            e.activity == t.activity and e.type == t.type and e.subsources & delete
            for e in d.new if e.id.startswith('panda:event:')))
        # Globally delivered IDs are kept until all replacement targets have been secured successfully.
        protected = tuple(t for t in d.inventory.events if t.id in owner and owner[t.id] != entry_key)
        new = (*d.new,*protected)
        phase_one[entry_key] = merge(d.inventory.events,new,coverage,superseded,
                                     None if executable is None else executable[entry_key]).events
        replaced[entry_key] = superseded
    result = {}
    for entry_key,events in phase_one.items():
        superseded = frozenset(t.id for t in events if t.id in moodle_events
            and owner[t.id] != entry_key and moodle_events[t.id].subsources & delete
            and files[owner[t.id]].inventory.status != 'locked')
        final = merge(events,[],{},superseded).events if superseded else events
        result[entry_key] = Resolution(events,final,replaced[entry_key]|superseded)
    return result,warnings


def write_panda(environment, plan, state, *, complete, delete=frozenset(), executable=None):
    """First secure the replacement in all files, then clean up across files.

    `executable` (plan deletion §3.5): store → IDs the deletion phase releases; None before it (the write of the
    source, which logs warnings and metrics; the second write of the deletion phase does not)."""
    if not complete <= plan.complete or not delete <= complete:
        raise ValueError('deletion or completeness release')
    resolution,warnings = resolve_panda(plan,delete,executable)
    if executable is None:
        for error in warnings:
            environment.log.event(level='warning',source='panda',error=error,
                                 location='upb_sync_core.events.panda:write_panda')
    areas = []
    for area in plan.areas:
        source = { 'panda:events-ics':Subsource.PANDA_ICS,
                   'panda:events-month-view':Subsource.PANDA_MONTH_VIEW }.get(area.name)
        if area.name.startswith('panda:events-html:'):
            source = Subsource.PANDA_HTML
        # H4 can withdraw read completeness after preparation.
        if area.status is AreaStatus.COMPLETE and source is not None and source not in complete:
            area = replace(area,status=AreaStatus.INCOMPLETE)
        areas.append(area)
    try:
        for entry_key,r in resolution.items():
            write(environment.storage,environment.register,entry_key,plan.files[entry_key].path,r.phase_one)
            state.retired_stores.pop(entry_key,None)  # written again: no longer removed on purpose (D289)
        # Phase 2 starts only after every unblocked file succeeded in phase 1.
        for entry_key,r in resolution.items():
            if r.final != r.phase_one:
                write(environment.storage,environment.register,entry_key,plan.files[entry_key].path,r.final)
        for entry_key,r in resolution.items():
            if entry_key.startswith('course-'):
                _events_md(environment,state,int(entry_key.removeprefix('course-')),plan.files[entry_key].path,
                           r.final)
    except (OSError,SecretInOutput):
        environment.log.event(level='error',source='panda',error=ErrorCode.INTERNAL_ERROR,
                             location='upb_sync_core.events.panda:write_panda')
        return [*areas,Area('panda:events-write',AreaStatus.INCOMPLETE,ErrorCode.INTERNAL_ERROR)]
    for key,(subsource,fetch) in plan.fetches.items():
        if subsource in complete:
            state.fetches[key] = dict(fetch)
    if executable is None:
        for subsource,val in plan.metrics.items():
            environment.log.event(level='info',source='panda',metric=_METRICS[subsource],value=val)
    return areas
