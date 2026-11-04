"""Uni-Web tables and the two subject-specific deadline panels; no requests."""
import hashlib
import re
from dataclasses import dataclass
from datetime import date,datetime
from bs4 import BeautifulSoup
from upb_sync_core.output.errors import ErrorCode


class UniWebError(ValueError):
    def __init__(self,error):
        super().__init__(error.value);self.error=error


def normalize(text):
    return ' '.join(text.replace('\u00ad','').split())


def semester_head(text):
    m=re.fullmatch(r'(?:Vorschau )?(Wintersemester|Sommersemester|WS|SS) ([0-9]{4})(?:/([0-9]{2}))?',normalize(text))
    if not m:raise ValueError('Semesterkopf')
    kind='WS' if m[1] in ('Wintersemester','WS') else 'SS';year=int(m[2])
    if (kind=='WS' and (m[3] is None or int(m[3])!=(year+1)%100)) or (kind=='SS' and m[3] is not None):raise ValueError('Semesterjahr')
    return kind,year


@dataclass(frozen=True)
class SemesterLine:
    kind: str
    year: int
    label: str
    titel: str
    begin: date
    finish: date


def read_events(text):
    try:
        soup=BeautifulSoup(text,'html.parser');tables=soup.select('table.contenttable')
        if not tables:raise ValueError('Tabelle')
        result=[];semester=None
        labels={'Semester':'semester','Vorlesungszeit':'vorlesungszeit','Vorlesungsfreie Zeit (Weihnachten)':'vorlesungsfrei-weihnachten'}
        for t in tables:
            for tr in t.select('tr'):
                cells=tr.find_all(['td','th'],recursive=False)
                if not cells:continue
                titel=normalize(cells[0].get_text(' ',strip=True))
                if cells[0].find('strong'):
                    semester=semester_head(titel);continue
                if len(cells)!=2:
                    if len(cells)==1 and titel.startswith('*Festgelegt'):continue
                    raise ValueError('Zeilenstruktur')
                if semester is None:raise ValueError('Semesterkopf fehlt')
                m=re.fullmatch(r'([0-9]{2}\.[0-9]{2}\.[0-9]{4})\s*[–-]\s*([0-9]{2}\.[0-9]{2}\.[0-9]{4})',normalize(cells[1].get_text(' ',strip=True)))
                if not m:raise ValueError('Datumsbereich')
                begin,finish=(datetime.strptime(x,'%d.%m.%Y').date() for x in m.groups())
                if finish<begin:raise ValueError('Datumsfolge')
                clean=titel.rstrip('*').strip();label=labels.get(clean,'sonstiges-'+re.sub(r'[^a-z0-9äöüß]+','-',clean.casefold()).strip('-'))
                result.append(SemesterLine(*semester,label,clean,begin,finish))
        for sem in {(z.kind,z.year) for z in result}:
            sem_lines=[z for z in result if (z.kind,z.year)==sem]
            if sum(z.label=='semester' for z in sem_lines)!=1 or len({z.label for z in sem_lines})!=len(sem_lines):raise ValueError('Semesterzeile')
        if not result:raise ValueError('Leere Tabelle')
        return tuple(result)
    except (ValueError,TypeError,AttributeError):
        raise UniWebError(ErrorCode.UNIWEB_TABLE_UNKNOWN) from None


def deadlines_hash(text):
    soup=BeautifulSoup(text,'html.parser');texts=[]
    for titel in ('An- und Abmeldephasen für Module und Lehrveranstaltungen','An- und Abmeldephasen für Prüfungen'):
        buttons=[b for b in soup.select('button.accordion-button') if normalize(b.get_text(' ',strip=True))==titel]
        if len(buttons)!=1:raise UniWebError(ErrorCode.DEADLINES_PAGE_UNKNOWN)
        b=buttons[0];destination=b.get('data-bs-target','')
        if not destination.startswith('#'):destination='#'+b.get('aria-controls','')
        panel=soup.find(id=destination[1:])
        if panel is None:raise UniWebError(ErrorCode.DEADLINES_PAGE_UNKNOWN)
        texts.append(normalize(panel.get_text(' ',strip=True)))
    return hashlib.sha256('\n'.join(texts).encode()).hexdigest()
