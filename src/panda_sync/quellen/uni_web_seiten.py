"""Uni-Web-Tabellen und die zwei fachlichen Fristenpanels; keine Requests."""
import hashlib
import re
from dataclasses import dataclass
from datetime import date,datetime
from bs4 import BeautifulSoup
from panda_sync.ausgabe.fehler import Fehler


class UniWebFehler(ValueError):
    def __init__(self,fehler):
        super().__init__(fehler.value);self.fehler=fehler


def normalisiere(text):
    return ' '.join(text.replace('\u00ad','').split())


def semesterkopf(text):
    m=re.fullmatch(r'(?:Vorschau )?(Wintersemester|Sommersemester|WS|SS) ([0-9]{4})(?:/([0-9]{2}))?',normalisiere(text))
    if not m:raise ValueError('Semesterkopf')
    art='WS' if m[1] in ('Wintersemester','WS') else 'SS';jahr=int(m[2])
    if (art=='WS' and (m[3] is None or int(m[3])!=(jahr+1)%100)) or (art=='SS' and m[3] is not None):raise ValueError('Semesterjahr')
    return art,jahr


@dataclass(frozen=True)
class SemesterZeile:
    art: str
    jahr: int
    label: str
    titel: str
    beginn: date
    ende: date


def lese_termine(text):
    try:
        soup=BeautifulSoup(text,'html.parser');tabellen=soup.select('table.contenttable')
        if not tabellen:raise ValueError('Tabelle')
        result=[];semester=None
        labels={'Semester':'semester','Vorlesungszeit':'vorlesungszeit','Vorlesungsfreie Zeit (Weihnachten)':'vorlesungsfrei-weihnachten'}
        for t in tabellen:
            for tr in t.select('tr'):
                cells=tr.find_all(['td','th'],recursive=False)
                if not cells:continue
                titel=normalisiere(cells[0].get_text(' ',strip=True))
                if cells[0].find('strong'):
                    semester=semesterkopf(titel);continue
                if len(cells)!=2:
                    if len(cells)==1 and titel.startswith('*Festgelegt'):continue
                    raise ValueError('Zeilenstruktur')
                if semester is None:raise ValueError('Semesterkopf fehlt')
                m=re.fullmatch(r'([0-9]{2}\.[0-9]{2}\.[0-9]{4})\s*[–-]\s*([0-9]{2}\.[0-9]{2}\.[0-9]{4})',normalisiere(cells[1].get_text(' ',strip=True)))
                if not m:raise ValueError('Datumsbereich')
                beginn,ende=(datetime.strptime(x,'%d.%m.%Y').date() for x in m.groups())
                if ende<beginn:raise ValueError('Datumsfolge')
                clean=titel.rstrip('*').strip();label=labels.get(clean,'sonstiges-'+re.sub(r'[^a-z0-9äöüß]+','-',clean.casefold()).strip('-'))
                result.append(SemesterZeile(*semester,label,clean,beginn,ende))
        for sem in {(z.art,z.jahr) for z in result}:
            semzeilen=[z for z in result if (z.art,z.jahr)==sem]
            if sum(z.label=='semester' for z in semzeilen)!=1 or len({z.label for z in semzeilen})!=len(semzeilen):raise ValueError('Semesterzeile')
        if not result:raise ValueError('Leere Tabelle')
        return tuple(result)
    except (ValueError,TypeError,AttributeError):
        raise UniWebFehler(Fehler.UNIWEB_TABELLE_UNBEKANNT) from None


def fristen_hash(text):
    soup=BeautifulSoup(text,'html.parser');texte=[]
    for titel in ('An- und Abmeldephasen für Module und Lehrveranstaltungen','An- und Abmeldephasen für Prüfungen'):
        buttons=[b for b in soup.select('button.accordion-button') if normalisiere(b.get_text(' ',strip=True))==titel]
        if len(buttons)!=1:raise UniWebFehler(Fehler.FRISTEN_SEITE_UNBEKANNT)
        b=buttons[0];ziel=b.get('data-bs-target','')
        if not ziel.startswith('#'):ziel='#'+b.get('aria-controls','')
        panel=soup.find(id=ziel[1:])
        if panel is None:raise UniWebFehler(Fehler.FRISTEN_SEITE_UNBEKANNT)
        texte.append(normalisiere(panel.get_text(' ',strip=True)))
    return hashlib.sha256('\n'.join(texte).encode()).hexdigest()
