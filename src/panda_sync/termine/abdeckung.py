"""Vollständig gelesene Zeitfenster und Aktivitäten, unabhängig von Löschfreigaben."""

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import Enum

from panda_sync.termine.modell import Datum, Unbekannt
from panda_sync.termine.zeit import BERLIN


@dataclass(frozen=True)
class Intervall:
    von: datetime
    bis: datetime

    def __post_init__(self):
        if any(not isinstance(d, datetime) or d.utcoffset() != timedelta(0) for d in (self.von,self.bis)) \
                or self.bis <= self.von:
            raise ValueError('UTC-Intervall')


class _Ganz(Enum):
    GANZ = 'ganz'


GANZ = _Ganz.GANZ


@dataclass(frozen=True)
class Aktivitaeten:
    cmids: frozenset[int]


Abdeckung = tuple[Intervall, ...] | _Ganz | Aktivitaeten


def deckt(abdeckung: Abdeckung, termin):
    if abdeckung is GANZ:
        return True
    if isinstance(abdeckung, Aktivitaeten):
        return termin.aktivitaet in abdeckung.cmids
    if isinstance(termin.zeit, Unbekannt):
        return False
    if isinstance(termin.zeit, Datum):
        anfang = datetime.combine(termin.zeit.start, time(), BERLIN).astimezone(UTC)
        ende = datetime.combine(termin.zeit.ende+timedelta(days=1), time(), BERLIN).astimezone(UTC)
        # Benachbarte Monate decken gemeinsam einen mehrtägigen Termin.
        rest = anfang
        for intervall in sorted(abdeckung, key=lambda i:i.von):
            if intervall.von > rest:
                break
            rest = max(rest, intervall.bis)
            if rest >= ende:
                return True
        return False
    start = termin.zeit.start.astimezone(UTC)
    return any(i.von <= start < i.bis for i in abdeckung)


def ics_fenster(abruf):
    return (Intervall(abruf-timedelta(days=4), abruf+timedelta(days=364)),)


def monatsintervalle(monate):
    result = []
    for jahr, monat in sorted(set(monate)):
        anfang = datetime(jahr,monat,1,tzinfo=BERLIN)
        ende = datetime(jahr+1,1,1,tzinfo=BERLIN) if monat == 12 else datetime(jahr,monat+1,1,tzinfo=BERLIN)
        result.append(Intervall(anfang.astimezone(UTC),ende.astimezone(UTC)))
    return tuple(result)


def monate_zu_lesen(letzter_abruf, semesterbeginn, jetzt):
    start = letzter_abruf.astimezone(BERLIN).date() if letzter_abruf is not None else semesterbeginn
    if isinstance(start, datetime):
        start = start.astimezone(BERLIN).date()
    ende = (jetzt+timedelta(days=365)).astimezone(BERLIN).date()
    monat = (start.year,start.month)
    result = []
    while monat <= (ende.year,ende.month):
        result.append(monat)
        jahr, nummer = monat
        monat = (jahr+1,1) if nummer == 12 else (jahr,nummer+1)
    return tuple(result)
