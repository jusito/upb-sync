"""The single semester assignment: known boundaries before the October/April fallback."""

from dataclasses import dataclass
from datetime import date

from upb_sync_core.events.ids import _semester


def name(kind, year):
    if type(year) is not int or not 1000 <= year <= 9998 or kind not in ('WS','SS'):
        raise ValueError('Semestername')
    return f'WS{year}-{(year+1)%100:02d}' if kind == 'WS' else f'SS{year}'


@dataclass(frozen=True)
class SemesterBoundary:
    name: str
    begin: date
    finish: date

    def __post_init__(self):
        _semester(self.name)
        if type(self.begin) is not date or type(self.finish) is not date or self.finish < self.begin:
            raise ValueError('Semestergrenze')

    def to_json(self):
        return {'name':self.name,'beginn':self.begin.isoformat(),'ende':self.finish.isoformat()}

    @classmethod
    def from_json(cls, unparsed):
        if not isinstance(unparsed,dict) or set(unparsed) != {'name','beginn','ende'}:
            raise ValueError('Semester-JSON')
        try:
            return cls(unparsed['name'],date.fromisoformat(unparsed['beginn']),date.fromisoformat(unparsed['ende']))
        except TypeError as exc:
            raise ValueError('Semester-JSON') from exc


def semester_of(date_value, boundaries=()):
    match = [g.name for g in boundaries if g.begin <= date_value <= g.finish]
    if len(match) > 1:
        raise ValueError('Überlappende Semestergrenzen')
    if match:
        return match[0]
    if 4 <= date_value.month <= 9:
        return name('SS',date_value.year)
    return name('WS',date_value.year if date_value.month >= 10 else date_value.year-1)
