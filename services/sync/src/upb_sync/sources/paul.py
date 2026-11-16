"""PAUL fetch, pure preparation and separately released writing via C."""
import re
from dataclasses import dataclass,field,fields,replace
from pathlib import PurePosixPath
from datetime import UTC,date,datetime
from upb_sync_core.storage import state as state_module
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import Area,AreaStatus
from upb_sync_core.net.context import Origin
from upb_sync.sources.paul_login import log_in,PaulLoginError,DLL
from upb_sync.sources.paul_pages import exams,semester_choice,export_form,export_link,page,PaulPageError,scheduler_menu_link,month_entry_link,month_view,module_list,module_details
from upb_sync.sources.paul_modules import Course,semester_weeks,overview
from upb_sync_core.storage.storage import SecretInOutput
from upb_sync.sources.paul_ics import read as read_ics,PaulIcsError
from upb_sync.sources.uni_web import (SourcesPlan,_file,_plan,_plan_rules,_boundaries,_fallback_boundary,_time,_iso,_write,NET_ERROR)
from upb_sync_core.events import ids
from upb_sync_core.events.coverage import WHOLE,month_intervals
from upb_sync_core.events.model import Event,Source,Subsource,EventType,Attribution,Caveat,Unknown
from upb_sync_core.events.semester import semester_of,name
from upb_sync_core.events.times import BERLIN


@dataclass(frozen=True)
class PaulRaw:
    exams: dict
    months: dict
    error: dict = field(default_factory=dict)
    warnings: tuple = ()
    modules: object = None  # plan paul-modules: ModulesRaw, or the ErrorCode of a failed reading; None = not read


@dataclass(frozen=True)
class ModulesRaw:
    """Module overview (C10) and details (C11) of the current semester (plan paul-modules D564)."""
    semester: str
    modules: tuple


@dataclass(frozen=True)
class MonthSessions:
    """Sessions of one month read from the month view (plan paul-timetable-fallback D559)."""
    sessions: tuple


@dataclass(frozen=True)
class PaulPlan(SourcesPlan):
    modules: tuple = ()  # (path, bytes) of general/modules.md (D566)

MAX_MODULES=60  # at most this many C11 per run (D564)


def _request(client,prg,session,menu,semester=None):
    args=f'-N{session},-N{menu},'+(f'-N{semester}' if semester else '')
    return client.send('GET',DLL,query=dict(APPNAME='CampusNet',PRGNAME=prg,ARGUMENTS=args))


def _html(reply):
    with reply:
        if reply.status!=200:return None
        return reply.content(max_bytes=2*1024*1024).decode('utf-8-sig')


def _months(now,finish):
    result=[];m=(now.year,now.month)
    while m<=(finish.year,finish.month):
        result.append(m);j,n=m;m=(j+1,1) if n==12 else (j,n+1)
    return tuple(result)


def read_paul(environment,state,*,now):
    session=log_in(environment);client=environment.client
    boundaries=_boundaries(state);current=semester_of(now.astimezone(BERLIN).date(),boundaries)
    boundary=next((g for g in boundaries if g.name==current),_fallback_boundary(current))
    listings={};months={};error={};warnings=[];export_text=None
    try:
        text=_html(_request(client,'EXAMREGISTRATION',session,'000534'))
        if text is None:raise PaulPageError(ErrorCode.PAUL_PAGE_UNKNOWN)
        options=semester_choice(text)
        for option in options:
            sem=name(option.kind,option.year)
            if _fallback_boundary(sem).begin<boundary.begin:continue
            try:
                listings[sem]=text if option.chosen else _html(_request(client,'EXAMREGISTRATION',session,'000534',option.id))
                if listings[sem] is not None:
                    chosen=[o for o in semester_choice(listings[sem]) if o.chosen]
                    if len(chosen)!=1 or name(chosen[0].kind,chosen[0].year)!=sem:
                        listings[sem]=None;error['paul:exams:'+sem]=ErrorCode.PAUL_EXAMS_UNKNOWN
            except (*NET_ERROR,PaulPageError):listings[sem]=None
        if current not in listings:listings[current]=None
    except (*NET_ERROR,PaulPageError):listings[current]=None
    destination_months=_months(now.astimezone(BERLIN),boundary.finish)
    try:
        text=_html(_request(client,'SCHEDULER_EXPORT',session,'000441'))
        if text is None:raise PaulPageError(ErrorCode.PAUL_PAGE_UNKNOWN)
        form=export_form(text);warnings.extend(form.warnings);export_text=text
    except (*NET_ERROR,PaulPageError):form=None
    fallback=[]
    for month in destination_months:
        key='paul:sessions:%04d-%02d'%month
        if form is None or month not in form.months:
            months[month]=None;error[key]=ErrorCode.PAUL_MONTH_MISSING if form else ErrorCode.PAUL_PAGE_UNKNOWN
            continue
        try:
            val='Y%04dM%02d'%month
            text=_html(client.send('POST',DLL,form=dict(APPNAME='CampusNet',PRGNAME='SCHEDULER_EXPORT_START',ARGUMENTS='sessionno,menuid,date',sessionno=session,menuid='000441',month=val,week='0',date=val)))
            if text is None:raise PaulPageError(ErrorCode.PAUL_PAGE_UNKNOWN)
            warnings.extend(page(text,'download_printed_files.htm')[1])
            link=export_link(text);environment.register.remember(link);environment.context.remember_link(link,Origin(rule='C5'))
            with client.send('GET',link) as reply:
                if reply.status!=200 or reply.head.get('content-type','').split(';')[0].strip().lower()!='text/calendar':raise PaulPageError(ErrorCode.PAUL_PAGE_UNKNOWN)
                payload=reply.content(max_bytes=2*1024*1024)
            read_ics(payload)  # D558: only a completely readable export counts as usable
            months[month]=payload
        except NET_ERROR:months[month]=None
        except (PaulPageError,PaulIcsError) as exc:months[month]=None;error[key]=exc.error;fallback.append(month)
    reasons={m:error.get('paul:sessions:%04d-%02d'%m) for m in destination_months}  # D562: known error of the ICS path, kept if the fallback fails
    if fallback:_read_month_view(environment,session,export_text,fallback,destination_months,months,error)
    for month in destination_months:  # D562: which path delivered each month, value-free
        payload=months.get(month);path='ics' if isinstance(payload,bytes) else 'month_view' if isinstance(payload,MonthSessions) else 'none'
        environment.log.event(source='paul',step='paul_sessions',ids=[month[0]*100+month[1]],comparison=path,error=reasons.get(month))
    return PaulRaw(listings,months,error,tuple(warnings),_read_modules(environment,session,current))


def _read_modules(environment,session,current):
    """D564: C10 once (default view, current semester), then C11 for every row via its unchanged link; all or nothing.
    Link, third element and `-A` blob of every row are registered as secrets before the first C11 (review PM-R2)."""
    client=environment.client;modules=[]
    try:
        text=_html(_request(client,'MYMODULES',session,'000458'))
        if text is None:raise PaulPageError(ErrorCode.PAUL_MODULES_UNKNOWN)
        rows=module_list(text,session,current).rows
        for row in rows:
            for secret in (row.url,row.third,row.blob):environment.register.remember(secret)
            environment.context.remember_link(row.url,Origin(rule='C10'))
        if len(rows)>MAX_MODULES:raise PaulPageError(ErrorCode.PAUL_MODULES_UNKNOWN)
        for row in rows:
            text=_html(client.send('GET',row.url))
            if text is None:raise PaulPageError(ErrorCode.PAUL_MODULES_UNKNOWN)
            modules.append(module_details(text,row))
    except NET_ERROR:error=ErrorCode.NET_ERROR
    except PaulPageError as exc:error=exc.error
    else:
        environment.log.event(source='paul',step='paul_modules',count=len(modules))
        return ModulesRaw(current,tuple(modules))
    environment.log.event(level='warning',source='paul',step='paul_modules',error=error,count=len(modules))
    return error


def _read_month_view(environment,session,export_text,fallback,window,months,error):
    """D559: C8 = menu link of the C4 page, C9 = "Monat" link of the C8 page, then only the next/previous links of the
    month pages, each taken unchanged; at most one C8 and len(window) + 1 C9 per run. An unknown page ends the chain:
    the months still open stay incomplete (no coverage, no deletion candidates)."""
    client=environment.client;pending=set(fallback);sent=0
    def follow(url,rule):
        environment.register.remember(url);environment.context.remember_link(url,Origin(rule=rule))
    try:
        url,person=scheduler_menu_link(export_text,session)
        environment.register.remember(person);follow(url,'C4')
        text=_html(client.send('GET',url))
        if text is None:raise PaulPageError(ErrorCode.PAUL_MONTH_VIEW_UNKNOWN)
        url,expected=month_entry_link(text,session,person);follow(url,'C8')
        while pending:
            if sent>len(window):raise PaulPageError(ErrorCode.PAUL_MONTH_VIEW_UNKNOWN)
            text=_html(client.send('GET',url));sent+=1
            if text is None:raise PaulPageError(ErrorCode.PAUL_MONTH_VIEW_UNKNOWN)
            view=month_view(text,session,person,expected)
            if expected in pending:
                months[expected]=MonthSessions(view.sessions);error.pop('paul:sessions:%04d-%02d'%expected,None);pending.discard(expected)
            if not pending:break
            step=view.prev if min(pending)<expected else view.next
            if step is None:raise PaulPageError(ErrorCode.PAUL_MONTH_VIEW_UNKNOWN)
            url,expected=step;follow(url,'C9')
    except NET_ERROR:pass  # the open months keep the error of their ICS export
    except PaulPageError as exc:
        for month in pending:error['paul:sessions:%04d-%02d'%month]=exc.error
        environment.log.event(level='warning',source='paul',step='paul_month_view',error=exc.error,count=len(pending))


def session_events(sessions,now):
    """D560: the same events from the ICS export and the month view. Key = local start minute and title hash; grouped
    by the key without suffix; different titles in one group are a collision, equal titles are siblings `~2`, `~3` …
    sorted by exact start, end and location (none first)."""
    groups={}
    for s in sessions:
        title=ids.session_title(s.title)
        try:base=ids.paul_session_base(s.begin,title)
        except ValueError:raise PaulIcsError(ErrorCode.ICS_INVALID) from None
        groups.setdefault(base,[]).append((s,title))
    events=[]
    for members in groups.values():
        if len({t for _,t in members})>1:raise PaulIcsError(ErrorCode.PAUL_SESSION_ID_COLLISION)
        members.sort(key=lambda x:(x[0].begin,x[0].finish,x[0].location is not None,x[0].location or ''))
        for n,(s,title) in enumerate(members,1):
            id=ids.paul_session_key(s.begin,title,None if n==1 else n)
            events.append(Event(id,Source.PAUL,frozenset({Subsource.PAUL_ICS}),EventType.COURSE_EVENT,title,_time(s.begin,s.finish,s.begin.isoformat()+'–'+s.finish.isoformat()),True,Attribution.OPEN,now,location=s.location))
    return events


def _courses(manifest,sem,lv):
    """Course of a course number: every manifest course of the semester whose short name contains it (§4)."""
    match={int(k) for k,c in manifest['courses'].items()
           if c['semester']==sem and re.search(r'(?<![A-Za-z0-9])'+re.escape(lv)+r'(?![A-Za-z0-9])',c['shortname'])}
    return next(iter(match)) if len(match)==1 else None


def prepare_paul(environment,unparsed,*,now):
    state=state_module.load(environment.storage);boundaries=_boundaries(state)
    files={};areas=[];warnings=list(unparsed.warnings);full=set();fetches={};metrics={};bq={};new_exams={}
    if not any(g.begin<=now.astimezone(BERLIN).date()<=g.finish for g in boundaries):warnings.append(ErrorCode.SEMESTER_BOUNDARIES_FALLBACK)
    for sem,text in sorted(unparsed.exams.items()):
        key,d=_file(environment,sem);files[key]=d;bname='paul:exams:'+sem
        try:
            if text is None:raise PaulPageError(unparsed.error.get(bname,ErrorCode.PAUL_EXAMS_UNKNOWN))
            listing=exams(text);warnings.extend(listing.warnings);events=[]
            for p in listing.exams:
                course=_courses(state.manifest,sem,p.paul_course_number)
                time=_time(p.begin,p.finish,p.raw_text) if p.begin else Unknown(p.raw_text)
                try:id=ids.paul_exam_provisional(p.paul_course_number,p.label)
                except ValueError:raise PaulPageError(ErrorCode.PAUL_EXAMS_UNKNOWN) from None
                events.append(Event(id,Source.PAUL,frozenset({Subsource.PAUL_EXAMS}),EventType.EXAM,p.lv_title+' – '+p.label,time,True,Attribution.SAFE if course else Attribution.OPEN,now,
                    caveats=frozenset({Caveat.ID_PROVISIONAL}),course=course,paul_course_number=p.paul_course_number))
            files[key]=replace(d,new=tuple(events),coverage={Subsource.PAUL_EXAMS:WHOLE});new_exams[sem]=tuple(events)
            full.add(Subsource.PAUL_EXAMS);areas.append(Area(bname,AreaStatus.COMPLETE));bq[bname]=Subsource.PAUL_EXAMS
            fetches['paul-exams:'+sem]=(Subsource.PAUL_EXAMS,{'fetched':_iso(now)},(key,))
            metrics['paul_exams_'+sem.replace('-','_').lower()]=len(events)
        except PaulPageError as exc:
            warnings.append(exc.error);areas.append(Area(bname,AreaStatus.INCOMPLETE,exc.error))
    for month,payload in sorted(unparsed.months.items()):
        sem=semester_of(date(*month,1),boundaries);key='timetable-'+sem
        if key not in files:k,d=_file(environment,sem,True);files[k]=d
        d=files[key];bname='paul:sessions:%04d-%02d'%month
        try:
            if payload is None:raise PaulIcsError(unparsed.error.get(bname,ErrorCode.ICS_INVALID))
            events=session_events(payload.sessions if isinstance(payload,MonthSessions) else read_ics(payload),now)
            present={t.id:t for t in d.new}
            if any(t.id in present and present[t.id]!=t for t in events):raise PaulIcsError(ErrorCode.ICS_INVALID)
            present.update({t.id:t for t in events});intervals=(*d.coverage.get(Subsource.PAUL_ICS,()),*month_intervals([month]))
            files[key]=replace(d,new=tuple(present.values()),coverage={Subsource.PAUL_ICS:intervals})
            full.add(Subsource.PAUL_ICS);areas.append(Area(bname,AreaStatus.COMPLETE));bq[bname]=Subsource.PAUL_ICS
            i=month_intervals([month])[0]
            fetches['paul-ics:%04d-%02d'%month]=(Subsource.PAUL_ICS,{'fetched':_iso(now),'from':_iso(i.from_),'until':_iso(i.until)},(key,))
            metrics['paul_sessions_%04d_%02d'%month]=len(events)
        except PaulIcsError as exc:
            warnings.append(exc.error);areas.append(Area(bname,AreaStatus.INCOMPLETE,exc.error))
    lectures=state.fetches.get('uni-web',{}).get('lecture_periods',{})
    covered,rb,rw,_=_plan_rules(environment,files,boundaries,lectures,now,new_exams)
    areas.extend(rb);warnings.extend(rw)
    if covered:
        full.add(Subsource.RULES);fetches['rules']=(Subsource.RULES,{'fetched':_iso(now)},tuple(covered))
    for b in rb:bq[b.name]=Subsource.RULES
    modules=()
    if isinstance(unparsed.modules,ModulesRaw):
        sem=unparsed.modules.semester;key='general-'+sem
        general=files[key] if key in files else _file(environment,sem)[1]
        free=next((t.time for t in general.inventory.events if t.id==ids.uni_web(sem,'lecture-free-christmas')),None)
        weeks=semester_weeks(sem,lectures.get(sem),None if free is None else (free.start,free.finish))
        courses=[Course(PurePosixPath(c['path']).name,c['shortname']) for c in state.manifest['courses'].values() if c['semester']==sem]
        text=overview(sem,courses,unparsed.modules.modules,weeks)
        modules=((environment.storage.root/'data'/sem/'general'/'modules.md',text.encode()),)
        areas.append(Area('paul:modules',AreaStatus.COMPLETE));metrics['paul_modules']=len(unparsed.modules.modules)
    elif unparsed.modules is not None:
        warnings.append(unparsed.modules);areas.append(Area('paul:modules',AreaStatus.INCOMPLETE,unparsed.modules))
    plan=_plan('paul',files,full,areas,fetches,metrics,warnings,bq)
    return PaulPlan(**{f.name:getattr(plan,f.name) for f in fields(plan)},modules=modules)


def write_paul(environment,plan,state,*,complete,delete=frozenset(),executable=None):
    areas=_write(environment,plan,state,complete=complete,delete=delete,executable=executable)
    if any(b.name=='paul:write' for b in areas):return areas  # code review PMC-3: no modules.md after a failed write
    try:
        for path,payload in plan.modules:environment.storage.put(path,payload)  # D566: only on changed bytes
    except (OSError,SecretInOutput):
        environment.log.event(level='error',source='paul',error=ErrorCode.INTERNAL_ERROR,location='upb_sync.sources.paul:write_paul')
        return [*areas,Area('paul:write',AreaStatus.INCOMPLETE,ErrorCode.INTERNAL_ERROR)]
    return areas


class PaulSource:
    name='paul'
    needs_credentials=True

    def sync(self,environment):
        if environment.context.aborted:
            environment.log.event(level='error',source=self.name,error=ErrorCode.RUN_HALTED,location='upb_sync.sources.paul:sync')
            return [Area('paul',AreaStatus.INCOMPLETE,ErrorCode.RUN_HALTED)]
        now=datetime.now(UTC);state=state_module.load(environment.storage)
        try:unparsed=read_paul(environment,state,now=now)
        except PaulLoginError as exc:
            if exc.page is not None:  # D540: what the unrecognised C1/C2 page is, by fixed names only
                environment.log.event(source='paul',step='paul_page',comparison=exc.comparison,page=exc.page)
            environment.log.event(level='error',source='paul',error=exc.error,comparison=exc.comparison,location='upb_sync.sources.paul:sync')
            return [Area('paul:login',AreaStatus.INCOMPLETE,exc.error)]
        plan=prepare_paul(environment,unparsed,now=now)
        self.events_plan=plan  # for the deletion phase (plan deletion §3.5)
        areas=write_paul(environment,plan,state,complete=plan.complete)
        state_module.save(environment.storage,state)
        return areas
