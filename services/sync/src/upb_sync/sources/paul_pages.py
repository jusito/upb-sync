"""PAUL HTML as raw records; action links are never taken over."""
import re
from dataclasses import dataclass
from datetime import date,datetime,timedelta
from decimal import Decimal
from urllib.parse import urljoin,urlsplit,parse_qs
from bs4 import BeautifulSoup,Comment,NavigableString,Tag
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.events.semester import name as semester_name
from upb_sync.sources.uni_web_pages import normalize,semester_head
from upb_sync.sources.paul_ics import SessionRaw


class PaulPageError(ValueError):
    def __init__(self,error):
        super().__init__(error.value);self.error=error


# PAUL versions whose pages were checked against this parser (D569): 15.00.007 since about 2026-11-10.
KNOWN_VERSIONS=frozenset(('14.10.008','15.00.007'))
# PAUL marker for an exam without a booked date (D570): stays `unknown` with `raw_text`, no warning.
NO_DATE_BOOKED='k.Terminbuchung'


def page(text,template):
    soup=BeautifulSoup(text,'html.parser')
    comments='\n'.join(str(x) for x in soup.find_all(string=lambda x:isinstance(x,Comment)))
    if not re.search(r'filename:\s*'+re.escape(template)+r'(?:\s|$)',comments):
        raise PaulPageError(ErrorCode.PAUL_PAGE_UNKNOWN)
    version=re.search(r'version:\s*([^\s]+)',comments)
    warnings=() if version and version[1] in KNOWN_VERSIONS else (ErrorCode.PAUL_VERSION,)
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
        if any(p.begin is None and p.raw_text!=NO_DATE_BOOKED for p in result):warnings=(*warnings,ErrorCode.PAUL_DATE_UNKNOWN)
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


# Plan paul-modules (D564): module overview MYMODULES (C10) and module details MODULEDETAILS (C11). Every element of the
# module table and of the course table is classified (review PM-R1); anything not recognised is `paul_modules_unknown`.
# Person names (heading, "Modulverantwortliche", lecturers) are never evaluated, stored or logged (code review PMC-4).

_MODULE=re.compile(r'[A-Z]\.[0-9]{3}\.[0-9]{4}')
_CREDITS=re.compile(r'[0-9]{1,3},[0-9]')
_ELEMENT=re.compile(r'K\.[0-9]{3}\.[0-9]{5}')
_LV=re.compile(r'L\.[0-9]{3}\.[0-9]{5,6}')  # six digits: project groups (L-MOD3)


@dataclass(frozen=True)
class ModuleRow:
    number: str
    name: str
    credits: Decimal
    url: str
    third: str  # third ARGUMENTS element (15 digits); secret, never logged
    blob: str  # opaque `-A` value; secret, never logged


@dataclass(frozen=True)
class ModuleList:
    rows: tuple


@dataclass(frozen=True)
class CourseElement:
    number: str
    name: str
    mandatory: bool
    courses: tuple  # course numbers L.xxx.xxxxx


@dataclass(frozen=True)
class ModuleDetails:
    number: str
    name: str
    credits: Decimal
    duration: int
    electives: int
    context: tuple
    elements: tuple


def _modules_unknown():
    return PaulPageError(ErrorCode.PAUL_MODULES_UNKNOWN)


def _module_children(node):
    """Child elements; non-blank text (comments aside) is unknown."""
    try:return _clean(node)
    except PaulPageError:raise _modules_unknown() from None


def _text(node):
    return ' '.join(node.get_text(' ').split())


def _credits(text):
    if not _CREDITS.fullmatch(text):raise _modules_unknown()
    return Decimal(text.replace(',','.'))


def _detail_link(a,session):
    """C11 link: exactly `-N<session>,-N000458,-N<15 digits>,-A<16–2048 of [A-Za-z0-9-]>` (L-MOD1, review PM-R2)."""
    found=_links(BeautifulSoup(str(a),'html.parser'),'MODULEDETAILS',rf'-N{re.escape(session)},-N000458,-N([0-9]{{15}}),-A([A-Za-z0-9-]{{16,2048}})')
    if len(found)!=1:raise _modules_unknown()
    return next(iter(found.items()))


def module_list(text,session,current):
    """C10 page: the rows of the module table; the chosen semester must be `current` (e.g. WS2026-27)."""
    try:soup,_=page(text,'mymodules.htm')
    except PaulPageError:raise _modules_unknown() from None
    try:
        select=soup.select('select#semester')
        if len(select)!=1:raise _modules_unknown()
        chosen=[o for o in select[0].select('option') if o.has_attr('selected')]
        if len(chosen)!=1:raise _modules_unknown()
        if semester_name(*semester_head(chosen[0].get_text(' ',strip=True)))!=current:raise _modules_unknown()
        tables=[t for t in soup.find_all('table') if t.find('th',id='Modulverantwortliche') or t.find('a',href=re.compile('PRGNAME=MODULEDETAILS'))]
        if len(tables)!=1:raise _modules_unknown()
        parts=_module_children(tables[0])
        if [p.name for p in parts]!=['thead','tbody']:raise _modules_unknown()
        head=_module_children(parts[0])
        if len(head)!=1 or head[0].name!='tr' or head[0].get('class')!=['tbsubhead','rw-hide']:raise _modules_unknown()
        cells=_module_children(head[0])
        if [c.name for c in cells]!=['th']*5 or [_text(c) for c in cells]!=['','Nr.','Name','Modulverantwortliche','Credits']:raise _modules_unknown()
        result=[]
        for tr in _module_children(parts[1]):
            if tr.name!='tr' or tr.get('class')!=['tbdata']:raise _modules_unknown()
            tds=_module_children(tr)
            if [td.name for td in tds]!=['td']*5 or [td.get('class') for td in tds]!=[['rw',f'rw-mod-{k}'] for k in ('logo','no','name','prof','credits')]:
                raise _modules_unknown()
            if _module_children(tds[0]) or _text(tds[0]):raise _modules_unknown()
            number=_text(tds[1])
            if tds[1].find(True) is not None or not _MODULE.fullmatch(number):raise _modules_unknown()
            links=_module_children(tds[2])
            if len(links)!=1 or links[0].name!='a' or links[0].find(True) is not None:raise _modules_unknown()
            url,m=_detail_link(links[0],session)
            name=_text(links[0])
            if not name:raise _modules_unknown()
            result.append(ModuleRow(number,name,_credits(_text(tds[4])),url,m[1],m[2]))
        if not result or len({r.number for r in result})!=len(result):raise _modules_unknown()  # empty list: PM-R1
        if len(soup.find_all('a',href=re.compile('PRGNAME=MODULEDETAILS')))!=len(result):raise _modules_unknown()
    except (ValueError,TypeError,AttributeError,KeyError):
        raise _modules_unknown() from None
    return ModuleList(tuple(result))


def _labels(td):
    """Head block of the module details: `<b>Label: </b>` value up to the next `<br>`, every label with its values."""
    found={}
    for b in td.find_all('b',recursive=False):
        label=_text(b).removesuffix(':').strip();value=[]
        if label=='Modulverantwortliche':continue  # persons: not taken over (code review PMC-4)
        for s in b.next_siblings:
            if isinstance(s,Tag) and s.name in ('br','b'):break
            if isinstance(s,Comment):continue
            value.append(s.get_text(' ') if isinstance(s,Tag) else str(s))
        found.setdefault(label,[]).append(' '.join(' '.join(value).split()))
    return found


def _cluster_cell(td):
    """Last cell of a course row: empty, or exactly the link "Verbundene Veranstaltungen" to COURSEOFFERINGCLUSTER
    (L-MOD3; never requested, no rule allows it)."""
    links=_module_children(td)
    if not links:
        if _text(td):raise _modules_unknown()
        return
    if len(links)!=1 or links[0].name!='a' or links[0].find(True) is not None or _text(links[0])!='Verbundene Veranstaltungen':raise _modules_unknown()
    q=parse_qs(urlsplit(urljoin(_DLL,links[0].get('href',''))).query)
    if q.get('PRGNAME')!=['COURSEOFFERINGCLUSTER']:raise _modules_unknown()


def _course_table(soup):
    tables=[t for t in soup.find_all('table') if t.find('caption',recursive=False) and _text(t.find('caption',recursive=False))=='Kurse']
    if not tables:return (),0
    if len(tables)!=1:raise _modules_unknown()
    rows=_module_children(tables[0])
    if not rows or rows[0].name!='caption':raise _modules_unknown()
    rows=rows[1:]
    if not rows or rows[0].name!='tr' or rows[0].get('class')!=['tbsubhead','rw-hide']:raise _modules_unknown()
    if [c.name for c in _module_children(rows[0])]!=['td']*7 or [_text(c) for c in _module_children(rows[0])]!=['','Nummer','Name','Pflicht','Semester','Credits','']:
        raise _modules_unknown()
    elements=[];lvs=0
    for tr in rows[1:]:
        tds=_module_children(tr) if tr.name=='tr' else None
        if tds is None or len(tds)!=7 or any(td.name!='td' for td in tds):raise _modules_unknown()
        if tr.get('class')==['tbsubhead']:
            if [td.get('class') for td in tds[:6]]!=[['rw',f'rw-detail-{k}'] for k in ('logo','courseno','name','mandatory','semester','credits')]:raise _modules_unknown()
            number=_text(tds[1]);mandatory=_text(tds[3])
            if not _ELEMENT.fullmatch(number) or mandatory not in ('Ja','Nein'):raise _modules_unknown()
            if _text(tds[5]):_credits(_text(tds[5]))  # course element credits are checked, never used (PM: 0,0 for RWCE)
            # code review PMC-1: logo and last cell empty, semester cell empty or a small number (observed "1", L-MOD3)
            if any(td.find(True) is not None for td in (tds[0],tds[4],tds[6])) or _text(tds[0]) or _text(tds[6]):raise _modules_unknown()
            if not re.fullmatch(r'(?:[0-9]{1,2})?',_text(tds[4])):raise _modules_unknown()
            elements.append([number,_text(tds[2]),mandatory=='Ja',[]])
        elif tr.get('class')==['tbdata']:
            if not elements:raise _modules_unknown()
            links=[_module_children(td) for td in (tds[1],tds[2],tds[4])]
            if any(len(x)!=1 or x[0].name!='a' or x[0].find(True) is not None for x in links):raise _modules_unknown()
            lv=_text(links[0][0]);sem=_text(links[2][0])
            if not _LV.fullmatch(lv):raise _modules_unknown()
            if sem:semester_head(sem)
            if any(_text(td) for td in (tds[0],tds[3],tds[5])) or any(_module_children(td) for td in (tds[0],tds[3],tds[5])):raise _modules_unknown()
            _cluster_cell(tds[6])
            elements[-1][3].append(lv);lvs+=1
        else:raise _modules_unknown()
    return tuple(CourseElement(n,t,m,tuple(c)) for n,t,m,c in elements),lvs


def module_details(text,row):
    """C11 page of the module `row`: duration, electives, credits (equal to the row), context and course table."""
    try:soup,_=page(text,'moduledetails.htm')
    except PaulPageError:raise _modules_unknown() from None
    try:
        h1=soup.find_all('h1')
        if len(h1)!=1 or _text(h1[0]).split(' ',1)[0]!=row.number:raise _modules_unknown()
        heads=[td for td in soup.find_all('td') if any(_text(b)=='Kontext:' for b in td.find_all('b',recursive=False))]
        if len(heads)!=1:raise _modules_unknown()
        labels=_labels(heads[0])
        if any(len(labels.get(k,()))!=1 for k in ('Kontext','Dauer','Anzahl Wahlkurse','Credits')):raise _modules_unknown()
        duration=labels['Dauer'][0];electives=labels['Anzahl Wahlkurse'][0]
        if not re.fullmatch(r'[1-8]',duration) or not re.fullmatch(r'[0-9]{1,2}',electives):raise _modules_unknown()
        if _credits(labels['Credits'][0])!=row.credits:raise _modules_unknown()
        study=heads[0].select('span.breadcrumb-study')
        if len(study)!=1 or not _text(study[0]):raise _modules_unknown()
        path=[_text(s) for s in heads[0].select('nav.breadcrumb ol > li > span[title]')]
        current=heads[0].select('nav.breadcrumb ol > li > span.breadcrumb-current')
        if len(current)!=1 or not path or path[-1]!=_text(current[0]) or not all(path):raise _modules_unknown()
        elements,lvs=_course_table(soup)
        if len(soup.find_all('a',href=re.compile('PRGNAME=COURSEDETAILS')))!=3*lvs:raise _modules_unknown()
    except (ValueError,TypeError,AttributeError,KeyError):
        raise _modules_unknown() from None
    return ModuleDetails(row.number,row.name,row.credits,int(duration),int(electives),(_text(study[0]),*path[:-1]),elements)
