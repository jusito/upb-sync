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
from upb_sync_core.events.merge import merge

W1='https://'+rules.HOST_UNIWEB+'/zv/3-3/studienorganisation/termine/'
W2='https://'+rules.HOST_UNIWEB+'/studium/paul-info/fristen-und-termine'
NET_ERROR=(NetError,ResponseTooLarge,ReplyWithheld,PolicyRejected,UnicodeError)


@dataclass(frozen=True)
class UniWebRaw:
    cal_events: str | None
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
    dateien: dict
    complete: frozenset
    areas: tuple
    abrufe: dict
    metrics: dict
    warnings: tuple
    area_sources: dict


UniWebPlan=SourcesPlan


def _iso(dt):return dt.astimezone(UTC).isoformat().replace('+00:00','Z')


def _boundaries(state):
    try:return tuple(SemesterBoundary.from_json(x) for x in state.abrufe.get('uni-web',{}).get('semestergrenzen',()))
    except (ValueError,TypeError):return ()


def _fallback_boundary(sem):
    year=int(sem[2:6])
    if sem.startswith('WS'):return SemesterBoundary(sem,date(year,10,1),date(year+1,3,31))
    return SemesterBoundary(sem,date(year,4,1),date(year,9,30))


def _file(u,sem,timetable=False):
    entry_key=('stundenplan-' if timetable else 'allgemein-')+sem
    path=u.storage.root/'data'/sem/'allgemein'/('stundenplan.json' if timetable else 'termine.json')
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


def _rule_events(u,dateien,boundaries,lectures,now,new_exams):
    areas=[];warnings=[];coverage=set()
    try:file=load(u.storage.root/'config/deadline-rules.yaml')
    except FileNotFoundError:
        return {},(),(Area('regeln',AreaStatus.INCOMPLETE,ErrorCode.RULES_MISSING),),(ErrorCode.RULES_MISSING,),None
    except (OSError,RulesInvalid):
        return {},(),(Area('regeln',AreaStatus.INCOMPLETE,ErrorCode.RULES_INVALID),),(ErrorCode.RULES_INVALID,),None
    result={}
    for boundary in _rule_semester(boundaries,now.astimezone(BERLIN).date()):
        sem=boundary.name;key='allgemein-'+sem
        if key not in dateien:
            k,d=_file(u,sem);dateien[k]=d
        d=dateien[key]
        if d.inventory.status=='gesperrt':continue
        exams=new_exams.get(sem,tuple(t for t in d.inventory.cal_events if t.herkunft=={Subsource.PAUL_EXAMS}))
        exam_data=tuple((t.id.removeprefix('paul:pruefung:'),t.zeit.start.date() if isinstance(t.zeit,TimePoint) else t.zeit.start) for t in exams if not isinstance(t.zeit,Unknown))
        references={'semester.beginn':boundary.begin,'semester.ende':boundary.finish}
        if sem in lectures:references['vorlesungszeit.beginn']=date.fromisoformat(lectures[sem]['beginn'])
        try:
            raw=calculate(file,sem,references=references,exams=exam_data)
            cal_events=[]
            for r in raw:
                zeit=_time(datetime.combine(r.begin,r.time_start),datetime.combine(r.finish,r.time_end)) if r.time_start else Date(r.begin,r.finish)
                cal_events.append(Event(ids.rule(sem,r.rule_id,r.exam),Source.RULES,frozenset({Subsource.RULES}),EventType(r.typ),r.titel,zeit,False,Attribution.OPEN,now,
                    vorbehalt=frozenset({Caveat(r.vorbehalt)}) if r.vorbehalt else frozenset(),geltungsbereich=r.geltungsbereich))
            result[key]=tuple(cal_events);coverage.add(key)
            areas.append(Area('regeln:'+sem,AreaStatus.COMPLETE))
        except (ReferenceMissing,ValueError):
            warnings.append(ErrorCode.RULE_REFERENCE_MISSING);areas.append(Area('regeln:'+sem,AreaStatus.INCOMPLETE,ErrorCode.RULE_REFERENCE_MISSING))
    return result,coverage,tuple(areas),tuple(warnings),file


def _plan_rules(u,dateien,boundaries,lectures,now,exams):
    new,covered,areas,warnings,file=_rule_events(u,dateien,boundaries,lectures,now,exams)
    for key,cal_events in new.items():
        d=dateien[key];dateien[key]=replace(d,new=(*d.new,*cal_events),coverage={**d.coverage,Subsource.RULES:WHOLE})
    return covered,areas,warnings,file


def prepare_uni_web(environment,unparsed,*,now):
    state=state_module.load(environment.storage);dateien={};areas=[];warnings=[];full=set();abrufe={};metrics={};bq={}
    boundaries=_boundaries(state);lectures=state.abrufe.get('uni-web',{}).get('vorlesungszeiten',{})
    try:
        if unparsed.cal_events is None:raise UniWebError(ErrorCode.UNIWEB_TABLE_UNKNOWN)
        lines=read_events(unparsed.cal_events);boundaries=tuple(SemesterBoundary(name(z.kind,z.year),z.begin,z.finish) for z in lines if z.label=='semester')
        lectures={name(z.kind,z.year):{'beginn':z.begin.isoformat(),'ende':z.finish.isoformat()} for z in lines if z.label=='vorlesungszeit'}
        for z in lines:
            sem=name(z.kind,z.year);key='allgemein-'+sem
            if key not in dateien:k,d=_file(environment,sem);dateien[k]=d
            d=dateien[key]
            typ={'semester':EventType.SEMESTER,'vorlesungszeit':EventType.LECTURE_PERIOD,'vorlesungsfrei-weihnachten':EventType.LECTURE_FREE}.get(z.label,EventType.OTHER)
            if typ==EventType.OTHER:warnings.append(ErrorCode.EVENT_LABEL_UNKNOWN)
            t=Event(ids.uni_web(sem,z.label),Source.UNI_WEB,frozenset({Subsource.UNI_WEB}),typ,z.titel,Date(z.begin,z.finish),True,Attribution.OPEN,now)
            dateien[key]=replace(d,new=(*d.new,t),coverage={Subsource.UNI_WEB:WHOLE})
        full.add(Subsource.UNI_WEB);areas.append(Area('uni-web:tabelle',AreaStatus.COMPLETE));bq['uni-web:tabelle']=Subsource.UNI_WEB
        abrufe['uni-web']=(Subsource.UNI_WEB,dict(abgerufen=_iso(now),semestergrenzen=[g.to_json() for g in boundaries],vorlesungszeiten=lectures),tuple(dateien))
        metrics['uniweb_rows']=len(lines)
    except UniWebError as exc:
        warnings.append(exc.error);areas.append(Area('uni-web:tabelle',AreaStatus.INCOMPLETE,exc.error))
    covered,rb,rw,file=_plan_rules(environment,dateien,boundaries,lectures,now,{})
    areas.extend(rb);warnings.extend(rw)
    if covered:
        full.add(Subsource.RULES);abrufe['regeln']=(Subsource.RULES,{'abgerufen':_iso(now)},tuple(covered))
    for b in rb:bq[b.name]=Subsource.RULES
    try:
        if unparsed.deadlines is None:raise UniWebError(ErrorCode.DEADLINES_PAGE_UNKNOWN)
        sha=deadlines_hash(unparsed.deadlines);old=state.abrufe.get('uni-web-fristen',{})
        changed=old.get('geaendert',now.astimezone(BERLIN).date().isoformat()) if old.get('sha256')==sha else now.astimezone(BERLIN).date().isoformat()
        if file and date.fromisoformat(changed)>file.checked:warnings.append(ErrorCode.RULES_CHECK)
        abrufe['uni-web-fristen']=(Subsource.UNI_WEB,dict(sha256=sha,geaendert=changed),())
        full.add(Subsource.UNI_WEB);areas.append(Area('uni-web:fristen',AreaStatus.COMPLETE));bq['uni-web:fristen']=Subsource.UNI_WEB
    except UniWebError as exc:
        warnings.append(exc.error);areas.append(Area('uni-web:fristen',AreaStatus.INCOMPLETE,exc.error))
    return _plan('uni-web',dateien,full,areas,abrufe,metrics,warnings,bq)


def _plan(name,dateien,full,areas,abrufe,metrics,warnings,bq):
    for key,d in dateien.items():
        if d.inventory.status=='gesperrt':areas.append(Area(name+':termine-bestand:'+key,AreaStatus.INCOMPLETE,ErrorCode.EVENTS_INVENTORY_INVALID))
    return SourcesPlan(name,dateien,frozenset(full),tuple(areas),abrufe,metrics,tuple(sorted(set(warnings))),bq)


def _write(environment,plan,state,*,complete,delete):
    if not complete<=plan.complete or not delete<=complete:raise ValueError('Lösch-/Vollständigkeitsfreigabe')
    areas=[replace(b,status=AreaStatus.INCOMPLETE) if b.status==AreaStatus.COMPLETE and plan.area_sources.get(b.name) not in complete and b.name in plan.area_sources else b for b in plan.areas]
    for error in plan.warnings:environment.log.event(level='warning',source=plan.name,error=error,location='upb_sync.sources.uni_web:_write')
    try:
        for key,d in plan.dateien.items():
            if d.inventory.status=='gesperrt':continue
            together=merge(d.inventory.cal_events,d.new,{h:a for h,a in d.coverage.items() if h in delete})
            write(environment.storage,environment.register,key,d.path,together.cal_events)
    except (OSError,SecretInOutput):
        environment.log.event(level='error',source=plan.name,error=ErrorCode.INTERNAL_ERROR,location='upb_sync.sources.uni_web:_write')
        return [*areas,Area(plan.name+':schreiben',AreaStatus.INCOMPLETE,ErrorCode.INTERNAL_ERROR)]
    if not environment.storage.dry_run:
        for key,(subsource,payload,dateien) in plan.abrufe.items():
            if subsource in complete and all(plan.dateien[k].inventory.status!='gesperrt' for k in dateien):state.abrufe[key]=dict(payload)
    for key,val in plan.metrics.items():environment.log.event(level='info',source=plan.name,metric=key,value=val)
    return areas


def write_uni_web(environment,plan,state,*,complete,delete=frozenset()):
    return _write(environment,plan,state,complete=complete,delete=delete)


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
        areas=write_uni_web(environment,plan,state,complete=plan.complete)
        if not environment.storage.dry_run:state_module.save(environment.storage,state)
        return areas
