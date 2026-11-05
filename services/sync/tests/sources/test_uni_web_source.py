import hashlib
from datetime import UTC,datetime,timedelta
from dataclasses import replace
import pytest
from helpers.paths import DEADLINE_RULES, FIXTURES
from upb_sync_core.storage.state import State,save
from upb_sync_core.run import exit_code
from upb_sync.sources.uni_web import UniWebRaw,prepare_uni_web,write_uni_web,UniWebSource
from upb_sync_core.events.model import Source
from upb_sync_core.events.store import read
F=FIXTURES
NOW=datetime(2026,10,28,10,tzinfo=UTC)


def prepare(u):
    (u.storage.root/'config').mkdir(exist_ok=True)
    (u.storage.root/'config/deadline-rules.yaml').write_bytes(DEADLINE_RULES.read_bytes())


def unparsed():return UniWebRaw((F/'uniweb/termine.html').read_text(),(F/'uniweb/fristen.html').read_text())
def snapshot(u):return {str(p.relative_to(u.storage.root)):hashlib.sha256(p.read_bytes()).hexdigest() for d in ('data','state') for p in (u.storage.root/d).rglob('*') if p.is_file()}
def events(u,sem='WS2026-27'):
    return read(u.storage,'general-'+sem,u.storage.root/'data'/sem/'general/events.json').events

def run(u,raw=None,now=NOW,delete=False):
    p=prepare_uni_web(u,raw or unparsed(),now=now);s=State()
    b=write_uni_web(u,p,s,complete=p.complete,delete=p.complete if delete else frozenset())
    return p,b,s


def test_prepare_pure_and_state_payload_file_equal(d_environment):
    u=d_environment;prepare(u);before=snapshot(u)
    all_before={str(p):p.read_bytes() for p in u.storage.root.rglob('*') if p.is_file()}
    p=prepare_uni_web(u,unparsed(),now=NOW)
    assert snapshot(u)==before
    assert {str(p):p.read_bytes() for p in u.storage.root.rglob('*') if p.is_file()}==all_before
    s=State();assert exit_code(write_uni_web(u,p,s,complete=p.complete))==0
    for sem in ('WS2026-27','SS2027'):
        assert (u.storage.root/f'data/{sem}/general/events.json').read_bytes()==(u.storage.root/f'state/events/general-{sem}.json').read_bytes()
    t=events(u);assert any(x.id=='uni-web:WS2026-27:lecture-period' for x in t)
    phase=next(x for x in t if x.id=='rules:WS2026-27:lv-phase-2')
    assert phase.time.start.isoformat()=='2026-10-01T08:00:00+02:00' and phase.time.finish.isoformat()=='2026-10-31T23:59:00+01:00'
    assert all(not x.binding and x.scope for x in t if x.source==Source.RULES)
    assert len(s.fetches['uni-web']['semester_boundaries'])==2

@pytest.mark.parametrize('error',['missing','ungueltig','reference'])
def test_rule_error_no_partial_replace(d_environment,error):
    u=d_environment;prepare(u);run(u);old=[x for x in events(u) if x.source==Source.RULES]
    p=u.storage.root/'config/deadline-rules.yaml'
    if error=='missing':p.unlink()
    elif error=='ungueltig':p.write_text('version: 9')
    else:
        import yaml
        d=yaml.safe_load(p.read_text());d['rules'][0]['begin']={'reference':'lecture-period.begin'};p.write_text(yaml.safe_dump(d))
    raw=replace(unparsed(),events=None) if error=='reference' else unparsed()
    plan,b,_=run(u,raw,delete=True)
    assert exit_code(b)==1
    assert [x for x in events(u) if x.source==Source.RULES]==old


def test_w2_warning_until_checked_and_incomplete_panels(d_environment):
    u=d_environment;prepare(u);_,_,s=run(u);save(u.storage,s)
    raw=replace(unparsed(),deadlines=unparsed().deadlines.replace('15.08.','16.08.'))
    p=prepare_uni_web(u,raw,now=NOW+timedelta(days=1));assert 'rules_check' in p.warnings
    s2=State();write_uni_web(u,p,s2,complete=p.complete);save(u.storage,s2)
    p2=prepare_uni_web(u,raw,now=NOW+timedelta(days=2));assert 'rules_check' in p2.warnings
    path=u.storage.root/'config/deadline-rules.yaml';path.write_text(path.read_text().replace("'2026-10-27'","'2026-11-01'"))
    assert 'rules_check' not in prepare_uni_web(u,raw,now=NOW+timedelta(days=3)).warnings
    assert exit_code(run(u,replace(raw,deadlines='<html>Fehler</html>'))[1])==1


def test_uniweb_dry_run_and_wednesday(d_environment,testserver):
    u=d_environment;prepare(u)
    for path,name in [('/zv/3-3/studienorganisation/termine/','termine.html'),('/studium/paul-info/fristen-und-termine','fristen.html')]:testserver.route('GET','www.uni-paderborn.de',path,body=(F/'uniweb'/name).read_bytes())
    u.dry_run=True;u.storage.dry_run=True;before=snapshot(u)
    assert exit_code(UniWebSource().sync(u))==0
    assert snapshot(u)==before and u.storage.planned



def test_only_current_semester_without_preview(d_environment):
    from bs4 import BeautifulSoup
    u=d_environment;prepare(u);soup=BeautifulSoup(unparsed().events,'html.parser');active=False
    for row in list(soup.select('table.contenttable')[0].select('tr')):
        if 'Vorschau Sommersemester' in row.get_text():active=True
        if 'Wintersemester' in row.get_text():active=False
        if active:row.decompose()
    p,b,_=run(u,replace(unparsed(),events=str(soup)))
    assert exit_code(b)==0 and all('SS2027' not in k for k in p.files)


def test_rule_delete_needs_release(d_environment):
    import yaml
    u=d_environment;prepare(u);run(u)
    path=u.storage.root/'config/deadline-rules.yaml';d=yaml.safe_load(path.read_text());d['rules']=[r for r in d['rules'] if r['id']!='lv-abmeldung'];path.write_text(yaml.safe_dump(d))
    run(u);assert any(t.id=='rules:WS2026-27:lv-abmeldung' for t in events(u))
    run(u,delete=True);assert not any(t.id=='rules:WS2026-27:lv-abmeldung' for t in events(u))


def test_unknown_uniweb_label_as_other(d_environment):
    u=d_environment;prepare(u)
    p,b,_=run(u,replace(unparsed(),events=unparsed().events.replace('Vorlesungszeit*','Sonderzeit')))
    assert 'event_label_unknown' in p.warnings
    assert any(t.type=='other' and t.title=='Sonderzeit' for t in events(u))



def test_kw_summer_deadline_2028_stays_nonbinding(d_environment):
    u=d_environment;prepare(u)
    # Synthetic semester frame; only the general calendar-week rule is checked.
    t='<table class="contenttable"><tr><td><strong>Sommersemester 2028</strong></td><td></td></tr><tr><td>Semester</td><td>01.04.2028 - 30.09.2028</td></tr></table>'
    _,b,_=run(u,replace(unparsed(),events=t),now=datetime(2028,4,28,10,tzinfo=UTC))
    r=next(x for x in events(u,'SS2028') if x.id=='rules:SS2028:pruefung-phase-1-kw')
    assert exit_code(b)==0 and r.time.finish.isoformat()=='2028-06-28'
    assert r.source==Source.RULES and r.binding is False and r.scope=='faculty-kw'


def test_general_events_md_written_with_events_json(d_environment):
    """D91: the Uni-Web run writes a readable events.md beside each general/events.json."""
    u=d_environment;prepare(u);run(u)
    for sem in ('WS2026-27','SS2027'):
        text=(u.storage.root/f'data/{sem}/general/events.md').read_text()
        assert text.startswith(f'# Termine – Allgemein {sem}\n') and '| Vorlesungszeit |' in text
    assert not (u.storage.root/'data/WS2026-27/general/timetable.md').exists()
