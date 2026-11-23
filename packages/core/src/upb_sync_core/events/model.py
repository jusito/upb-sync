"""Version 3 of events.json and timetable.json (plan readability §3.5, D573); strict reader."""

from dataclasses import dataclass, fields, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from upb_sync_core.events import ids
from upb_sync_core.events.times import BERLIN, sort_key
from upb_sync_core.moodle_text import plain_text

VERSION = 3
# D573: version 2 holds the titles of PANDA events as HTML (D572); reading decodes them once, writing gives version 3
HTML_TITLES = 2


class Source(StrEnum):
    PANDA = 'panda'
    PAUL = 'paul'
    UNI_WEB = 'uni-web'
    RULES = 'rules'


class Subsource(StrEnum):
    PANDA_ICS = 'panda-ics'
    PANDA_MONTH_VIEW = 'panda-month-view'
    PANDA_HTML = 'panda-html'
    PANDA_ASSIGNMENT_PAGE = 'panda-assignment-page'
    PAUL_ICS = 'paul-ics'
    PAUL_EXAMS = 'paul-exams'
    UNI_WEB = 'uni-web'
    RULES = 'rules'


class EventType(StrEnum):
    SUBMISSION = 'submission'
    OPENS = 'opens'
    CLOSES = 'closes'
    CUTOFF = 'cutoff'
    START = 'start'
    EXAM = 'exam'
    COURSE_EVENT = 'course-event'
    REGISTRATION = 'registration'
    DEREGISTRATION = 'deregistration'
    LECTURE_PERIOD = 'lecture-period'
    SEMESTER = 'semester'
    OTHER = 'other'
    GRADING_OPENS = 'grading-opens'
    GRADING_CLOSES = 'grading-closes'
    LECTURE_FREE = 'lecture-free'


class Attribution(StrEnum):
    SAFE = 'safe'
    OPEN = 'open'


class Caveat(StrEnum):
    CUTOFF_DATE_UNCLEAR = 'cutoff-date-unclear'
    ID_PROVISIONAL = 'id-provisional'


def _text(val):
    if not isinstance(val, str) or not val.strip():
        raise ValueError('text')


def _berlin(dt):
    if not isinstance(dt, datetime) or dt.tzinfo != BERLIN \
            or dt.astimezone(UTC).astimezone(BERLIN).isoformat() != dt.isoformat():
        raise ValueError('Europe/Berlin')


@dataclass(frozen=True, eq=False)
class TimePoint:
    start: datetime
    finish: datetime | None = None
    ambiguous: bool = False
    raw_text: str | None = None

    def __post_init__(self):
        _berlin(self.start)
        if self.finish is not None:
            _berlin(self.finish)
            if self.finish.astimezone(UTC) < self.start.astimezone(UTC):
                raise ValueError('time order')
        if type(self.ambiguous) is not bool:
            raise ValueError('ambiguous')
        if self.raw_text is not None:
            _text(self.raw_text)

    def _comparison(self):
        # With equal tzinfo, datetime compares fold=0 and fold=1 as equal.
        return (self.start.astimezone(UTC), self.finish.astimezone(UTC) if self.finish else None,
                self.ambiguous, self.raw_text)

    def __eq__(self, other):
        return isinstance(other, TimePoint) and self._comparison() == other._comparison()

    def __hash__(self):
        return hash(self._comparison())


@dataclass(frozen=True)
class Date:
    start: date
    finish: date
    raw_text: str | None = None

    def __post_init__(self):
        if type(self.start) is not date or type(self.finish) is not date or self.finish < self.start:
            raise ValueError('date order')
        if self.raw_text is not None:
            _text(self.raw_text)


@dataclass(frozen=True)
class Unknown:
    raw_text: str

    def __post_init__(self):
        _text(self.raw_text)


Time = TimePoint | Date | Unknown


@dataclass(frozen=True)
class Event:
    id: str
    source: Source
    subsources: frozenset[Subsource]
    type: EventType
    title: str
    time: Time
    binding: bool
    attribution: Attribution
    fetched: datetime
    caveats: frozenset[Caveat] = frozenset()
    scope: str | None = None
    location: str | None = None
    course: int | None = None
    paul_course_number: str | None = None
    activity: int | None = None
    related: str | None = None
    url: str | None = None

    def __post_init__(self):
        ids.check(self.id, self.source)
        if not isinstance(self.source, Source) or not isinstance(self.type, EventType) \
                or not isinstance(self.attribution, Attribution) or not isinstance(self.time, Time):
            raise ValueError('event type')
        if not isinstance(self.subsources, frozenset) or not self.subsources or any(
                not isinstance(h, Subsource) or not (h == self.source or h.startswith(self.source + '-'))
                for h in self.subsources):
            raise ValueError('subsources')
        if type(self.binding) is not bool or self.binding != (self.source != Source.RULES):
            raise ValueError('binding')
        if not isinstance(self.fetched, datetime) or self.fetched.utcoffset() != timedelta(0):
            raise ValueError('fetch time not UTC')
        if not isinstance(self.caveats, frozenset) or any(not isinstance(v, Caveat) for v in self.caveats):
            raise ValueError('caveat')
        _text(self.title)
        for f in ('scope', 'location', 'paul_course_number', 'related', 'url'):
            if (val := getattr(self, f)) is not None:
                _text(val)
        for f in ('course', 'activity'):
            if (val := getattr(self, f)) is not None and (type(val) is not int or not 0 < val < 10**18):
                raise ValueError('source ID')

    def to_json(self):
        result = {f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) is not None}
        result['subsources'] = sorted(self.subsources)
        if self.caveats:
            result['caveats'] = sorted(self.caveats)
        else:
            del result['caveats']
        result['fetched'] = self.fetched.astimezone(UTC).isoformat().replace('+00:00', 'Z')
        result['time'] = time_to_json(self.time)
        return result

    @classmethod
    def from_json(cls, unparsed):
        required = {'id', 'source', 'subsources', 'type', 'title', 'time', 'binding', 'attribution', 'fetched'}
        _fields(unparsed, required, {f.name for f in fields(cls)} - required)
        payload = dict(unparsed)
        try:
            for name, type in [('source', Source), ('type', EventType), ('attribution', Attribution)]:
                payload[name] = type(payload[name])
            payload['subsources'] = _set(payload['subsources'], Subsource)
            payload['caveats'] = _set(payload.get('caveats', []), Caveat)
            payload['fetched'] = datetime.fromisoformat(payload['fetched'])
            payload['time'] = time_from_json(payload['time'])
            return cls(**payload)
        except (TypeError, KeyError, OverflowError) as exc:
            raise ValueError('event JSON') from exc


def _fields(unparsed, required, optional=()):
    if not isinstance(unparsed, dict) or not required <= unparsed.keys() or unparsed.keys() - required - set(optional) \
            or any(v is None for v in unparsed.values()):
        raise ValueError('JSON fields')


def _set(values, type):
    if not isinstance(values, list) or len(set(values)) != len(values):
        raise ValueError('JSON set')
    return frozenset(type(x) for x in values)


def time_to_json(time):
    if isinstance(time, Unknown):
        return {'kind': 'unknown', 'raw_text': time.raw_text}
    result = {'kind': 'date' if isinstance(time, Date) else 'time-point', 'start': time.start.isoformat()}
    if time.finish is not None:
        result['end'] = time.finish.isoformat()
    if isinstance(time, TimePoint) and time.ambiguous:
        result['ambiguous'] = True
    if time.raw_text is not None:
        result['raw_text'] = time.raw_text
    return result


def _read_berlin(text):
    dt = datetime.fromisoformat(text)
    if dt.utcoffset() is None:
        raise ValueError('offset missing')
    berlin = dt.astimezone(BERLIN)
    if dt.isoformat() != berlin.isoformat():
        raise ValueError('wrong Berlin offset')
    return berlin


def time_from_json(unparsed):
    if not isinstance(unparsed, dict):
        raise ValueError('time JSON')
    kind = unparsed.get('kind')
    if kind == 'unknown':
        _fields(unparsed, {'kind', 'raw_text'})
        return Unknown(unparsed['raw_text'])
    if kind == 'date':
        _fields(unparsed, {'kind', 'start', 'end'}, {'raw_text'})
        return Date(date.fromisoformat(unparsed['start']), date.fromisoformat(unparsed['end']), unparsed.get('raw_text'))
    if kind == 'time-point':
        _fields(unparsed, {'kind', 'start'}, {'end', 'ambiguous', 'raw_text'})
        return TimePoint(_read_berlin(unparsed['start']), _read_berlin(unparsed['end']) if 'end' in unparsed else None,
                         unparsed.get('ambiguous', False), unparsed.get('raw_text'))
    raise ValueError('time kind')


def to_json(events):
    events = tuple(events)
    if len({t.id for t in events}) != len(events):
        raise ValueError('duplicate ID')
    return {'version': VERSION, 'events': [t.to_json() for t in sorted(events, key=sort_key)]}


def from_json(unparsed):
    try:
        _fields(unparsed, {'version', 'events'})
        version = unparsed['version']
        if type(version) is not int or version not in (HTML_TITLES, VERSION) or not isinstance(unparsed['events'], list):
            raise ValueError('schema version')
        events = tuple(Event.from_json(t) for t in unparsed['events'])
        if version == HTML_TITLES:
            events = tuple(replace(t, title=plain_text(t.title)) if t.source == Source.PANDA else t for t in events)
        to_json(events)  # including uniqueness
        return tuple(sorted(events, key=sort_key))
    except (TypeError, KeyError, OverflowError) as exc:
        raise ValueError('event JSON') from exc
