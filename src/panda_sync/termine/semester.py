"""Einzige Semesterzuordnung: belegte Grenzen vor dem Oktober/April-Ersatz."""

from dataclasses import dataclass
from datetime import date

from panda_sync.termine.ids import _semester


def name(art, jahr):
    if type(jahr) is not int or not 1000 <= jahr <= 9998 or art not in ('WS','SS'):
        raise ValueError('Semestername')
    return f'WS{jahr}-{(jahr+1)%100:02d}' if art == 'WS' else f'SS{jahr}'


@dataclass(frozen=True)
class Semestergrenze:
    name: str
    beginn: date
    ende: date

    def __post_init__(self):
        _semester(self.name)
        if type(self.beginn) is not date or type(self.ende) is not date or self.ende < self.beginn:
            raise ValueError('Semestergrenze')

    def zu_json(self):
        return {'name':self.name,'beginn':self.beginn.isoformat(),'ende':self.ende.isoformat()}

    @classmethod
    def von_json(cls, roh):
        if not isinstance(roh,dict) or set(roh) != {'name','beginn','ende'}:
            raise ValueError('Semester-JSON')
        try:
            return cls(roh['name'],date.fromisoformat(roh['beginn']),date.fromisoformat(roh['ende']))
        except TypeError as exc:
            raise ValueError('Semester-JSON') from exc


def semester_von(datum, grenzen=()):
    treffer = [g.name for g in grenzen if g.beginn <= datum <= g.ende]
    if len(treffer) > 1:
        raise ValueError('Überlappende Semestergrenzen')
    if treffer:
        return treffer[0]
    if 4 <= datum.month <= 9:
        return name('SS',datum.year)
    return name('WS',datum.year if datum.month >= 10 else datum.year-1)
