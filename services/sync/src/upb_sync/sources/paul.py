"""PAUL fetch, pure preparation and separately released writing via C."""
import re
from dataclasses import dataclass,field,replace
from datetime import UTC,date,datetime
from upb_sync_core.storage import state as state_module
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import Area,AreaStatus
from upb_sync_core.net.context import Origin
from upb_sync.sources.paul_login import log_in,PaulLoginError,DLL
from upb_sync.sources.paul_pages import exams,semester_choice,export_form,export_link,page,PaulPageError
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


PaulPlan=SourcesPlan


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
    listings={};months={};error={};warnings=[]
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
        form=export_form(text);warnings.extend(form.warnings)
    except (*NET_ERROR,PaulPageError):form=None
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
                months[month]=reply.content(max_bytes=2*1024*1024)
        except NET_ERROR:months[month]=None
        except PaulPageError as exc:months[month]=None;error[key]=exc.error
    return PaulRaw(listings,months,error,tuple(warnings))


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
            sessions=read_ics(payload);events=[]
            for s in sessions:
                try:id=ids.paul_session(s.uid)
                except ValueError:raise PaulIcsError(ErrorCode.ICS_INVALID) from None
                events.append(Event(id,Source.PAUL,frozenset({Subsource.PAUL_ICS}),EventType.COURSE_EVENT,s.title,_time(s.begin,s.finish,s.begin.isoformat()+'–'+s.finish.isoformat()),True,Attribution.OPEN,now,location=s.location))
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
    return _plan('paul',files,full,areas,fetches,metrics,warnings,bq)


def write_paul(environment,plan,state,*,complete,delete=frozenset(),executable=None):
    return _write(environment,plan,state,complete=complete,delete=delete,executable=executable)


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
