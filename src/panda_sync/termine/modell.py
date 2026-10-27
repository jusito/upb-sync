"""Version 1 von termine.json und stundenplan.json; strikter Leser."""

from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from panda_sync.termine import ids
from panda_sync.termine.zeit import BERLIN, sortierschluessel


class Quelle(StrEnum):
    PANDA = 'panda'
    PAUL = 'paul'
    UNI_WEB = 'uni-web'
    REGELN = 'regeln'


class Teilquelle(StrEnum):
    PANDA_ICS = 'panda-ics'
    PANDA_MONATSANSICHT = 'panda-monatsansicht'
    PANDA_HTML = 'panda-html'
    PANDA_AUFGABENSEITE = 'panda-aufgabenseite'
    PAUL_ICS = 'paul-ics'
    PAUL_PRUEFUNGEN = 'paul-pruefungen'
    UNI_WEB = 'uni-web'
    REGELN = 'regeln'


class Typ(StrEnum):
    ABGABE = 'abgabe'
    OEFFNET = 'oeffnet'
    SCHLIESST = 'schliesst'
    CUTOFF = 'cutoff'
    START = 'start'
    PRUEFUNG = 'pruefung'
    VERANSTALTUNG = 'veranstaltung'
    ANMELDUNG = 'anmeldung'
    ABMELDUNG = 'abmeldung'
    VORLESUNGSZEIT = 'vorlesungszeit'
    SEMESTER = 'semester'
    SONSTIGES = 'sonstiges'
    BEURTEILUNG_OEFFNET = 'beurteilung-oeffnet'
    BEURTEILUNG_SCHLIESST = 'beurteilung-schliesst'
    VORLESUNGSFREI = 'vorlesungsfrei'


class Zuordnung(StrEnum):
    SICHER = 'sicher'
    OFFEN = 'offen'


class Vorbehalt(StrEnum):
    STICHTAG_UNKLAR = 'stichtag-unklar'
    ID_VORLAEUFIG = 'id-vorlaeufig'


def _text(wert):
    if not isinstance(wert, str) or not wert.strip():
        raise ValueError('Text')


def _berlin(dt):
    if not isinstance(dt, datetime) or dt.tzinfo != BERLIN \
            or dt.astimezone(UTC).astimezone(BERLIN).isoformat() != dt.isoformat():
        raise ValueError('Europe/Berlin')


@dataclass(frozen=True, eq=False)
class Zeitpunkt:
    start: datetime
    ende: datetime | None = None
    mehrdeutig: bool = False
    rohtext: str | None = None

    def __post_init__(self):
        _berlin(self.start)
        if self.ende is not None:
            _berlin(self.ende)
            if self.ende.astimezone(UTC) < self.start.astimezone(UTC):
                raise ValueError('Zeitfolge')
        if type(self.mehrdeutig) is not bool:
            raise ValueError('mehrdeutig')
        if self.rohtext is not None:
            _text(self.rohtext)

    def _vergleich(self):
        # datetime vergleicht bei gleicher tzinfo fold=0 und fold=1 als gleich.
        return (self.start.astimezone(UTC), self.ende.astimezone(UTC) if self.ende else None,
                self.mehrdeutig, self.rohtext)

    def __eq__(self, other):
        return isinstance(other, Zeitpunkt) and self._vergleich() == other._vergleich()

    def __hash__(self):
        return hash(self._vergleich())


@dataclass(frozen=True)
class Datum:
    start: date
    ende: date
    rohtext: str | None = None

    def __post_init__(self):
        if type(self.start) is not date or type(self.ende) is not date or self.ende < self.start:
            raise ValueError('Datumsfolge')
        if self.rohtext is not None:
            _text(self.rohtext)


@dataclass(frozen=True)
class Unbekannt:
    rohtext: str

    def __post_init__(self):
        _text(self.rohtext)


Zeit = Zeitpunkt | Datum | Unbekannt


@dataclass(frozen=True)
class Termin:
    id: str
    quelle: Quelle
    herkunft: frozenset[Teilquelle]
    typ: Typ
    titel: str
    zeit: Zeit
    verbindlich: bool
    zuordnung: Zuordnung
    abgerufen: datetime
    vorbehalt: frozenset[Vorbehalt] = frozenset()
    geltungsbereich: str | None = None
    ort: str | None = None
    kurs: int | None = None
    lv_nummer: str | None = None
    aktivitaet: int | None = None
    bezug: str | None = None
    url: str | None = None

    def __post_init__(self):
        ids.pruefe(self.id, self.quelle)
        if not isinstance(self.quelle, Quelle) or not isinstance(self.typ, Typ) \
                or not isinstance(self.zuordnung, Zuordnung) or not isinstance(self.zeit, Zeit):
            raise ValueError('Termintyp')
        if not isinstance(self.herkunft, frozenset) or not self.herkunft or any(
                not isinstance(h, Teilquelle) or not (h == self.quelle or h.startswith(self.quelle + '-'))
                for h in self.herkunft):
            raise ValueError('Herkunft')
        if type(self.verbindlich) is not bool or self.verbindlich != (self.quelle != Quelle.REGELN):
            raise ValueError('Verbindlichkeit')
        if not isinstance(self.abgerufen, datetime) or self.abgerufen.utcoffset() != timedelta(0):
            raise ValueError('Abruf UTC')
        if not isinstance(self.vorbehalt, frozenset) or any(not isinstance(v, Vorbehalt) for v in self.vorbehalt):
            raise ValueError('Vorbehalt')
        _text(self.titel)
        for f in ('geltungsbereich', 'ort', 'lv_nummer', 'bezug', 'url'):
            if (wert := getattr(self, f)) is not None:
                _text(wert)
        for f in ('kurs', 'aktivitaet'):
            if (wert := getattr(self, f)) is not None and (type(wert) is not int or not 0 < wert < 10**18):
                raise ValueError('Quell-ID')

    def zu_json(self):
        result = {f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) is not None}
        result['herkunft'] = sorted(self.herkunft)
        if self.vorbehalt:
            result['vorbehalt'] = sorted(self.vorbehalt)
        else:
            del result['vorbehalt']
        result['abgerufen'] = self.abgerufen.astimezone(UTC).isoformat().replace('+00:00', 'Z')
        result['zeit'] = zeit_zu_json(self.zeit)
        return result

    @classmethod
    def von_json(cls, roh):
        pflicht = {'id', 'quelle', 'herkunft', 'typ', 'titel', 'zeit', 'verbindlich', 'zuordnung', 'abgerufen'}
        _felder(roh, pflicht, {f.name for f in fields(cls)} - pflicht)
        daten = dict(roh)
        try:
            for name, typ in [('quelle', Quelle), ('typ', Typ), ('zuordnung', Zuordnung)]:
                daten[name] = typ(daten[name])
            daten['herkunft'] = _menge(daten['herkunft'], Teilquelle)
            daten['vorbehalt'] = _menge(daten.get('vorbehalt', []), Vorbehalt)
            daten['abgerufen'] = datetime.fromisoformat(daten['abgerufen'])
            daten['zeit'] = zeit_von_json(daten['zeit'])
            return cls(**daten)
        except (TypeError, KeyError, OverflowError) as exc:
            raise ValueError('Termin-JSON') from exc


def _felder(roh, pflicht, optional=()):
    if not isinstance(roh, dict) or not pflicht <= roh.keys() or roh.keys() - pflicht - set(optional) \
            or any(v is None for v in roh.values()):
        raise ValueError('JSON-Felder')


def _menge(werte, typ):
    if not isinstance(werte, list) or len(set(werte)) != len(werte):
        raise ValueError('JSON-Menge')
    return frozenset(typ(x) for x in werte)


def zeit_zu_json(zeit):
    if isinstance(zeit, Unbekannt):
        return {'art': 'unbekannt', 'rohtext': zeit.rohtext}
    result = {'art': 'datum' if isinstance(zeit, Datum) else 'zeitpunkt', 'start': zeit.start.isoformat()}
    if zeit.ende is not None:
        result['ende'] = zeit.ende.isoformat()
    if isinstance(zeit, Zeitpunkt) and zeit.mehrdeutig:
        result['mehrdeutig'] = True
    if zeit.rohtext is not None:
        result['rohtext'] = zeit.rohtext
    return result


def _lese_berlin(text):
    dt = datetime.fromisoformat(text)
    if dt.utcoffset() is None:
        raise ValueError('Offset fehlt')
    berlin = dt.astimezone(BERLIN)
    if dt.isoformat() != berlin.isoformat():
        raise ValueError('Berlin-Offset falsch')
    return berlin


def zeit_von_json(roh):
    if not isinstance(roh, dict):
        raise ValueError('Zeit-JSON')
    art = roh.get('art')
    if art == 'unbekannt':
        _felder(roh, {'art', 'rohtext'})
        return Unbekannt(roh['rohtext'])
    if art == 'datum':
        _felder(roh, {'art', 'start', 'ende'}, {'rohtext'})
        return Datum(date.fromisoformat(roh['start']), date.fromisoformat(roh['ende']), roh.get('rohtext'))
    if art == 'zeitpunkt':
        _felder(roh, {'art', 'start'}, {'ende', 'mehrdeutig', 'rohtext'})
        return Zeitpunkt(_lese_berlin(roh['start']), _lese_berlin(roh['ende']) if 'ende' in roh else None,
                         roh.get('mehrdeutig', False), roh.get('rohtext'))
    raise ValueError('Zeitart')


def zu_json(termine):
    termine = tuple(termine)
    if len({t.id for t in termine}) != len(termine):
        raise ValueError('Doppelte ID')
    return {'version': 1, 'termine': [t.zu_json() for t in sorted(termine, key=sortierschluessel)]}


def von_json(roh):
    try:
        _felder(roh, {'version', 'termine'})
        if type(roh['version']) is not int or roh['version'] != 1 or not isinstance(roh['termine'], list):
            raise ValueError('Schema-Version')
        termine = tuple(Termin.von_json(t) for t in roh['termine'])
        zu_json(termine)  # einschließlich Eindeutigkeit
        return tuple(sorted(termine, key=sortierschluessel))
    except (TypeError, KeyError, OverflowError) as exc:
        raise ValueError('Termin-JSON') from exc
