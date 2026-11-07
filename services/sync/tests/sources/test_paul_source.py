import json
from dataclasses import replace
from datetime import UTC,date,datetime,timedelta
import pytest
from upb_sync_core.storage.state import State,load,save
from upb_sync_core.run import exit_code
from upb_sync.sources.paul import PaulRaw,read_paul,prepare_paul,write_paul
from upb_sync_core.events.model import Subsource,Attribution,Unknown
from upb_sync_core.events.store import read,write
from sources.test_uni_web_source import F,NOW,prepare,snapshot,events,run as uni_run


def raw(exams=None,months=None):
    return PaulRaw({'WS2026-27':(F/'paul/pruefungen.html').read_text()} if exams is None else exams,{(2026,10):(F/'paul/oktober.ics').read_bytes()} if months is None else months)


def run(u,r=None,delete=False):
    p=prepare_paul(u,r or raw(),now=NOW);s=State()
    b=write_paul(u,p,s,complete=p.complete,delete=p.complete if delete else frozenset())
    return p,b,s

def sessions(u):return read(u.storage,'timetable-WS2026-27',u.storage.root/'data/WS2026-27/general/timetable.json').events


def test_readonly_prepare_c_time_model_ids_and_locations(d_environment):
    u=d_environment;prepare(u);before=snapshot(u)
    all_before={str(p):p.read_bytes() for p in u.storage.root.rglob('*') if p.is_file()}
    p=prepare_paul(u,raw(),now=NOW);assert snapshot(u)==before
    assert {str(p):p.read_bytes() for p in u.storage.root.rglob('*') if p.is_file()}==all_before
    assert exit_code(write_paul(u,p,State(),complete=p.complete))==0
    assert len(sessions(u))==12 and all(t.location=='A 1 101' and t.type=='course-event' and t.attribution==Attribution.OPEN and t.url is None for t in sessions(u))
    ts=events(u);exams=[t for t in ts if t.type=='exam'];assert len(exams)==8
    assert all(t.caveats=={'id-provisional'} and t.binding for t in exams)
    assert sum(isinstance(t.time,Unknown) for t in exams)==4
    assert any(t.id.startswith('rules:WS2026-27:pruefung-abmeldung:') and t.time.start==date(2027,2,7) for t in ts)

@pytest.mark.parametrize('count,attribution',[(0,'open'),(1,'safe'),(2,'open')])
def test_lv_only_unique_from_shortname(d_environment,count,attribution):
    u=d_environment;prepare(u)
    s=load(u.storage)  # RD23: assignment through manifest.courses
    for n in range(count):
        s.manifest['courses'][str(980001+n)]={'path':f'data/WS2026-27/Kurs{n}','semester':'WS2026-27','shortname':'L.999.00001.WS2627',
            'fullname':'Gleicher Titel','url':f'https://panda.uni-paderborn.de/course/view.php?id={980001+n}'}
    s.manifest['courses']['980090']={'path':'data/SS2027/Andere','semester':'SS2027','shortname':'L.999.00001.SS27',
        'fullname':'Anderes Semester','url':'https://panda.uni-paderborn.de/course/view.php?id=980090'}
    save(u.storage,s)
    run(u)
    ts=[t for t in events(u) if t.paul_course_number=='L.999.00001'];assert ts and all(t.attribution==attribution for t in ts)
    assert all((t.course==980001) if count==1 else t.course is None for t in ts)

@pytest.mark.parametrize('release',[False,True])
def test_sessions_deletion_release_month_outer(d_environment,release):
    u=d_environment;prepare(u);run(u);old=sessions(u)
    import re
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le')
    events=list(re.finditer(r'BEGIN:VEVENT.*?END:VEVENT\r\n',text,re.S));small=text[:events[-2].start()]+text[events[-1].end():]
    run(u,raw(months={(2026,10):small.encode('utf-16-le')}),delete=release)
    assert len(sessions(u))==(10 if release else 12)
    # CC2 (plan calendar-confirmation §3.1): the replaced month leaves a tombstone per removed session
    book=u.storage.root/'state/event-tombstones.json'
    removed=json.loads(book.read_text())['removed'].get('timetable-WS2026-27',{}) if book.exists() else {}
    assert len(removed)==(2 if release else 0) and all(t['type']=='course-event' for t in removed.values())

@pytest.mark.parametrize('variant',['null','fremde_zeilen','template'])
def test_unoccupied_empty_list_keeps_exams_and_t2(d_environment,variant):
    u=d_environment;prepare(u);run(u);old=events(u)
    from bs4 import BeautifulSoup
    s=BeautifulSoup(raw().exams['WS2026-27'],'html.parser')
    for tr in s.select('tr.tbdata'):
        if variant=='null':tr.decompose()
        elif variant=='fremde_zeilen':tr['class']='fremd'
    text=str(s).replace('filename: exam_registration.htm','unknown') if variant=='template' else str(s)
    p,b,_=run(u,raw(exams={'WS2026-27':text}),delete=True)
    assert exit_code(b)==1
    assert {t.id for t in events(u)}=={t.id for t in old}


def test_separate_runs_t2_complete_new(d_environment):
    u=d_environment;prepare(u);run(u,delete=True)
    before={t.id for t in events(u) if 'pruefung-abmeldung' in t.id};assert before
    uni_run(u,delete=True)
    assert {t.id for t in events(u) if 'pruefung-abmeldung' in t.id}==before
    from bs4 import BeautifulSoup
    s=BeautifulSoup(raw().exams['WS2026-27'],'html.parser')
    s.select_one('tr.tbdata').decompose()
    run(u,raw(exams={'WS2026-27':str(s)}),delete=True)
    after={t.id for t in events(u) if 'pruefung-abmeldung' in t.id}
    assert after<before and any(t.id=='rules:WS2026-27:lv-phase-1' for t in events(u))

@pytest.mark.parametrize('variant',['changed','geloescht','state_kaputt'])
def test_c_state_authoritative_blocked_stays(d_environment,variant):
    u=d_environment;prepare(u);run(u)
    p=u.storage.root/'data/WS2026-27/general/timetable.json';s=u.storage.root/'state/events/timetable-WS2026-27.json';original=s.read_bytes()
    if variant=='geloescht':p.unlink()
    elif variant=='changed':p.write_text('lokal')
    else:s.write_text('{"version":1,"termine":[{}]}')
    before=snapshot(u);plan,b,_=run(u)
    if variant=='state_kaputt':assert exit_code(b)==1 and snapshot(u)==before
    else:assert p.read_bytes()==s.read_bytes()==original


def test_request_months_semester_and_no_action_links(d_environment,paul_mock,testserver):
    u=d_environment;prepare(u)
    r=read_paul(u,State(),now=NOW)
    assert set(r.months)=={(2026,10),(2026,11),(2026,12),(2027,1),(2027,2),(2027,3)}
    assert set(r.exams)=={'WS2026-27','SS2027'}
    from urllib.parse import parse_qs,urlsplit
    prgs=[parse_qs(urlsplit(a.path).query).get('PRGNAME',[''])[0] for a in testserver.requests]
    assert not set(prgs)&{'REGEXAM','EXAMUNREG','EXAMDETAILS','COURSEDETAILS','LOGOUT','MONTH','SCHEDULER','ACTION'}
    assert all('policy_forbidden' not in p.read_text() for p in (u.storage.root/'logs').iterdir())


@pytest.mark.parametrize('release',[False,True])
def test_exams_and_rules_need_own_deletion_release(d_environment,release):
    u=d_environment;prepare(u);run(u);old=events(u)
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(raw().exams['WS2026-27'],'html.parser');soup.select_one('tr.tbdata').decompose()
    run(u,raw(exams={'WS2026-27':str(soup)}),delete=release)
    new=events(u)
    assert sum(t.type=='exam' for t in new)==(7 if release else 8)
    assert sum('pruefung-abmeldung' in t.id for t in new)==sum('pruefung-abmeldung' in t.id for t in old)-(1 if release else 0)


def test_past_month_and_semester_are_not_covered(d_environment):
    from upb_sync_core.events.model import Date
    u=d_environment;prepare(u);run(u)
    old=replace(sessions(u)[0],id='paul:session:999000000000099',time=Date(date(2026,9,20),date(2026,9,20)))
    p=u.storage.root/'data/WS2026-27/general/timetable.json'
    write(u.storage,u.register,'timetable-WS2026-27',p,(*sessions(u),old))
    old_sem=u.storage.root/'data/SS2026/general/events.json'
    old_event=replace(next(t for t in events(u) if t.type=='exam'),time=Date(date(2026,5,20),date(2026,5,20)))
    write(u.storage,u.register,'general-SS2026',old_sem,(old_event,))
    old_bytes=old_sem.read_bytes()
    run(u,delete=True)
    assert old_sem.read_bytes()==old_bytes
    assert (u.storage.root/'state/events/general-SS2026.json').read_bytes()==old_bytes
    assert old in sessions(u)
    assert len(sessions(u))==13


def test_late_h4_release_no_fetches_no_deletion(d_environment):
    u=d_environment;prepare(u);run(u);before=sessions(u)
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le');empty=(text[:text.index('BEGIN:VEVENT')]+'END:VCALENDAR').encode('utf-16-le')
    p=prepare_paul(u,raw(months={(2026,10):empty}),now=NOW)
    full=p.complete-{Subsource.PAUL_ICS};s=State()
    b=write_paul(u,p,s,complete=full,delete=full)
    assert exit_code(b)==1 and sessions(u)==before and not any(k.startswith('paul-ics:') for k in s.fetches)
    with pytest.raises(ValueError):write_paul(u,p,s,complete=full,delete=p.complete)


@pytest.mark.parametrize('broken',['loginseite','fremde_zone'])
def test_partial_months_login_error_and_legitimate_zero_inventories(d_environment,broken):
    u=d_environment;prepare(u)
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le');empty=(text[:text.index('BEGIN:VEVENT')]+'END:VCALENDAR').encode('utf-16-le')
    defective=b'<html>Login</html>' if broken=='loginseite' else text.replace('CampusNetZeit','FremdeZone').encode('utf-16-le')
    p,b,s=run(u,raw(months={(2026,10):raw().months[(2026,10)],(2026,11):defective,(2026,12):empty}))
    assert exit_code(b)==1 and len(sessions(u))==12
    assert next(x for x in b if x.name=='paul:sessions:2026-12').status=='complete'
    assert next(x for x in b if x.name=='paul:sessions:2026-11').status=='incomplete'
    assert 'paul-ics:2026-12' in s.fetches and 'paul-ics:2026-11' not in s.fetches

@pytest.mark.parametrize('start,end,month,kind,ambiguous',[('20261025T023000','20261025T033000',(2026,10),'time-point',True),('20270328T023000','20270328T033000',(2027,3),'unknown',False)])
def test_dst_changes_over_c(d_environment,start,end,month,kind,ambiguous):
    u=d_environment;prepare(u)
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le')
    zone=text[:text.index('BEGIN:VEVENT')]
    e='BEGIN:VEVENT\r\nUID:999000000000001\r\nSUMMARY:Synthetisch\r\nDTSTART;TZID=CampusNetZeit:'+start+'\r\nDTEND;TZID=CampusNetZeit:'+end+'\r\nLOCATION:A 1 101\r\nEND:VEVENT\r\nEND:VCALENDAR'
    run(u,raw(months={month:(zone+e).encode('utf-16-le')}))
    t,=sessions(u)
    assert t.to_json()['time']['kind']==kind
    if kind=='time-point':assert t.time.ambiguous==ambiguous and t.time.start.isoformat()=='2026-10-25T02:30:00+02:00'


def test_c7_origin_only_in_same_run(d_environment,paul_mock,testserver,tmp_path):
    from upb_sync_core.net.client import PolicyRejected,PolicyClient
    from upb_sync_core.net.transport import Transport
    from upb_sync_core.net.context import Context
    from helpers.testserver import RedirectingTransport
    u=d_environment;prepare(u);read_paul(u,State(),now=NOW)
    state_now=len(testserver.requests)
    other=PolicyClient(Context(),u.log,u.register,Transport(RedirectingTransport(testserver.port)))
    try:
        with pytest.raises(PolicyRejected) as e:other.send('GET',paul_mock.filetransfer)
        assert e.value.error.value=='origin_missing' and len(testserver.requests)==state_now
    finally:other.close()


def test_error_of_one_month_does_not_prevent_other_months(d_environment,paul_mock,testserver):
    from bs4 import BeautifulSoup
    u=d_environment;prepare(u);soup=BeautifulSoup(paul_mock.fixture('export.html'),'html.parser')
    soup.select_one('option[value="Y2026M11"]').decompose();paul_mock.form=str(soup)
    rawdata=read_paul(u,State(),now=NOW)
    assert rawdata.months[(2026,11)] is None and rawdata.error['paul:sessions:2026-11']=='paul_month_missing'
    assert sum(x is not None for x in rawdata.months.values())==5
    assert exit_code(run(u,rawdata)[1])==1 and len(sessions(u))==12


def test_state_boundaries_and_earlier_chosen_semester(d_environment,paul_mock,testserver):
    from bs4 import BeautifulSoup
    from urllib.parse import parse_qs,urlsplit
    u=d_environment;prepare(u);_,_,s=uni_run(u);save(u.storage,s)
    soup=BeautifulSoup(paul_mock.fixture('pruefungen.html'),'html.parser')
    for o in soup.select('option'):
        o.attrs.pop('selected',None)
        if o.get_text(strip=True)=='SS 2026':o['selected']=''
    paul_mock.listings[None]=str(soup)
    r=read_paul(u,s,now=NOW)
    assert set(r.exams)=={'WS2026-27','SS2027'}
    prgs=[parse_qs(urlsplit(a.path).query).get('PRGNAME') for a in testserver.requests]
    assert prgs.count(['EXAMREGISTRATION'])==3
    p=prepare_paul(u,r,now=NOW)
    assert 'semester_boundaries_fallback' not in p.warnings


def test_month_boundary_after_berlin_local_date(d_environment,paul_mock):
    u=d_environment;prepare(u)
    r=read_paul(u,State(),now=datetime(2026,10,31,23,30,tzinfo=UTC))
    assert min(r.months)==(2026,11) and (2026,10) not in r.months



def test_export_version_warnings_stay_visible(d_environment,paul_mock):
    u=d_environment;prepare(u)
    original=paul_mock.fixture
    def fixture(name):
        text=original(name)
        return text.replace('14.10.008','99.0') if name in ('export.html','download.html') else text
    paul_mock.fixture=fixture
    rawdata=read_paul(u,State(),now=NOW)
    assert 'paul_version' in prepare_paul(u,rawdata,now=NOW).warnings


def test_c7_without_c5_delta_null_and_forbidden_links_never_remembered(d_environment,paul_mock,testserver):
    from upb_sync_core.net.client import PolicyRejected
    from urllib.parse import urljoin
    from bs4 import BeautifulSoup
    u=d_environment;prepare(u)
    with pytest.raises(PolicyRejected) as e:u.client.send('GET',paul_mock.filetransfer)
    assert e.value.error.value=='origin_missing' and len(testserver.requests)==0
    read_paul(u,State(),now=NOW)
    for a in BeautifulSoup(paul_mock.fixture('pruefungen.html'),'html.parser').select('a[href]'):
        assert not u.context.origins(urljoin('https://paul.uni-paderborn.de/scripts/mgrqispi.dll',a['href']))



def single_ics(tag='20261102',uid='999000000000098'):
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le')
    return (text[:text.index('BEGIN:VEVENT')]+'BEGIN:VEVENT\r\nUID:'+uid+'\r\nSUMMARY:Synthetisch\r\nDTSTART;TZID=CampusNetZeit:'+tag+'T100000\r\nDTEND;TZID=CampusNetZeit:'+tag+'T110000\r\nLOCATION:A 1 101\r\nEND:VEVENT\r\nEND:VCALENDAR').encode('utf-16-le')


def test_additional_timezone_transition_blocks_only_affected_month(d_environment):
    from upb_sync_core.events.coverage import covers
    u=d_environment;prepare(u)
    _,_,state=run(u,raw(months={(2026,10):raw().months[(2026,10)],(2026,11):single_ics()}))
    old_fetch=dict(state.fetches['paul-ics:2026-11'])
    old=sessions(u);old_nov=next(t for t in old if t.time.start.month==11)
    text=single_ics(uid='999000000000097').decode('utf-16-le')
    broken=text.replace('END:STANDARD','RDATE:20260601T030000\r\nEND:STANDARD').encode('utf-16-le')
    p=prepare_paul(u,raw(months={(2026,10):raw().months[(2026,10)],(2026,11):broken}),now=NOW+timedelta(days=7))
    b=write_paul(u,p,state,complete=p.complete,delete=p.complete);s=state
    areas={x.name:x for x in b}
    assert exit_code(b)==1 and areas['paul:sessions:2026-11'].error=='ics_timezone'
    assert areas['paul:sessions:2026-10'].status=='complete'
    assert old_nov in sessions(u) and len(sessions(u))==13
    assert not covers(p.files['timetable-WS2026-27'].coverage[Subsource.PAUL_ICS],old_nov)
    assert s.fetches['paul-ics:2026-11']==old_fetch
    assert s.fetches['paul-ics:2026-10']['fetched']=='2026-11-04T10:00:00Z'
    assert s.fetches['paul-exams:WS2026-27'] and len([t for t in events(u) if t.type=='exam'])==8


@pytest.mark.parametrize('source',['exam','session'])
def test_invalid_source_id_protects_only_affected_area(d_environment,source):
    from bs4 import BeautifulSoup
    from upb_sync_core.events.coverage import covers
    u=d_environment;prepare(u)
    _,_,state=run(u,raw(months={(2026,10):raw().months[(2026,10)],(2026,11):single_ics()}))
    old_fetches={k:dict(v) for k,v in state.fetches.items()}
    old=events(u);old_nov=next(t for t in sessions(u) if t.time.start.month==11)
    soup=BeautifulSoup(raw().exams['WS2026-27'],'html.parser')
    if source=='exam':soup.select_one('tr.tbdata').find_all('td')[2].append('\u200b')
    else:soup.select_one('tr.tbdata').decompose()
    text=raw().months[(2026,10)].decode('utf-16-le')
    import re
    ics_events=list(re.finditer(r'BEGIN:VEVENT.*?END:VEVENT\r\n',text,re.S))
    october=(text[:ics_events[-1].start()]+text[ics_events[-1].end():]).encode('utf-16-le')
    uid='999000000000097'+('\u200b' if source=='session' else '')
    ss=BeautifulSoup(raw().exams['WS2026-27'],'html.parser')
    for option in ss.select('option'):
        option.attrs.pop('selected',None)
        if option.get_text(strip=True)=='SS 2027':option['selected']=''
    rawdata=raw(exams={'WS2026-27':str(soup),'SS2027':str(ss)},months={(2026,10):october,(2026,11):single_ics(uid=uid)})
    p=prepare_paul(u,rawdata,now=NOW+timedelta(days=7))
    b=write_paul(u,p,state,complete=p.complete,delete=p.complete);s=state
    areas={x.name:x for x in b}
    assert exit_code(b)==1
    assert areas['paul:sessions:2026-10'].status=='complete'
    assert areas['paul:exams:SS2027'].status=='complete'
    assert s.fetches['paul-ics:2026-10']['fetched']=='2026-11-04T10:00:00Z'
    assert s.fetches['paul-exams:SS2027']['fetched']=='2026-11-04T10:00:00Z'
    assert len([t for t in sessions(u) if t.time.start.month==10])==11
    assert len([t for t in events(u,'SS2027') if t.type=='exam'])==8
    if source=='exam':
        assert areas['paul:exams:WS2026-27'].error=='paul_exams_unknown'
        assert s.fetches['paul-exams:WS2026-27']==old_fetches['paul-exams:WS2026-27']
        assert Subsource.PAUL_EXAMS not in p.files['general-WS2026-27'].coverage
        assert [t for t in events(u) if t.type=='exam']==[t for t in old if t.type=='exam']
        assert {t.id for t in events(u) if 'pruefung-abmeldung' in t.id}=={t.id for t in old if 'pruefung-abmeldung' in t.id}
        assert areas['paul:sessions:2026-11'].status=='complete' and old_nov not in sessions(u)
    else:
        assert areas['paul:sessions:2026-11'].error=='ics_invalid'
        assert s.fetches['paul-ics:2026-11']==old_fetches['paul-ics:2026-11'] and old_nov in sessions(u)
        assert not covers(p.files['timetable-WS2026-27'].coverage[Subsource.PAUL_ICS],old_nov)
        assert areas['paul:exams:WS2026-27'].status=='complete'
        assert 'paul-exams:WS2026-27' in s.fetches
        assert len([t for t in events(u) if t.type=='exam'])==7
