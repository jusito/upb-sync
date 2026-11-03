"""Version 1 von termine.json und stundenplan.json; strikter Leser."""

from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from panda_sync.events import ids
from panda_sync.events.times import BERLIN, sort_key


class Source(StrEnum):
    PANDA = 'panda'
    PAUL = 'paul'
    UNI_WEB = 'uni-web'
    RULES = 'regeln'


class Subsource(StrEnum):
    PANDA_ICS = 'panda-ics'
    PANDA_MONTH_VIEW = 'panda-monatsansicht'
    PANDA_HTML = 'panda-html'
    PANDA_ASSIGNMENT_PAGE = 'panda-aufgabenseite'
    PAUL_ICS = 'paul-ics'
    PAUL_EXAMS = 'paul-pruefungen'
    UNI_WEB = 'uni-web'
    RULES = 'regeln'


class EventType(StrEnum):
    SUBMISSION = 'abgabe'
    OPENS = 'oeffnet'
    CLOSES = 'schliesst'
    CUTOFF = 'cutoff'
    START = 'start'
    EXAM = 'pruefung'
    COURSE_EVENT = 'veranstaltung'
    REGISTRATION = 'anmeldung'
    DEREGISTRATION = 'abmeldung'
    LECTURE_PERIOD = 'vorlesungszeit'
    SEMESTER = 'semester'
    OTHER = 'sonstiges'
    GRADING_OPENS = 'beurteilung-oeffnet'
    GRADING_CLOSES = 'beurteilung-schliesst'
    LECTURE_FREE = 'vorlesungsfrei'


class Attribution(StrEnum):
    SAFE = 'sicher'
    OPEN = 'offen'


class Caveat(StrEnum):
    CUTOFF_DATE_UNCLEAR = 'stichtag-unklar'
    ID_PROVISIONAL = 'id-vorlaeufig'


def _text(val):
    if not isinstance(val, str) or not val.strip():
        raise ValueError('Text')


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
                raise ValueError('Zeitfolge')
        if type(self.ambiguous) is not bool:
            raise ValueError('mehrdeutig')
        if self.raw_text is not None:
            _text(self.raw_text)

    def _comparison(self):
        # datetime vergleicht bei gleicher tzinfo fold=0 und fold=1 als gleich.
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
            raise ValueError('Datumsfolge')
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
    quelle: Source
    herkunft: frozenset[Subsource]
    typ: EventType
    titel: str
    zeit: Time
    verbindlich: bool
    zuordnung: Attribution
    abgerufen: datetime
    vorbehalt: frozenset[Caveat] = frozenset()
    geltungsbereich: str | None = None
    ort: str | None = None
    kurs: int | None = None
    lv_nummer: str | None = None
    aktivitaet: int | None = None
    bezug: str | None = None
    url: str | None = None

    def __post_init__(self):
        ids.check(self.id, self.quelle)
        if not isinstance(self.quelle, Source) or not isinstance(self.typ, EventType) \
                or not isinstance(self.zuordnung, Attribution) or not isinstance(self.zeit, Time):
            raise ValueError('Termintyp')
        if not isinstance(self.herkunft, frozenset) or not self.herkunft or any(
                not isinstance(h, Subsource) or not (h == self.quelle or h.startswith(self.quelle + '-'))
                for h in self.herkunft):
            raise ValueError('Herkunft')
        if type(self.verbindlich) is not bool or self.verbindlich != (self.quelle != Source.RULES):
            raise ValueError('Verbindlichkeit')
        if not isinstance(self.abgerufen, datetime) or self.abgerufen.utcoffset() != timedelta(0):
            raise ValueError('Abruf UTC')
        if not isinstance(self.vorbehalt, frozenset) or any(not isinstance(v, Caveat) for v in self.vorbehalt):
            raise ValueError('Vorbehalt')
        _text(self.titel)
        for f in ('geltungsbereich', 'ort', 'lv_nummer', 'bezug', 'url'):
            if (val := getattr(self, f)) is not None:
                _text(val)
        for f in ('kurs', 'aktivitaet'):
            if (val := getattr(self, f)) is not None and (type(val) is not int or not 0 < val < 10**18):
                raise ValueError('Quell-ID')

    def to_json(self):
        result = {f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) is not None}
        result['herkunft'] = sorted(self.herkunft)
        if self.vorbehalt:
            result['vorbehalt'] = sorted(self.vorbehalt)
        else:
            del result['vorbehalt']
        result['abgerufen'] = self.abgerufen.astimezone(UTC).isoformat().replace('+00:00', 'Z')
        result['zeit'] = time_to_json(self.zeit)
        return result

    @classmethod
    def from_json(cls, unparsed):
        required = {'id', 'quelle', 'herkunft', 'typ', 'titel', 'zeit', 'verbindlich', 'zuordnung', 'abgerufen'}
        _fields(unparsed, required, {f.name for f in fields(cls)} - required)
        payload = dict(unparsed)
        try:
            for name, typ in [('quelle', Source), ('typ', EventType), ('zuordnung', Attribution)]:
                payload[name] = typ(payload[name])
            payload['herkunft'] = _set(payload['herkunft'], Subsource)
            payload['vorbehalt'] = _set(payload.get('vorbehalt', []), Caveat)
            payload['abgerufen'] = datetime.fromisoformat(payload['abgerufen'])
            payload['zeit'] = time_from_json(payload['zeit'])
            return cls(**payload)
        except (TypeError, KeyError, OverflowError) as exc:
            raise ValueError('Termin-JSON') from exc


def _fields(unparsed, required, optional=()):
    if not isinstance(unparsed, dict) or not required <= unparsed.keys() or unparsed.keys() - required - set(optional) \
            or any(v is None for v in unparsed.values()):
        raise ValueError('JSON-Felder')


def _set(values, typ):
    if not isinstance(values, list) or len(set(values)) != len(values):
        raise ValueError('JSON-Menge')
    return frozenset(typ(x) for x in values)


def time_to_json(zeit):
    if isinstance(zeit, Unknown):
        return {'art': 'unbekannt', 'rohtext': zeit.raw_text}
    result = {'art': 'datum' if isinstance(zeit, Date) else 'zeitpunkt', 'start': zeit.start.isoformat()}
    if zeit.finish is not None:
        result['ende'] = zeit.finish.isoformat()
    if isinstance(zeit, TimePoint) and zeit.ambiguous:
        result['mehrdeutig'] = True
    if zeit.raw_text is not None:
        result['rohtext'] = zeit.raw_text
    return result


def _read_berlin(text):
    dt = datetime.fromisoformat(text)
    if dt.utcoffset() is None:
        raise ValueError('Offset fehlt')
    berlin = dt.astimezone(BERLIN)
    if dt.isoformat() != berlin.isoformat():
        raise ValueError('Berlin-Offset falsch')
    return berlin


def time_from_json(unparsed):
    if not isinstance(unparsed, dict):
        raise ValueError('Zeit-JSON')
    kind = unparsed.get('art')
    if kind == 'unbekannt':
        _fields(unparsed, {'art', 'rohtext'})
        return Unknown(unparsed['rohtext'])
    if kind == 'datum':
        _fields(unparsed, {'art', 'start', 'ende'}, {'rohtext'})
        return Date(date.fromisoformat(unparsed['start']), date.fromisoformat(unparsed['ende']), unparsed.get('rohtext'))
    if kind == 'zeitpunkt':
        _fields(unparsed, {'art', 'start'}, {'ende', 'mehrdeutig', 'rohtext'})
        return TimePoint(_read_berlin(unparsed['start']), _read_berlin(unparsed['ende']) if 'ende' in unparsed else None,
                         unparsed.get('mehrdeutig', False), unparsed.get('rohtext'))
    raise ValueError('Zeitart')


def to_json(cal_events):
    cal_events = tuple(cal_events)
    if len({t.id for t in cal_events}) != len(cal_events):
        raise ValueError('Doppelte ID')
    return {'version': 1, 'termine': [t.to_json() for t in sorted(cal_events, key=sort_key)]}


def from_json(unparsed):
    try:
        _fields(unparsed, {'version', 'termine'})
        if type(unparsed['version']) is not int or unparsed['version'] != 1 or not isinstance(unparsed['termine'], list):
            raise ValueError('Schema-Version')
        cal_events = tuple(Event.from_json(t) for t in unparsed['termine'])
        to_json(cal_events)  # einschließlich Eindeutigkeit
        return tuple(sorted(cal_events, key=sort_key))
    except (TypeError, KeyError, OverflowError) as exc:
        raise ValueError('Termin-JSON') from exc
