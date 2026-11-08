"""Read Uni-Web, then write events that can be planned independently, together with PAUL."""
from dataclasses import dataclass,replace
from datetime import UTC,date,datetime
from pathlib import Path
from upb_sync_core.storage import state as state_module
from upb_sync_core.storage.storage import SecretInOutput
from upb_sync_core.output.errors import ErrorCode
from upb_sync.deadlines.rule_file import load,RulesInvalid
from upb_sync.deadlines.calculation import calculate,ReferenceMissing
from upb_sync_core.run import Area,AreaStatus
from upb_sync_core.net import rules
from upb_sync_core.net.response import ResponseTooLarge,ReplyWithheld,NetError
from upb_sync_core.net.client import PolicyRejected
from upb_sync.sources.uni_web_pages import read_events,deadlines_hash,UniWebError
from upb_sync_core.events import ids
from upb_sync_core.events.coverage import WHOLE
from upb_sync_core.events.model import Event,Date,TimePoint,Unknown,Source,Subsource,EventType,Attribution,Caveat
from upb_sync_core.events.semester import SemesterBoundary,semester_of,name
from upb_sync_core.events.times import from_local_time,BERLIN
from upb_sync_core.events.store import read,write
from upb_sync_core.events.merge import Resolution, check_executable, merge
from upb_sync_core.events.panda import EVENTS,GENERAL,TIMETABLE

W1='https://'+rules.HOST_UNIWEB+'/zv/3-3/studienorganisation/termine/'
W2='https://'+rules.HOST_UNIWEB+'/studium/paul-info/fristen-und-termine'
NET_ERROR=(NetError,ResponseTooLarge,ReplyWithheld,PolicyRejected,UnicodeError)


@dataclass(frozen=True)
class UniWebRaw:
    events: str | None
    deadlines: str | None


@dataclass(frozen=True)
class FilePlan:
    path: Path
    inventory: object
    new: tuple
    coverage: dict


@dataclass(frozen=True)
class SourcesPlan:
    name: str
    files: dict
    complete: frozenset
    areas: tuple
    fetches: dict
    metrics: dict
    warnings: tuple
    area_sources: dict


UniWebPlan=SourcesPlan


def _iso(dt):return dt.astimezone(UTC).isoformat().replace('+00:00','Z')


def _boundaries(state):
    try:return tuple(SemesterBoundary.from_json(x) for x in state.fetches.get('uni-web',{}).get('semester_boundaries',()))
    except (ValueError,TypeError):return ()


def _fallback_boundary(sem):
    year=int(sem[2:6])
    if sem.startswith('WS'):return SemesterBoundary(sem,date(year,10,1),date(year+1,3,31))
    return SemesterBoundary(sem,date(year,4,1),date(year,9,30))


def _file(u,sem,timetable=False):
    entry_key=('timetable-' if timetable else 'general-')+sem
    path=u.storage.root/'data'/sem/GENERAL/(TIMETABLE if timetable else EVENTS)
    return entry_key,FilePlan(path,read(u.storage,entry_key,path),(),{})


def _time(begin,finish,raw_text=None):
    if type(begin) is date:return Date(begin,finish,raw_text)
    start=from_local_time(begin,raw_text or begin.isoformat());end=from_local_time(finish,raw_text or finish.isoformat())
    if isinstance(start,Unknown) or isinstance(end,Unknown):return Unknown(raw_text or begin.isoformat()+'–'+finish.isoformat())
    return TimePoint(start.start,end.start,start.ambiguous or end.ambiguous,raw_text)


def _rule_semester(boundaries,today):
    current=semester_of(today,boundaries);g=next((g for g in boundaries if g.name==current),_fallback_boundary(current))
    later=sorted((x for x in boundaries if x.begin>g.finish),key=lambda x:x.begin)
    return (g,*(later[:1]))


def _rule_events(u,files,boundaries,lectures,now,new_exams):
    areas=[];warnings=[];coverage=set()
    try:file=load(u.storage.root/'config/deadline-rules.yaml')
    except FileNotFoundError:
        return {},(),(Area('rules',AreaStatus.INCOMPLETE,ErrorCode.RULES_MISSING),),(ErrorCode.RULES_MISSING,),None
    except (OSError,RulesInvalid):
        return {},(),(Area('rules',AreaStatus.INCOMPLETE,ErrorCode.RULES_INVALID),),(ErrorCode.RULES_INVALID,),None
    result={}
    for boundary in _rule_semester(boundaries,now.astimezone(BERLIN).date()):
        sem=boundary.name;key='general-'+sem
        if key not in files:
            k,d=_file(u,sem);files[k]=d
        d=files[key]
        if d.inventory.status=='locked':continue
        exams=new_exams.get(sem,tuple(t for t in d.inventory.events if t.subsources=={Subsource.PAUL_EXAMS}))
        exam_data=tuple((t.id.removeprefix('paul:exam:'),t.time.start.date() if isinstance(t.time,TimePoint) else t.time.start) for t in exams if not isinstance(t.time,Unknown))
        references={'semester.begin':boundary.begin,'semester.end':boundary.finish}
        if sem in lectures:references['lecture-period.begin']=date.fromisoformat(lectures[sem]['begin'])
        try:
            raw=calculate(file,sem,references=references,exams=exam_data)
            events=[]
            for r in raw:
                if not r.faculties&u.faculties:continue  # computed for the references, not chosen (D349)
                time=_time(datetime.combine(r.begin,r.time_start),datetime.combine(r.finish,r.time_end)) if r.time_start else Date(r.begin,r.finish)
                events.append(Event(ids.rule(sem,r.rule_id,r.exam),Source.RULES,frozenset({Subsource.RULES}),EventType(r.type),r.title,time,False,Attribution.OPEN,now,
                    caveats=frozenset({Caveat(r.caveats)}) if r.caveats else frozenset(),scope=r.scope))
            result[key]=tuple(events);coverage.add(key)
            areas.append(Area('rules:'+sem,AreaStatus.COMPLETE))
        except (ReferenceMissing,ValueError):
            warnings.append(ErrorCode.RULE_REFERENCE_MISSING);areas.append(Area('rules:'+sem,AreaStatus.INCOMPLETE,ErrorCode.RULE_REFERENCE_MISSING))
    return result,coverage,tuple(areas),tuple(warnings),file


def _plan_rules(u,files,boundaries,lectures,now,exams):
    new,covered,areas,warnings,file=_rule_events(u,files,boundaries,lectures,now,exams)
    for key,events in new.items():
        d=files[key];files[key]=replace(d,new=(*d.new,*events),coverage={**d.coverage,Subsource.RULES:WHOLE})
    return covered,areas,warnings,file


def prepare_uni_web(environment,unparsed,*,now):
    state=state_module.load(environment.storage);files={};areas=[];warnings=[];full=set();fetches={};metrics={};bq={}
    boundaries=_boundaries(state);lectures=state.fetches.get('uni-web',{}).get('lecture_periods',{})
    try:
        if unparsed.events is None:raise UniWebError(ErrorCode.UNIWEB_TABLE_UNKNOWN)
        lines=read_events(unparsed.events)
        if not any(z.label=='semester' for z in lines) and 'uni-web:table:rows' not in state.health:
            # D286 (2): without a baseline a table without semester row is no legitimate inventory
            environment.log.event(level='error',source='uni-web',error=ErrorCode.UNIWEB_TABLE_UNKNOWN,comparison='minimum')
            raise UniWebError(ErrorCode.UNIWEB_TABLE_UNKNOWN)
        boundaries=tuple(SemesterBoundary(name(z.kind,z.year),z.begin,z.finish) for z in lines if z.label=='semester')
        lectures={name(z.kind,z.year):{'begin':z.begin.isoformat(),'end':z.finish.isoformat()} for z in lines if z.label=='lecture-period'}
        for z in lines:
            sem=name(z.kind,z.year);key='general-'+sem
            if key not in files:k,d=_file(environment,sem);files[k]=d
            d=files[key]
            type={'semester':EventType.SEMESTER,'lecture-period':EventType.LECTURE_PERIOD,'lecture-free-christmas':EventType.LECTURE_FREE}.get(z.label,EventType.OTHER)
            if type==EventType.OTHER:warnings.append(ErrorCode.EVENT_LABEL_UNKNOWN)
            t=Event(ids.uni_web(sem,z.label),Source.UNI_WEB,frozenset({Subsource.UNI_WEB}),type,z.title,Date(z.begin,z.finish),True,Attribution.OPEN,now)
            files[key]=replace(d,new=(*d.new,t),coverage={Subsource.UNI_WEB:WHOLE})
        full.add(Subsource.UNI_WEB);areas.append(Area('uni-web:table',AreaStatus.COMPLETE));bq['uni-web:table']=Subsource.UNI_WEB
        fetches['uni-web']=(Subsource.UNI_WEB,dict(fetched=_iso(now),semester_boundaries=[g.to_json() for g in boundaries],lecture_periods=lectures),tuple(files))
        metrics['uniweb_rows']=len(lines)
    except UniWebError as exc:
        warnings.append(exc.error);areas.append(Area('uni-web:table',AreaStatus.INCOMPLETE,exc.error))
    covered,rb,rw,file=_plan_rules(environment,files,boundaries,lectures,now,{})
    areas.extend(rb);warnings.extend(rw)
    if covered:
        full.add(Subsource.RULES);fetches['rules']=(Subsource.RULES,{'fetched':_iso(now)},tuple(covered))
    for b in rb:bq[b.name]=Subsource.RULES
    try:
        if unparsed.deadlines is None:raise UniWebError(ErrorCode.DEADLINES_PAGE_UNKNOWN)
        sha=deadlines_hash(unparsed.deadlines);old=state.fetches.get('uni-web-deadlines',{})
        changed=old.get('changed',now.astimezone(BERLIN).date().isoformat()) if old.get('sha256')==sha else now.astimezone(BERLIN).date().isoformat()
        if file and date.fromisoformat(changed)>file.checked:warnings.append(ErrorCode.RULES_CHECK)
        fetches['uni-web-deadlines']=(Subsource.UNI_WEB,dict(sha256=sha,changed=changed),())
        full.add(Subsource.UNI_WEB);areas.append(Area('uni-web:deadlines',AreaStatus.COMPLETE));bq['uni-web:deadlines']=Subsource.UNI_WEB
    except UniWebError as exc:
        warnings.append(exc.error);areas.append(Area('uni-web:deadlines',AreaStatus.INCOMPLETE,exc.error))
    return _plan('uni-web',files,full,areas,fetches,metrics,warnings,bq)


def _plan(name,files,full,areas,fetches,metrics,warnings,bq):
    for key,d in files.items():
        if d.inventory.status=='locked':areas.append(Area(name+':events-inventory:'+key,AreaStatus.INCOMPLETE,ErrorCode.EVENTS_INVENTORY_INVALID))
    return SourcesPlan(name,files,frozenset(full),tuple(areas),fetches,metrics,tuple(sorted(set(warnings))),bq)


def resolve_sources(plan,delete,executable=None):
    """Target state per store of PAUL or Uni-Web, without writing (plan deletion §3.5): `merge` per file as in `_write`;
    no moves between files, so `phase_one` is `final`."""
    check_executable(plan,executable)
    result={}
    for key,d in plan.files.items():
        if d.inventory.status=='locked':continue
        together=merge(d.inventory.events,d.new,{h:a for h,a in d.coverage.items() if h in delete},
                       executable=None if executable is None else executable[key])
        result[key]=Resolution(together.events,together.events,frozenset())
    return result


def _write(environment,plan,state,*,complete,delete,executable=None):
    """`executable`: see `write_panda`; the second write of the deletion phase logs no warnings and metrics."""
    if not complete<=plan.complete or not delete<=complete:raise ValueError('deletion/completeness release')
    resolution=resolve_sources(plan,delete,executable)
    areas=[replace(b,status=AreaStatus.INCOMPLETE) if b.status==AreaStatus.COMPLETE and plan.area_sources.get(b.name) not in complete and b.name in plan.area_sources else b for b in plan.areas]
    if executable is None:
        for error in plan.warnings:environment.log.event(level='warning',source=plan.name,error=error,location='upb_sync.sources.uni_web:_write')
    try:
        for key,r in resolution.items():
            write(environment.storage,environment.register,key,plan.files[key].path,r.final)
            state.retired_stores.pop(key,None)  # written again: no longer removed on purpose (D289)
    except (OSError,SecretInOutput):
        environment.log.event(level='error',source=plan.name,error=ErrorCode.INTERNAL_ERROR,location='upb_sync.sources.uni_web:_write')
        return [*areas,Area(plan.name+':write',AreaStatus.INCOMPLETE,ErrorCode.INTERNAL_ERROR)]
    for key,(subsource,payload,files) in plan.fetches.items():
        if subsource in complete and all(plan.files[k].inventory.status!='locked' for k in files):state.fetches[key]=dict(payload)
    if executable is None:
        for key,val in plan.metrics.items():environment.log.event(level='info',source=plan.name,metric=key,value=val)
    return areas


def write_uni_web(environment,plan,state,*,complete,delete=frozenset(),executable=None):
    return _write(environment,plan,state,complete=complete,delete=delete,executable=executable)


class UniWebSource:
    name='uni-web'
    needs_credentials=False

    def sync(self,environment):
        if environment.context.aborted:
            environment.log.event(level='error',source=self.name,error=ErrorCode.RUN_HALTED,location='upb_sync.sources.uni_web:sync')
            return [Area(self.name,AreaStatus.INCOMPLETE,ErrorCode.RUN_HALTED)]
        payload=[]
        for url in (W1,W2):
            try:
                with environment.client.send('GET',url) as reply:
                    payload.append(reply.content(max_bytes=2*1024*1024).decode('utf-8-sig') if reply.status==200 else None)
            except NET_ERROR:payload.append(None)
        now=datetime.now(UTC);state=state_module.load(environment.storage)
        plan=prepare_uni_web(environment,UniWebRaw(*payload),now=now)
        self.events_plan=plan  # for the deletion phase (plan deletion §3.5)
        areas=write_uni_web(environment,plan,state,complete=plan.complete)
        state_module.save(environment.storage,state)
        return areas
