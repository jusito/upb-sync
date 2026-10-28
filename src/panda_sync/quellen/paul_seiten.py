"""PAUL-HTML als Rohdatensätze; Aktionslinks werden niemals übernommen."""
import re
from dataclasses import dataclass
from datetime import date,datetime
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup,Comment
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.quellen.uni_web_seiten import normalisiere,semesterkopf


class PaulSeitenFehler(ValueError):
    def __init__(self,fehler):
        super().__init__(fehler.value);self.fehler=fehler


def seite(text,template):
    soup=BeautifulSoup(text,'html.parser')
    kommentare='\n'.join(str(x) for x in soup.find_all(string=lambda x:isinstance(x,Comment)))
    if not re.search(r'filename:\s*'+re.escape(template)+r'(?:\s|$)',kommentare):
        raise PaulSeitenFehler(Fehler.PAUL_SEITE_UNBEKANNT)
    version=re.search(r'version:\s*([^\s]+)',kommentare)
    warnungen=() if version and version[1]=='14.10.008' else (Fehler.PAUL_VERSION,)
    return soup,warnungen


@dataclass(frozen=True)
class SemesterOption:
    art: str
    jahr: int
    id: str
    gewaehlt: bool


@dataclass(frozen=True)
class PruefungRoh:
    lv_nummer: str
    lv_titel: str
    bezeichnung: str
    art: str
    rohtext: str
    beginn: date | datetime | None
    ende: date | datetime | None


@dataclass(frozen=True)
class Pruefungsliste:
    semester: tuple[SemesterOption,...]
    pruefungen: tuple[PruefungRoh,...]
    warnungen: tuple[Fehler,...]


_MONATE={x:i for i,x in enumerate(('Jan','Feb','Mär','Apr','Mai','Jun','Jul','Aug','Sep','Okt','Nov','Dez'),1)}


def datum(text):
    m=re.fullmatch(r'(?:[^,]+,\s*)?([0-9]{1,2})\.\s+([^\s.]+)\.?\s+([0-9]{4})(?:\s+([0-9]{2}:[0-9]{2})\s*[-–]\s*([0-9]{2}:[0-9]{2}))?',normalisiere(text))
    if not m:return None,None
    try:
        d=date(int(m[3]),_MONATE[m[2]],int(m[1]))
        if not m[4]:return d,d
        beginn=datetime.fromisoformat(d.isoformat()+'T'+m[4]);ende=datetime.fromisoformat(d.isoformat()+'T'+m[5])
        return (beginn,ende) if ende>=beginn else (None,None)
    except (KeyError,ValueError):return None,None


def pruefungen(text):
    soup,warnungen=seite(text,'exam_registration.htm')
    try:
        semester=semesterwahl(text)
        tabellen=soup.select('table.nb.list > tbody')
        if len(tabellen)!=1:raise ValueError('Liste')
        result=[];lv=None;art='';ids=set()
        for row in tabellen[0].find_all('tr',recursive=False):
            classes=set(row.get('class',[]));cells=row.find_all('td',recursive=False)
            if classes=={'tbsubhead','level02'} and len(cells)==2:
                lv=(normalisiere(cells[0].get_text(' ',strip=True)),normalisiere(cells[1].get_text(' ',strip=True)))
                if not re.fullmatch(r'L\.[A-Za-z0-9]+\.[A-Za-z0-9]+',lv[0]):raise ValueError('LV')
                art=''
            elif classes=={'tbsubhead','level03'} and cells:
                art=normalisiere(row.get_text(' ',strip=True))
            elif classes=={'tbdata'} and len(cells)==5 and lv:
                bezeichnung=normalisiere(cells[2].get_text(' ',strip=True));rohtext=normalisiere(cells[3].get_text(' ',strip=True))
                if not bezeichnung or ':' in bezeichnung or not rohtext:raise ValueError('Prüfungsdaten')
                id=(lv[0],bezeichnung)
                if id in ids:raise PaulSeitenFehler(Fehler.PAUL_PRUEFUNG_ID_KOLLISION)
                ids.add(id);result.append(PruefungRoh(*lv,bezeichnung,art,rohtext,*datum(rohtext)))
            elif row.get_text(strip=True):raise ValueError('Zeilentyp')
        if not result:raise ValueError('Unbelegte leere Liste')
        if any(p.beginn is None for p in result):warnungen=(*warnungen,Fehler.PAUL_DATUM_UNBEKANNT)
        return Pruefungsliste(tuple(semester),tuple(result),warnungen)
    except PaulSeitenFehler:raise
    except (ValueError,TypeError,AttributeError):
        raise PaulSeitenFehler(Fehler.PAUL_PRUEFUNGEN_UNBEKANNT) from None


@dataclass(frozen=True)
class Exportformular:
    monate: frozenset[tuple[int,int]]
    warnungen: tuple[Fehler,...]


def exportformular(text):
    soup,warnungen=seite(text,'scheduler_export.htm')
    try:
        selects=soup.select('select[name="month"]')
        if len(selects)!=1:raise ValueError('Monatswahl')
        monate=set()
        for o in selects[0].select('option'):
            v=o.get('value','')
            if v in ('','0'):continue
            m=re.fullmatch(r'Y([0-9]{4})M([0-9]{2})',v)
            if not m:raise ValueError('Monat')
            jahr,monat=map(int,m.groups());date(jahr,monat,1);monate.add((jahr,monat))
        if not monate:raise ValueError('Keine Monate')
        form=selects[0].find_parent('form')
        if form is None or form.get('method','').lower()!='post':raise ValueError('Exportformular')
        ziel=urlsplit(urljoin('https://paul.uni-paderborn.de/scripts/mgrqispi.dll',form.get('action','')))
        if (ziel.scheme,ziel.netloc,ziel.path)!=('https','paul.uni-paderborn.de','/scripts/mgrqispi.dll') or ziel.query or ziel.fragment:raise ValueError('Exportziel')
        fest={'APPNAME':'CampusNet','PRGNAME':'SCHEDULER_EXPORT_START','ARGUMENTS':'sessionno,menuid,date','menuid':'000441','week':'0'}
        for name,value in fest.items():
            f=form.select(f'[name="{name}"]')
            if len(f)!=1:raise ValueError('Exportfeld')
            if name=='week' and f[0].name=='select':
                if f[0].select_one('option[value="0"]') is None:raise ValueError('Wochenauswahl')
            elif f[0].get('value')!=value:raise ValueError('Exportfeld')
        return Exportformular(frozenset(monate),warnungen)
    except (ValueError,TypeError,AttributeError):
        raise PaulSeitenFehler(Fehler.PAUL_SEITE_UNBEKANNT) from None


def exportlink(text):
    soup,_=seite(text,'download_printed_files.htm')
    links=[]
    for a in soup.select('a.img_arrowRight[href]'):
        url=urljoin('https://paul.uni-paderborn.de/scripts/mgrqispi.dll',a['href']);u=urlsplit(url)
        if (u.scheme,u.netloc,u.path)==('https','paul.uni-paderborn.de','/scripts/filetransfer.exe') and u.query and not u.fragment:links.append(url)
    if len(links)!=1:raise PaulSeitenFehler(Fehler.PAUL_SEITE_UNBEKANNT)
    return links[0]


def semesterwahl(text):
    soup,_=seite(text,'exam_registration.htm')
    try:
        select=soup.select('select#semester')
        if len(select)!=1:raise ValueError('Semesterwahl')
        semester=[]
        for o in select[0].select('option'):
            id=o.get('value','')
            if not re.fullmatch(r'[0-9]{1,18}',id):raise ValueError('Semester-ID')
            semester.append(SemesterOption(*semesterkopf(o.get_text(' ',strip=True)),id,o.has_attr('selected')))
        if not semester or sum(s.gewaehlt for s in semester)!=1 or len({(s.art,s.jahr) for s in semester})!=len(semester):raise ValueError('Semesterwahl')
        return tuple(semester)
    except (ValueError,TypeError,AttributeError):
        raise PaulSeitenFehler(Fehler.PAUL_PRUEFUNGEN_UNBEKANNT) from None
