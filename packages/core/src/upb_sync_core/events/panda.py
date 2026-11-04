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
from upb_sync_core.events.store import Inventory, read, write
from upb_sync_core.events.merge import merge


class Page(StrEnum):
    COURSE = 'kurs'
    ASSIGNMENT = 'aufgabe'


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
    kurs: int
    complete: bool
    cmids: frozenset[int]
    assignment_pages: frozenset[int]
    profile_timezone: str
    payload: tuple[ActivityDate, ...]
    abgerufen: datetime


@dataclass(frozen=True)
class PandaEventsRaw:
    ics: bytes | None
    ics_fetched: datetime
    months: Mapping[tuple[int,int], Mapping] | None
    months_fetched: datetime
    kurse: tuple[CourseEventsRaw, ...]


@dataclass(frozen=True)
class PandaDestinations:
    kurse: Mapping[int, Path]
    short_name: Mapping[str,int]
    boundaries: tuple[SemesterBoundary, ...] = ()


@dataclass(frozen=True)
class Projection:
    cal_events: tuple[Event, ...]
    warnings: tuple[ErrorCode, ...] = ()
    complete: bool = True


def _event(id, herkunft, titel, zeit, fetch, **kwargs):
    return Event(id,Source.PANDA,frozenset({herkunft}),kwargs.pop('typ',EventType.OTHER),
                  titel,zeit,True,kwargs.pop('zuordnung',Attribution.OPEN),fetch,**kwargs)


def _ics_time(property):
    if property.parameter == {'VALUE':'DATE'}:
        if not re.fullmatch(r'[0-9]{8}',property.val):
            raise IcsInvalid('ICS-Datum')
        return datetime.strptime(property.val,'%Y%m%d').date()
    if property.parameter or not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z',property.val):
        raise IcsInvalid('ICS-UTC')
    return datetime.strptime(property.val,'%Y%m%dT%H%M%SZ').replace(tzinfo=UTC)


def build_ics(payload, abgerufen, short_names):
    result, seen = [], set()
    try:
        calendar = read_ics(payload)
        for event in calendar.components:
            if event.name != 'VEVENT' or event.components:
                raise IcsInvalid('PANDA-Komponente')
            uid = event.one('UID').val
            if not (match := re.fullmatch(r'([0-9]{1,18})@panda\.uni-paderborn\.de',uid)) or uid in seen:
                raise IcsInvalid('PANDA-UID')
            seen.add(uid)
            start = _ics_time(event.one('DTSTART'))
            end_property = event.one('DTEND',required=False)
            finish = _ics_time(end_property) if end_property else None
            if type(start) is date:
                if finish is not None and (type(finish) is not date or finish <= start):
                    raise IcsInvalid('ICS-Datumsende')
                zeit = Date(start,finish-timedelta(days=1) if finish else start)
            else:
                if finish is not None and (type(finish) is not datetime or finish < start):
                    raise IcsInvalid('ICS-Zeitende')
                zeit = TimePoint(from_utc(start).start,from_utc(finish).start if finish and finish != start else None)
            category = event.one('CATEGORIES',required=False)
            kurs = short_names.get(category.text) if category else None
            result.append(_event(ids.panda_event(int(match[1])),Subsource.PANDA_ICS,
                event.one('SUMMARY').text,zeit,abgerufen,kurs=kurs,
                url=f'https://panda.uni-paderborn.de/course/view.php?id={kurs}' if kurs else None))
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


def build_month(unparsed, abgerufen):
    result = {}
    try:
        if not isinstance(unparsed, Mapping) or not isinstance(unparsed['weeks'],list):
            raise ValueError('Monatsstruktur')
        for week in unparsed['weeks']:
            if not isinstance(week['days'],list):
                raise ValueError('Tagesstruktur')
            for tag in week['days']:
                if not isinstance(tag['events'],list):
                    raise ValueError('Eventstruktur')
                for e in tag['events']:
                    id = ids.panda_event(e['id'])
                    if type(e['timestart']) is not int or type(e['timeduration']) is not int or e['timeduration'] < 0 \
                            or not isinstance(e['name'],str) or not isinstance(e['eventtype'],str):
                        raise ValueError('Eventfelder')
                    module_name = e.get('modulename','')
                    if not isinstance(module_name,str):
                        raise ValueError('Modul')
                    kurs = e.get('course')
                    if kurs is not None:
                        if not isinstance(kurs,Mapping) or type(kurs['id']) is not int or kurs['id'] < 0:
                            raise ValueError('Kurs')
                        kurs = kurs['id'] if kurs['id'] > 1 else None
                    aktivitaet = _cmid(e.get('url'),module_name)
                    start = from_unix(e['timestart']).start
                    finish = from_unix(e['timestart']+e['timeduration']).start if e['timeduration'] else None
                    url = f'https://panda.uni-paderborn.de/mod/{module_name}/view.php?id={aktivitaet}' if aktivitaet \
                        else f'https://panda.uni-paderborn.de/course/view.php?id={kurs}' if kurs else None
                    t = _event(id,Subsource.PANDA_MONTH_VIEW,e['name'],TimePoint(start,finish),abgerufen,
                        typ=_event_type(module_name,e['eventtype']),kurs=kurs,aktivitaet=aktivitaet,url=url,
                        zuordnung=Attribution.SAFE if not module_name or (kurs and aktivitaet) else Attribution.OPEN)
                    if id in result and result[id] != t:
                        raise ValueError('Widersprüchliche Event-ID')
                    result[id] = t
        return tuple(result.values())
    except (KeyError,TypeError,AttributeError,OverflowError,OSError) as exc:
        raise ValueError('Monatsansicht unbekannt') from exc


_LABELS = {
    'öffnet':EventType.OPENS,'geöffnet':EventType.OPENS,'opens':EventType.OPENS,'opened':EventType.OPENS,
    'fällig':EventType.SUBMISSION,'due':EventType.SUBMISSION,'schließt':EventType.CLOSES,'geschlossen':EventType.CLOSES,
    'closes':EventType.CLOSES,'closed':EventType.CLOSES,
}
_MODULE_LABELS = {
    'assign': {'letzte abgabemöglichkeit':EventType.CUTOFF,'cut-off date':EventType.CUTOFF},
    'workshop': {'abgaben öffnen':EventType.OPENS,'submissions open':EventType.OPENS,
        'abgaben schließen':EventType.SUBMISSION,'submissions close':EventType.SUBMISSION,
        'beurteilungen öffnen':EventType.GRADING_OPENS,'assessments open':EventType.GRADING_OPENS,
        'beurteilungen schließen':EventType.GRADING_CLOSES,'assessments close':EventType.GRADING_CLOSES},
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
    cal_events, warnings = [], set()
    complete = unparsed.complete
    for date_value in unparsed.payload:
        label = date_value.label.strip().rstrip(':').casefold()
        typ = _MODULE_LABELS.get(date_value.module_name,{}).get(label,_LABELS.get(label))
        if typ is None:
            warnings.add(ErrorCode.EVENT_LABEL_UNKNOWN)
            complete = False
            continue
        if unparsed.profile_timezone not in ('Europa/Berlin','Europe/Berlin'):
            zeit = Unknown(date_value.val)
            warnings.add(ErrorCode.TIMEZONE_UNKNOWN)
            complete = False
        else:
            zeit = _html_time(date_value.val)
            if isinstance(zeit,Unknown):
                warnings.add(ErrorCode.DATE_UNREADABLE)
        subsource = Subsource.PANDA_ASSIGNMENT_PAGE if date_value.page == Page.ASSIGNMENT else Subsource.PANDA_HTML
        cal_events.append(_event(ids.panda_cm(date_value.cmid,typ),subsource,date_value.activity_name,zeit,unparsed.abgerufen,
            typ=typ,kurs=unparsed.kurs,aktivitaet=date_value.cmid,zuordnung=Attribution.SAFE,
            url=f'https://panda.uni-paderborn.de/mod/{date_value.module_name}/view.php?id={date_value.cmid}'))
    return Projection(tuple(cal_events),tuple(sorted(warnings)),complete)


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
            t = replace(t,titel=i.titel,zeit=i.zeit,herkunft=i.herkunft|t.herkunft)
        delivered[t.id] = t
    # Events that were not delivered may still take HTML data, e.g. outside the window.
    candidates = {t.id:t for t in inventory if t.id.startswith('panda:event:')}
    candidates.update(delivered)
    html_groups = {}
    for t in html:
        if t.id in html_groups:
            old = html_groups[t.id]
            if not _simultaneous(old.zeit,t.zeit):
                warnings.add(ErrorCode.EVENT_TIME_DEVIATION)
            winner = t if Subsource.PANDA_ASSIGNMENT_PAGE in t.herkunft else old
            t = replace(winner,herkunft=old.herkunft|t.herkunft)
        html_groups[t.id] = t
    for t in html_groups.values():
        matching = [e for e in candidates.values() if e.aktivitaet == t.aktivitaet and e.typ == t.typ]
        if matching:
            if len(matching)>1:
                warnings.add(ErrorCode.EVENT_AMBIGUOUS)
            equal = [e for e in matching if _simultaneous(e.zeit,t.zeit)]
            event = min(equal or matching,key=lambda e:int(e.id.rsplit(':',1)[1]))
            if not _simultaneous(event.zeit,t.zeit):
                warnings.add(ErrorCode.EVENT_TIME_DEVIATION)
            event = replace(event,herkunft=event.herkunft|t.herkunft,abgerufen=max(t.abgerufen,event.abgerufen))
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
    dateien: Mapping[str, FilePlan]
    complete: frozenset[Subsource]
    areas: tuple[Area, ...]
    abrufe: Mapping[str, tuple[Subsource, dict]]
    metrics: Mapping[Subsource, int]


def _iso(dt):
    return dt.astimezone(UTC).isoformat().replace('+00:00','Z')


def _fetch(zeit, intervals):
    return {'abgerufen':_iso(zeit),'von':_iso(min(i.from_ for i in intervals)),
            'bis':_iso(max(i.until for i in intervals))}


def prepare_panda(environment, unparsed, destinations, *, now):
    """Reads and plans; changes neither payload data nor state."""
    storage = environment.storage
    dateien = {f'kurs-{kurs}':dir/'termine.json' for kurs,dir in destinations.kurse.items()}
    # Existing general files belong to the run; excluded courses do not.
    for path in (storage.root/'data').glob('*/allgemein/termine.json'):
        entry_key = f'allgemein-{path.parent.parent.name}'
        if re.fullmatch(r'allgemein-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})',entry_key):
            dateien[entry_key] = path
    for path in (storage.root/'state'/'termine').glob('allgemein-*.json'):
        if re.fullmatch(r'allgemein-(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})',path.stem):
            sem = path.stem.removeprefix('allgemein-')
            dateien.setdefault(path.stem,storage.root/'data'/sem/'allgemein'/'termine.json')
    inventories = {s:read(storage,s,p) for s,p in dateien.items()}
    areas, full, abrufe, metrics = [], set(), {}, {}
    ics, months, html, course_coverage = (), [], [], {}
    warnings = set()
    try:
        if unparsed.ics is None:
            raise IcsInvalid('ICS fehlt')
        ics = build_ics(unparsed.ics,unparsed.ics_fetched,destinations.short_name)
        full.add(Subsource.PANDA_ICS)
        abrufe['panda-ics'] = (Subsource.PANDA_ICS,_fetch(unparsed.ics_fetched,ics_window(unparsed.ics_fetched)))
        areas.append(Area('panda:termine-ics',AreaStatus.COMPLETE))
    except IcsInvalid:
        warnings.add(ErrorCode.ICS_INVALID)
        areas.append(Area('panda:termine-ics',AreaStatus.INCOMPLETE,ErrorCode.ICS_INVALID))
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
        abrufe['panda-monatsansicht'] = (Subsource.PANDA_MONTH_VIEW,_fetch(unparsed.months_fetched,month_intervals(was_read)))
        areas.append(Area('panda:termine-monatsansicht',AreaStatus.COMPLETE))
    else:
        warnings.add(ErrorCode.MONTH_VIEW_UNKNOWN)
        areas.append(Area('panda:termine-monatsansicht',AreaStatus.INCOMPLETE,ErrorCode.MONTH_VIEW_UNKNOWN))
    metrics[Subsource.PANDA_MONTH_VIEW] = len({t.id for t in months})
    for kurs in unparsed.kurse:
        if kurs.kurs not in destinations.kurse:
            continue
        r = build_activity_data(kurs)
        html.extend(r.cal_events)
        warnings.update(r.warnings)
        if r.complete:
            full.update({Subsource.PANDA_HTML,Subsource.PANDA_ASSIGNMENT_PAGE})
            old = inventories[f'kurs-{kurs.kurs}'].cal_events
            vanished = {t.aktivitaet for t in old if t.aktivitaet is not None} - kurs.cmids
            course_coverage[kurs.kurs] = {
                Subsource.PANDA_HTML:WHOLE,
                Subsource.PANDA_ASSIGNMENT_PAGE:Activities(kurs.assignment_pages|frozenset(vanished))}
            abrufe[f'panda-html:{kurs.kurs}'] = (Subsource.PANDA_HTML,{'abgerufen':_iso(kurs.abgerufen)})
        error = next((f for f in r.warnings if f in (ErrorCode.TIMEZONE_UNKNOWN,ErrorCode.EVENT_LABEL_UNKNOWN)),None)
        areas.append(Area(f'panda:termine-html:{kurs.kurs}',
            AreaStatus.COMPLETE if r.complete else AreaStatus.INCOMPLETE,error))
    for quelle in (Subsource.PANDA_HTML,Subsource.PANDA_ASSIGNMENT_PAGE):
        metrics[quelle] = sum(quelle in t.herkunft for t in html)
    # HTML stays raw: current and kept events must compete together for the time match.
    connected = join(ics,months,(),())
    warnings.update(connected.warnings)
    delivered = {}
    for t in connected.cal_events:
        if t.kurs is not None:
            if t.kurs not in destinations.kurse:
                continue
            entry_key = f'kurs-{t.kurs}'
        else:
            if isinstance(t.zeit,Unknown):
                continue  # HTML without a time is always assigned to a course.
            date_value = t.zeit.start.date() if isinstance(t.zeit,TimePoint) else t.zeit.start
            sem = semester_of(date_value,destinations.boundaries)
            entry_key = f'allgemein-{sem}'
            if entry_key not in dateien:
                dateien[entry_key] = storage.root/'data'/sem/'allgemein'/'termine.json'
                inventories[entry_key] = read(storage,entry_key,dateien[entry_key])
        delivered.setdefault(entry_key,[]).append(t)
    plan_files = {}
    html_per_file = {}
    for cal_event in html:
        html_per_file.setdefault(f'kurs-{cal_event.kurs}',[]).append(cal_event)
    for entry_key,path in sorted(dateien.items()):
        coverage = {}
        if Subsource.PANDA_ICS in full:
            coverage[Subsource.PANDA_ICS] = ics_window(unparsed.ics_fetched)
        if Subsource.PANDA_MONTH_VIEW in full:
            coverage[Subsource.PANDA_MONTH_VIEW] = month_intervals(was_read)
        if entry_key.startswith('kurs-'):
            coverage.update(course_coverage.get(int(entry_key.removeprefix('kurs-')),{}))
        plan_files[entry_key] = FilePlan(path,inventories[entry_key],tuple(delivered.get(entry_key,())),
                                           coverage,tuple(html_per_file.get(entry_key,())))
        if inventories[entry_key].status == 'gesperrt':
            areas.append(Area(f'panda:termine-bestand:{entry_key}',AreaStatus.INCOMPLETE,
                                    ErrorCode.EVENTS_INVENTORY_INVALID))
    for error in sorted(warnings):
        environment.log.event(level='error' if error in (ErrorCode.ICS_INVALID,ErrorCode.MONTH_VIEW_UNKNOWN,
            ErrorCode.TIMEZONE_UNKNOWN) else 'warning',source='panda',error=error,
            location='upb_sync_core.events.panda:prepare_panda')
    return PandaPlan(plan_files,frozenset(full),tuple(areas),abrufe,metrics)


def _join_kept_events(plan, delete):
    destinations = {t.id:s for s,d in plan.dateien.items() for t in d.inventory.cal_events}
    destinations.update({t.id:s for s,d in plan.dateien.items() for t in d.html})
    destinations.update({t.id:s for s,d in plan.dateien.items() for t in d.new})
    delivered = [t for d in plan.dateien.values() for t in d.new]
    kept = [t for d in plan.dateien.values() for t in merge(
        d.inventory.cal_events,d.new,{h:a for h,a in d.coverage.items() if h in delete}).cal_events]
    connected = join(delivered,(),[t for d in plan.dateien.values() for t in d.html],kept)
    new = {}
    for cal_event in connected.cal_events:
        new.setdefault(destinations[cal_event.id],[]).append(cal_event)
    return {s:replace(d,new=tuple(new.get(s,()))) for s,d in plan.dateien.items()},connected.warnings



# Log metric per subsource (plan english-contracts §4.4): the Subsource value stays (state.json),
# the metric name is fixed here.
_METRICS = {Subsource.PANDA_ICS: 'events_panda_ics', Subsource.PANDA_MONTH_VIEW: 'events_panda_month_view',
            Subsource.PANDA_HTML: 'events_panda_html', Subsource.PANDA_ASSIGNMENT_PAGE: 'events_panda_assignment_page'}

def write_panda(environment, plan, state, *, complete, delete=frozenset()):
    """First secure the replacement in all files, then clean up across files."""
    if not complete <= plan.complete or not delete <= complete:
        raise ValueError('Lösch- oder Vollständigkeitsfreigabe')
    dateien,warnings = _join_kept_events(plan,delete)
    for error in warnings:
        environment.log.event(level='warning',source='panda',error=error,
                             location='upb_sync_core.events.panda:write_panda')
    areas = []
    for area in plan.areas:
        quelle = { 'panda:termine-ics':Subsource.PANDA_ICS,
                   'panda:termine-monatsansicht':Subsource.PANDA_MONTH_VIEW }.get(area.name)
        if area.name.startswith('panda:termine-html:'):
            quelle = Subsource.PANDA_HTML
        # H4 can withdraw read completeness after preparation.
        if area.status is AreaStatus.COMPLETE and quelle is not None and quelle not in complete:
            area = replace(area,status=AreaStatus.INCOMPLETE)
        areas.append(area)
    owner = {t.id:s for s,d in dateien.items() for t in d.new}
    events = {t.id:t for d in dateien.values() for t in d.new if t.id.startswith('panda:event:')}
    phase_one = {}
    try:
        for entry_key,d in dateien.items():
            if d.inventory.status == 'gesperrt':
                continue
            coverage = {h:a for h,a in d.coverage.items() if h in delete}
            superseded = frozenset(t.id for t in d.inventory.cal_events if t.id.startswith('panda:cm:') and any(
                e.aktivitaet == t.aktivitaet and e.typ == t.typ and e.herkunft & delete
                for e in d.new if e.id.startswith('panda:event:')))
            # Globally delivered IDs are kept until all replacement targets have been secured successfully.
            protected = tuple(t for t in d.inventory.cal_events if t.id in owner and owner[t.id] != entry_key)
            new = (*d.new,*protected)
            r = merge(d.inventory.cal_events,new,coverage,superseded)
            write(environment.storage,environment.register,entry_key,d.path,r.cal_events)
            phase_one[entry_key] = r.cal_events
        # Phase 2 starts only after every unblocked file succeeded in phase 1.
        for entry_key,d in dateien.items():
            if entry_key not in phase_one:
                continue
            superseded = frozenset(t.id for t in phase_one[entry_key] if t.id in events
                and owner[t.id] != entry_key and events[t.id].herkunft & delete
                and dateien[owner[t.id]].inventory.status != 'gesperrt')
            if superseded:
                r = merge(phase_one[entry_key],[],{},superseded)
                write(environment.storage,environment.register,entry_key,d.path,r.cal_events)
    except (OSError,SecretInOutput):
        environment.log.event(level='error',source='panda',error=ErrorCode.INTERNAL_ERROR,
                             location='upb_sync_core.events.panda:write_panda')
        return [*areas,Area('panda:termine-schreiben',AreaStatus.INCOMPLETE,ErrorCode.INTERNAL_ERROR)]
    if not environment.storage.dry_run:
        for key,(subsource,fetch) in plan.abrufe.items():
            if subsource in complete:
                state.abrufe[key] = dict(fetch)
    for subsource,val in plan.metrics.items():
        environment.log.event(level='info',source='panda',metric=_METRICS[subsource],value=val)
    return areas
