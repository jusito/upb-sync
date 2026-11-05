"""PAUL HTML as raw records; action links are never taken over."""
import re
from dataclasses import dataclass
from datetime import date,datetime
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup,Comment
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.uni_web_pages import normalize,semester_head


class PaulPageError(ValueError):
    def __init__(self,error):
        super().__init__(error.value);self.error=error


def page(text,template):
    soup=BeautifulSoup(text,'html.parser')
    comments='\n'.join(str(x) for x in soup.find_all(string=lambda x:isinstance(x,Comment)))
    if not re.search(r'filename:\s*'+re.escape(template)+r'(?:\s|$)',comments):
        raise PaulPageError(ErrorCode.PAUL_PAGE_UNKNOWN)
    version=re.search(r'version:\s*([^\s]+)',comments)
    warnings=() if version and version[1]=='14.10.008' else (ErrorCode.PAUL_VERSION,)
    return soup,warnings


@dataclass(frozen=True)
class SemesterOption:
    kind: str
    year: int
    id: str
    chosen: bool


@dataclass(frozen=True)
class ExamRaw:
    paul_course_number: str
    lv_title: str
    label: str
    kind: str
    raw_text: str
    begin: date | datetime | None
    finish: date | datetime | None


@dataclass(frozen=True)
class ExamList:
    semester: tuple[SemesterOption,...]
    exams: tuple[ExamRaw,...]
    warnings: tuple[ErrorCode,...]


_MONTHS={x:i for i,x in enumerate(('Jan','Feb','Mär','Apr','Mai','Jun','Jul','Aug','Sep','Okt','Nov','Dez'),1)}


def date_value(text):
    m=re.fullmatch(r'(?:[^,]+,\s*)?([0-9]{1,2})\.\s+([^\s.]+)\.?\s+([0-9]{4})(?:\s+([0-9]{2}:[0-9]{2})\s*[-–]\s*([0-9]{2}:[0-9]{2}))?',normalize(text))
    if not m:return None,None
    try:
        d=date(int(m[3]),_MONTHS[m[2]],int(m[1]))
        if not m[4]:return d,d
        begin=datetime.fromisoformat(d.isoformat()+'T'+m[4]);finish=datetime.fromisoformat(d.isoformat()+'T'+m[5])
        return (begin,finish) if finish>=begin else (None,None)
    except (KeyError,ValueError):return None,None


def exams(text):
    soup,warnings=page(text,'exam_registration.htm')
    try:
        semester=semester_choice(text)
        tables=soup.select('table.nb.list > tbody')
        if len(tables)!=1:raise ValueError('list')
        result=[];lv=None;kind='';ids=set()
        for row in tables[0].find_all('tr',recursive=False):
            classes=set(row.get('class',[]));cells=row.find_all('td',recursive=False)
            if classes=={'tbsubhead','level02'} and len(cells)==2:
                lv=(normalize(cells[0].get_text(' ',strip=True)),normalize(cells[1].get_text(' ',strip=True)))
                if not re.fullmatch(r'L\.[A-Za-z0-9]+\.[A-Za-z0-9]+',lv[0]):raise ValueError('LV')
                kind=''
            elif classes=={'tbsubhead','level03'} and cells:
                kind=normalize(row.get_text(' ',strip=True))
            elif classes=={'tbdata'} and len(cells)==5 and lv:
                label=normalize(cells[2].get_text(' ',strip=True));raw_text=normalize(cells[3].get_text(' ',strip=True))
                if not label or ':' in label or not raw_text:raise ValueError('exam data')
                id=(lv[0],label)
                if id in ids:raise PaulPageError(ErrorCode.PAUL_EXAM_ID_COLLISION)
                ids.add(id);result.append(ExamRaw(*lv,label,kind,raw_text,*date_value(raw_text)))
            elif row.get_text(strip=True):raise ValueError('line type')
        if not result:raise ValueError('unproven empty list')
        if any(p.begin is None for p in result):warnings=(*warnings,ErrorCode.PAUL_DATE_UNKNOWN)
        return ExamList(tuple(semester),tuple(result),warnings)
    except PaulPageError:raise
    except (ValueError,TypeError,AttributeError):
        raise PaulPageError(ErrorCode.PAUL_EXAMS_UNKNOWN) from None


@dataclass(frozen=True)
class ExportForm:
    months: frozenset[tuple[int,int]]
    warnings: tuple[ErrorCode,...]


def export_form(text):
    soup,warnings=page(text,'scheduler_export.htm')
    try:
        selects=soup.select('select[name="month"]')
        if len(selects)!=1:raise ValueError('month selection')
        months=set()
        for o in selects[0].select('option'):
            v=o.get('value','')
            if v in ('','0'):continue
            m=re.fullmatch(r'Y([0-9]{4})M([0-9]{2})',v)
            if not m:raise ValueError('month')
            year,month=map(int,m.groups());date(year,month,1);months.add((year,month))
        if not months:raise ValueError('no months')
        form=selects[0].find_parent('form')
        if form is None or form.get('method','').lower()!='post':raise ValueError('export form')
        destination=urlsplit(urljoin('https://paul.uni-paderborn.de/scripts/mgrqispi.dll',form.get('action','')))
        if (destination.scheme,destination.netloc,destination.path)!=('https','paul.uni-paderborn.de','/scripts/mgrqispi.dll') or destination.query or destination.fragment:raise ValueError('export target')
        fixed={'APPNAME':'CampusNet','PRGNAME':'SCHEDULER_EXPORT_START','ARGUMENTS':'sessionno,menuid,date','menuid':'000441','week':'0'}
        for name,value in fixed.items():
            f=form.select(f'[name="{name}"]')
            if len(f)!=1:raise ValueError('export field')
            if name=='week' and f[0].name=='select':
                if f[0].select_one('option[value="0"]') is None:raise ValueError('week selection')
            elif f[0].get('value')!=value:raise ValueError('export field')
        return ExportForm(frozenset(months),warnings)
    except (ValueError,TypeError,AttributeError):
        raise PaulPageError(ErrorCode.PAUL_PAGE_UNKNOWN) from None


def export_link(text):
    soup,_=page(text,'download_printed_files.htm')
    links=[]
    for a in soup.select('a.img_arrowRight[href]'):
        url=urljoin('https://paul.uni-paderborn.de/scripts/mgrqispi.dll',a['href']);u=urlsplit(url)
        if (u.scheme,u.netloc,u.path)==('https','paul.uni-paderborn.de','/scripts/filetransfer.exe') and u.query and not u.fragment:links.append(url)
    if len(links)!=1:raise PaulPageError(ErrorCode.PAUL_PAGE_UNKNOWN)
    return links[0]


def semester_choice(text):
    soup,_=page(text,'exam_registration.htm')
    try:
        select=soup.select('select#semester')
        if len(select)!=1:raise ValueError('semester selection')
        semester=[]
        for o in select[0].select('option'):
            id=o.get('value','')
            if not re.fullmatch(r'[0-9]{1,18}',id):raise ValueError('semester ID')
            semester.append(SemesterOption(*semester_head(o.get_text(' ',strip=True)),id,o.has_attr('selected')))
        if not semester or sum(s.chosen for s in semester)!=1 or len({(s.kind,s.year) for s in semester})!=len(semester):raise ValueError('semester selection')
        return tuple(semester)
    except (ValueError,TypeError,AttributeError):
        raise PaulPageError(ErrorCode.PAUL_EXAMS_UNKNOWN) from None
