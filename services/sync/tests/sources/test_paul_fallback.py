"""Plan paul-timetable-fallback: month view as fallback for an unusable PAUL ICS export (D557–D562)."""
import json
from datetime import datetime
from urllib.parse import parse_qs,urlsplit
import pytest
from upb_sync_core.storage.state import State
from upb_sync_core.run import exit_code
from upb_sync_core.events import ids
from upb_sync_core.events.model import Subsource
from upb_sync.sources import paul as paul_module
from upb_sync.sources.paul import PaulRaw,MonthSessions,read_paul,prepare_paul,write_paul
from upb_sync.sources.paul_ics import SessionRaw,read as read_ics
from sources.test_uni_web_source import F,NOW,prepare
from sources.test_paul_source import raw,run,sessions

WINDOW=[(2026,10),(2026,11),(2026,12),(2027,1),(2027,2),(2027,3)]
NOV={2:[('08:00 - 11:00 / A 1 101 / Veranstaltung 1','08:00 - V1')],16:[('08:00 - 11:00 / Termin entfällt / Veranstaltung 1','08:00 - V1')]}


def prgs(testserver):
    return [parse_qs(urlsplit(a.path).query).get('PRGNAME',[''])[0] for a in testserver.requests]


def log_lines(u):
    return [json.loads(l) for p in sorted((u.storage.root/'logs').iterdir()) for l in p.read_text().splitlines() if l.startswith('{')]


def paths(u):
    return {tuple(x['ids']):(x['comparison'],x.get('error')) for x in log_lines(u) if x.get('step')=='paul_sessions'}


def test_all_ics_usable_no_timetable_requests(d_environment,paul_mock,testserver):
    u=d_environment;prepare(u);r=read_paul(u,State(),now=NOW)
    assert not {'SCHEDULER','MONTH'}&set(prgs(testserver))
    assert all(isinstance(r.months[m],bytes) for m in WINDOW)
    assert paths(u)=={(y*100+m,):('ics',None) for y,m in WINDOW}


def test_one_broken_month_reads_month_view(d_environment,paul_mock,testserver):
    u=d_environment;prepare(u);paul_mock.months[(2026,11)]=b'B';paul_mock.month_entries[(2026,11)]=NOV
    r=read_paul(u,State(),now=NOW)
    assert prgs(testserver).count('SCHEDULER')==1 and prgs(testserver).count('MONTH')==2  # October (entry), November
    assert isinstance(r.months[(2026,11)],MonthSessions) and len(r.months[(2026,11)].sessions)==2
    assert 'paul:sessions:2026-11' not in r.error
    assert isinstance(r.months[(2026,12)],bytes)
    assert paths(u)[(202611,)]==('month_view','ics_invalid') and paths(u)[(202610,)]==('ics',None)
    p,b,_=run(u,r)
    assert exit_code(b)==0 and next(x for x in b if x.name=='paul:sessions:2026-11').status=='complete'
    nov=[t for t in sessions(u) if t.time.start.month==11]
    assert {t.location for t in nov}=={'A 1 101','Termin entfällt'} and {t.title for t in nov}=={'Veranstaltung 1'}
    text=''.join(p.read_text() for p in (u.storage.root/'logs').iterdir())
    for secret in (paul_mock.session,paul_mock.person,'Veranstaltung','A 1 101','entfällt'):assert secret not in text


def test_two_broken_months_chain_and_ics_wins_between(d_environment,paul_mock,testserver):
    u=d_environment;prepare(u)
    for m in ((2026,11),(2027,2)):paul_mock.months[m]=b'B'
    paul_mock.month_entries[(2026,12)]={7:[('09:00 - 10:00 / X / Nur in der Monatsansicht','09:00 - X')]}
    r=read_paul(u,State(),now=NOW)
    assert prgs(testserver).count('MONTH')==5  # Oct .. Feb
    assert isinstance(r.months[(2026,12)],bytes) and isinstance(r.months[(2027,1)],bytes)
    assert isinstance(r.months[(2027,2)],MonthSessions)


def test_all_broken_bounded(d_environment,paul_mock,testserver):
    u=d_environment;prepare(u)
    for m in WINDOW:paul_mock.months[m]=b'B'
    r=read_paul(u,State(),now=NOW)
    assert prgs(testserver).count('SCHEDULER')==1 and prgs(testserver).count('MONTH')==6
    assert all(isinstance(r.months[m],MonthSessions) for m in WINDOW)


def test_limit_window_plus_one(d_environment,paul_mock,testserver):
    u=d_environment;prepare(u);paul_mock.months[(2027,3)]=b'B';paul_mock.week_month=(2026,4)
    r=read_paul(u,State(),now=NOW)
    assert prgs(testserver).count('MONTH')==len(WINDOW)+1
    assert r.months[(2027,3)] is None and r.error['paul:sessions:2027-03']=='paul_month_view_unknown'
    assert paths(u)[(202703,)]==('none','ics_invalid')


def test_unknown_page_in_the_middle_stops_the_chain(d_environment,paul_mock,testserver):
    u=d_environment;prepare(u)
    for m in ((2026,11),(2026,12),(2027,1)):paul_mock.months[m]=b'B'
    paul_mock.month_entries[(2026,11)]=NOV
    from helpers.paul_mock import month_page
    paul_mock.month_pages[(2026,12)]=month_page(2026,12,{},paul_mock.session,paul_mock.person).replace('<div class="tbsubhead">','<div class="more">mehr</div><div class="tbsubhead">',1)
    r=read_paul(u,State(),now=NOW)
    assert prgs(testserver).count('MONTH')==3  # Oct, Nov, Dec; nothing after the unknown page
    assert isinstance(r.months[(2026,11)],MonthSessions)
    assert r.months[(2026,12)] is None and r.months[(2027,1)] is None
    assert r.error['paul:sessions:2026-12']==r.error['paul:sessions:2027-01']=='paul_month_view_unknown'
    assert any(x.get('step')=='paul_month_view' and x['level']=='warning' and x['error']=='paul_month_view_unknown' for x in log_lines(u))
    assert paths(u)[(202612,)]==paths(u)[(202701,)]==('none','ics_invalid')  # TTF-C2: the ICS error stays the reason


@pytest.mark.parametrize('case',['month_missing','valid_empty','no_menu_link','truncated'])
def test_when_the_fallback_runs(d_environment,paul_mock,testserver,case):
    from bs4 import BeautifulSoup
    u=d_environment;prepare(u)
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le')
    if case=='month_missing':
        soup=BeautifulSoup(paul_mock.fixture('export.html'),'html.parser');soup.select_one('option[value="Y2026M11"]').decompose();paul_mock.form=str(soup)
    if case=='no_menu_link':
        paul_mock.months[(2026,11)]=b'B';paul_mock.form=paul_mock.fixture('export.html').replace('PRGNAME=SCHEDULER&','PRGNAME=SCHEDULERX&')
    if case=='truncated':paul_mock.months[(2026,11)]=text[:text.rindex('END:VCALENDAR')].encode('utf-16-le')
    r=read_paul(u,State(),now=NOW)
    timetable=prgs(testserver).count('SCHEDULER')+prgs(testserver).count('MONTH')
    if case=='month_missing':assert timetable==0 and r.error['paul:sessions:2026-11']=='paul_month_missing'
    if case=='valid_empty':assert timetable==0 and r.months[(2026,11)] is not None
    if case=='no_menu_link':assert timetable==0 and r.error['paul:sessions:2026-11']=='paul_month_view_unknown'
    if case=='truncated':assert timetable==3 and isinstance(r.months[(2026,11)],MonthSessions)


# Prepare: same events from both paths, ids (D560), duplicates, collision, switching


def ics(events,month=(2026,11)):
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le');zone=text[:text.index('BEGIN:VEVENT')]
    body=''.join('BEGIN:VEVENT\r\nUID:%d\r\nSUMMARY:%s\r\nDTSTART;TZID=CampusNetZeit:%s\r\nDTEND;TZID=CampusNetZeit:%s\r\n%sEND:VEVENT\r\n'
        %(999000000000500+n,t,b.strftime('%Y%m%dT%H%M%S'),f.strftime('%Y%m%dT%H%M%S'),'LOCATION:%s\r\n'%o if o else '')
        for n,(t,b,f,o) in enumerate(events))
    return (zone+body+'END:VCALENDAR\r\n').encode('utf-16-le')


def view(events):
    return MonthSessions(tuple(SessionRaw(None,t,b,f,o) for t,b,f,o in events))


FOUR=[('Veranstaltung %d'%n,datetime(2026,11,2+n,10),datetime(2026,11,2+n,12),'A 1 10%d'%n) for n in range(4)]


def nov(u):return {t.id:t for t in sessions(u) if t.time.start.month==11}


def months(payload):return raw(months={(2026,10):raw().months[(2026,10)],(2026,11):payload})


def test_ics_and_month_view_give_the_same_events(d_environment):
    u=d_environment;prepare(u)
    titled=[('Kurs\\, mit  Komma',datetime(2026,11,3,9),datetime(2026,11,3,11),'B 2')]
    run(u,months(ics(FOUR+titled)));a=nov(u)
    run(u,months(view(FOUR+[('Kurs, mit Komma',datetime(2026,11,3,9),datetime(2026,11,3,11),'B 2')])));b=nov(u)
    assert a==b and len(a)==5
    assert ids.paul_session_key(datetime(2026,11,3,9),'Kurs, mit Komma') in a


@pytest.mark.parametrize('order',['ics_view_ics','view_ics'])
def test_switch_keeps_ids_location_change_is_an_update(d_environment,order):
    u=d_environment;prepare(u)
    steps={'ics_view_ics':[ics(FOUR),view([*FOUR[:3],(*FOUR[3][:3],'Termin entfällt')]),ics(FOUR)],'view_ics':[view(FOUR),ics(FOUR)]}[order]
    seen=[]
    for payload in steps:
        run(u,months(payload),delete=True);seen.append(nov(u))
    assert all(set(s)==set(seen[0]) for s in seen) and len(seen[0])==4
    if order=='ics_view_ics':assert [t.location for t in seen[1].values()].count('Termin entfällt')==1
    book=u.storage.root/'state/event-tombstones.json'
    assert not book.exists() or not json.loads(book.read_text())['removed'].get('timetable-WS2026-27')


def test_vanished_ics_session_in_fallback_month_is_deleted(d_environment):
    u=d_environment;prepare(u)
    run(u,months(ics(FOUR)),delete=True);run(u,months(view(FOUR[:3])),delete=True)
    assert len(nov(u))==3


def test_duplicates_and_seconds_share_a_group():
    b=datetime(2026,11,19,10)
    evs=paul_module.session_events([SessionRaw(None,'Kurs',b,datetime(2026,11,19,12),'C 4'),SessionRaw(None,'Kurs',b,datetime(2026,11,19,12),'C 3'),
        SessionRaw('1','Kurs',datetime(2026,11,19,10,0,30),datetime(2026,11,19,12),None)],NOW)
    key=ids.paul_session_key(b,'Kurs')
    assert sorted((e.id,e.location or '') for e in evs)==[(key,'C 3'),(key+'~2','C 4'),(key+'~3','')]


@pytest.mark.parametrize('change,deleted,updated',[('remove_first',1,1),('add',0,0),('reorder',0,2)])
def test_duplicate_siblings_remove_add_reorder(d_environment,change,deleted,updated):
    u=d_environment;prepare(u)
    b,f=datetime(2026,11,19,10),datetime(2026,11,19,12)
    two=[('Kurs',b,f,'C 3'),('Kurs',b,f,'C 4')]
    after={'remove_first':[('Kurs',b,f,'C 4')],'add':[*two,('Kurs',b,f,'C 5')],'reorder':[('Kurs',b,f,'C 9'),('Kurs',b,f,'C 4')]}[change]
    run(u,months(view(two)),delete=True);old=nov(u)
    run(u,months(view(after)),delete=True);new=nov(u)
    assert len(set(old)-set(new))==deleted and sum(old[i]!=new[i] for i in set(old)&set(new))==updated
    assert sorted(t.location for t in new.values())==sorted(o for *_,o in after)


def test_truncated_hash_collision_never_overwrites(d_environment,monkeypatch):
    u=d_environment;prepare(u);run(u,months(view(FOUR)),delete=True);before=nov(u)
    monkeypatch.setattr(ids,'paul_session_base',lambda begin,title:begin.strftime('%Y%m%dT%H%M')+'-'+'0'*16)
    b,f=datetime(2026,11,19,10),datetime(2026,11,19,12)
    p,bs,_=run(u,months(view([('Kurs A',b,f,None),('Kurs B',b,f,None)])),delete=True)
    area=next(x for x in bs if x.name=='paul:sessions:2026-11')
    assert area.status=='incomplete' and area.error=='paul_session_id_collision' and nov(u)==before


# Code review round 1, TTF-C1: an unrecognised grid gives neither coverage nor deletion candidates
def test_unknown_grid_keeps_stored_sessions(d_environment,paul_mock,testserver):
    from upb_sync_core.events.coverage import covers
    from helpers.paul_mock import month_page
    u=d_environment;prepare(u);paul_mock.months[(2026,11)]=b'B'
    entries={2:[('08:00 - 11:00 / A 1 101 / Veranstaltung 1','08:00 - V1')],3:[('09:00 - 11:00 / A 1 101 / Veranstaltung 2','09:00 - V2')]}
    run(u,months(view([('Veranstaltung 1',datetime(2026,11,2,8),datetime(2026,11,2,11),'A 1 101'),
        ('Veranstaltung 2',datetime(2026,11,3,9),datetime(2026,11,3,11),'A 1 101')])),delete=True)  # one login per environment
    before=nov(u);assert len(before)==2
    page=month_page(2026,11,entries,paul_mock.session,paul_mock.person)
    paul_mock.month_pages[(2026,11)]=page.replace('<tr>\n<th class="nb KW_month"','<tr class="more"><th>2 weitere Termine</th></tr>\n<tr>\n<th class="nb KW_month"',1)
    r=read_paul(u,State(),now=NOW);assert prgs(testserver).count('MONTH')==2
    p,b,_=run(u,r,delete=True)
    area=next(x for x in b if x.name=='paul:sessions:2026-11')
    assert area.status=='incomplete' and area.error=='paul_month_view_unknown' and nov(u)==before
    assert not any(covers(p.files['timetable-WS2026-27'].coverage.get(Subsource.PAUL_ICS,()),t) for t in before.values())


# Code review round 1, TTF-C2: the month line carries the known error of every month that is not read from ICS
@pytest.mark.parametrize('case',['c4_unusable','month_missing'])
def test_month_line_keeps_known_errors(d_environment,paul_mock,testserver,case):
    from bs4 import BeautifulSoup
    u=d_environment;prepare(u)
    if case=='c4_unusable':paul_mock.form='<html>fremd</html>'
    else:
        soup=BeautifulSoup(paul_mock.fixture('export.html'),'html.parser');soup.select_one('option[value="Y2026M11"]').decompose();paul_mock.form=str(soup)
    read_paul(u,State(),now=NOW)
    if case=='c4_unusable':assert all(v==('none','paul_page_unknown') for v in paths(u).values()) and len(paths(u))==6
    else:assert paths(u)[(202611,)]==('none','paul_month_missing') and paths(u)[(202610,)]==('ics',None)
