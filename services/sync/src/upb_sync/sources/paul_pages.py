"""PAUL HTML as raw records; action links are never taken over."""
import re
from dataclasses import dataclass
from datetime import date,datetime,timedelta
from urllib.parse import urljoin,urlsplit,parse_qs
from bs4 import BeautifulSoup,Comment,NavigableString,Tag
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.uni_web_pages import normalize,semester_head
from upb_sync.sources.paul_ics import SessionRaw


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


# Plan paul-timetable-fallback (D559): month view as fallback for an unusable ICS export. Entry over the menu link of
# the C4 page (C8, week view) and its "Monat" link; afterwards only the next/previous links of the month pages (C9).
# Every link is taken unchanged; anything not recognised is `paul_month_view_unknown`.

_DLL='https://paul.uni-paderborn.de/scripts/mgrqispi.dll'
_GERMAN_MONTHS=('Januar','Februar','März','April','Mai','Juni','Juli','August','September','Oktober','November','Dezember')
_ENTRY=re.compile(r'([0-9]{2}):([0-9]{2}) - ([0-9]{2}):([0-9]{2}) / (.*?) / (.+)',re.S)


@dataclass(frozen=True)
class MonthView:
    sessions: tuple
    next: tuple | None  # (URL, (year, month)) of the next month
    prev: tuple | None


def _view_unknown():
    return PaulPageError(ErrorCode.PAUL_MONTH_VIEW_UNKNOWN)


def _links(soup,prgname,pattern):
    """Distinct absolute PAUL links with exactly APPNAME=CampusNet, the PRGNAME and ARGUMENTS fully matching `pattern`."""
    found={}
    for a in soup.find_all('a',href=True):
        url=urljoin(_DLL,a['href']);u=urlsplit(url)
        if (u.scheme,u.netloc,u.path,u.fragment)!=('https','paul.uni-paderborn.de','/scripts/mgrqispi.dll',''):continue
        q=parse_qs(u.query,keep_blank_values=True)
        if set(q)!={'APPNAME','PRGNAME','ARGUMENTS'} or any(len(v)!=1 for v in q.values()):continue
        if q['APPNAME']!=['CampusNet'] or q['PRGNAME']!=[prgname]:continue
        m=re.fullmatch(pattern,q['ARGUMENTS'][0])
        if m:found[url]=m
    return found


def _one(found):
    if len(found)!=1:raise _view_unknown()
    return next(iter(found.items()))


def _template(text,template):
    try:return page(text,template)[0]
    except PaulPageError:raise _view_unknown() from None


def scheduler_menu_link(text,session):
    """C4 page: the menu link "Stundenplan" (current week, full week) and the person number in it."""
    soup=_template(text,'scheduler_export.htm')
    url,m=_one(_links(soup,'SCHEDULER',rf'-N{re.escape(session)},-N000440,-A,-A,-N1,-N([0-9]{{4,15}}),-N0'))
    return url,m[1]


def month_entry_link(text,session,person):
    """C8 page (week view): the link "Monat" with the first of a month."""
    soup=_template(text,'week.htm')
    url,m=_one(_links(soup,'MONTH',rf'-N{re.escape(session)},-N000440,-A01\.([0-9]{{2}})\.([0-9]{{4}}),-A,-N{re.escape(person)}'))
    month=(int(m[2]),int(m[1]))
    if not 1<=month[1]<=12:raise _view_unknown()
    return url,month


def _skip(soup,session,person,direction,month):
    found=_links(soup,'MONTH',rf'-N{re.escape(session)},-N000440,-A[0-9]{{2}}\.[0-9]{{2}}\.[0-9]{{4}},-A{direction},-N{re.escape(person)}')
    if len(found)!=1:return None
    y,m=month;m+=1 if direction=='N' else -1
    return next(iter(found)),((y+1,1) if m==13 else (y-1,12) if m==0 else (y,m))


def _clean(node):
    """Child elements of `node`; any other non-blank text (comments aside) makes the page unknown."""
    elements=[]
    for c in node.children:
        if isinstance(c,Comment):continue
        if isinstance(c,NavigableString):
            if c.strip():raise _view_unknown()
            continue
        if isinstance(c,Tag):elements.append(c)
    return elements


def _leaf(node):
    """Normalised text of an element without child elements (comments aside)."""
    if node.find(True) is not None:raise _view_unknown()
    return ' '.join(''.join(c for c in node.children if isinstance(c,NavigableString) and not isinstance(c,Comment)).split())


_WEEKDAYS=('Montag','Dienstag','Mittwoch','Donnerstag','Freitag','Samstag','Sonntag')


def _grid_cells(grid):
    """Code review TTF-C1: the grid hierarchy against an allow-list. Rows `tr` without attributes; the head row `th#KW`
    and the seven weekday heads; every further row one week number `th.nb.KW_month` with one link and 1–7 day cells
    `td.tbMonthDayCell`. Any other element, attribute class or text is unknown."""
    rows=_clean(grid)
    if len(rows)<2 or any(r.name!='tr' or r.attrs for r in rows):raise _view_unknown()
    head=_clean(rows[0])
    if [c.name for c in head]!=['th']*8 or head[0].get('id')!='KW' or head[0].get('class') or _leaf(head[0])!='KW':raise _view_unknown()
    for th,name in zip(head[1:],_WEEKDAYS):
        if th.get('class')!=['monthColHead'] or th.get('id')!=name or _leaf(th)!=name:raise _view_unknown()
    cells=[]
    for row in rows[1:]:
        found=_clean(row)
        if not 2<=len(found)<=8 or found[0].name!='th' or found[0].get('class')!=['nb','KW_month']:raise _view_unknown()
        week=_clean(found[0])
        if len(week)!=1 or week[0].name!='a' or not re.fullmatch(r'[0-9]{1,2}',_leaf(week[0])):raise _view_unknown()
        if any(td.name!='td' or td.get('class')!=['tbMonthDayCell'] for td in found[1:]):raise _view_unknown()
        cells.extend(found[1:])
    return cells


def _day(div,n,year,month):
    children=_clean(div)
    if not children or children[0].name!='div' or children[0].get('class')!=['tbsubhead']:raise _view_unknown()
    head=_clean(children[0])
    if len(head)!=1 or head[0].name!='a' or _leaf(head[0])!=str(n):raise _view_unknown()
    sessions=[]
    for c in children[1:]:
        if c.name!='div' or c.get('class')!=['appMonth']:raise _view_unknown()
        inner=[e for e in _clean(c) if e.name!='br']
        if len(inner)!=1 or inner[0].name!='a' or inner[0].get('class')!=['apmntLink'] or inner[0].find(True) is not None:raise _view_unknown()
        a=inner[0];m=_ENTRY.fullmatch(a.get('title',''))
        if not m:raise _view_unknown()
        try:
            begin=datetime(year,month,n,int(m[1]),int(m[2]));finish=datetime(year,month,n,int(m[3]),int(m[4]))
        except ValueError:raise _view_unknown() from None
        title=' '.join(m[6].split());location=' '.join(m[5].split()) or None
        if finish<begin or not title or not ' '.join(a.get_text().split()).startswith(f'{m[1]}:{m[2]} - '):raise _view_unknown()
        sessions.append((begin,finish,location,title))
    return sessions


def month_view(text,session,person,expected):
    """C9 page of the month `expected` (year, month): every entry, checked one to one against its containers."""
    soup=_template(text,'month.htm');year,month=expected
    try:
        head=soup.select('div.tbhead')
        if len(head)!=1 or ' '.join(head[0].get_text().split())!=f'{_GERMAN_MONTHS[month-1]} {year}':raise _view_unknown()
        grid=soup.select('table#tbMonth')
        if len(grid)!=1:raise _view_unknown()
        grid=grid[0];days=[];sessions=[]
        for td in _grid_cells(grid):
            inner=_clean(td)
            if len(inner)!=1 or inner[0].name!='div':raise _view_unknown()
            div=inner[0];classes=div.get('class') or []
            if classes==['tbMonthDay','nb','emptyDay']:
                empty=_clean(div)
                if len(empty)!=1 or empty[0].name!='img' or empty[0].get('alt')!='empty' or _leaf(empty[0]):raise _view_unknown()
                continue
            if classes!=['tbMonthDay'] or not re.fullmatch(r'\s*[0-9]{1,2}',div.get('title','')):raise _view_unknown()
            n=int(div['title']);days.append(n);sessions.extend(_day(div,n,year,month))
        last=((date(year+1,1,1) if month==12 else date(year,month+1,1))-timedelta(days=1)).day
        if days!=list(range(1,last+1)):raise _view_unknown()
        containers=soup.find_all(class_='appMonth');links=soup.find_all(class_='apmntLink')
        if len(containers)!=len(sessions) or len(links)!=len(sessions) or any(grid not in x.parents for x in (*containers,*links)):
            raise _view_unknown()
    except (ValueError,TypeError,AttributeError,KeyError):
        raise _view_unknown() from None
    return MonthView(tuple(SessionRaw(None,t,b,f,o) for b,f,o,t in sessions),_skip(soup,session,person,'N',expected),_skip(soup,session,person,'P',expected))
