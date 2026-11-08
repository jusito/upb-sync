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


def test_uniweb_writing_run(d_environment,testserver):
    u=d_environment;prepare(u)
    for path,name in [('/zv/3-3/studienorganisation/termine/','termine.html'),('/studium/paul-info/fristen-und-termine','fristen.html')]:testserver.route('GET','www.uni-paderborn.de',path,body=(F/'uniweb'/name).read_bytes())
    assert exit_code(UniWebSource().sync(u))==0
    assert list((u.storage.root/'data').rglob('events.json'))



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
    u=d_environment;prepare(u);u.faculties=frozenset({'kw'})  # CT13: KW rules only with kw chosen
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


# Plan deletion §3.5 (DEL10): `resolve_sources` and `executable` for Uni-Web (and PAUL, same writer)

def test_vanished_row_is_a_candidate_and_goes_only_when_executable_del10(d_environment):
    from upb_sync_core.events.merge import candidates
    from upb_sync.sources.uni_web import resolve_sources

    u=d_environment;prepare(u);run(u)
    gone='uni-web:WS2026-27:lecture-period'
    raw=unparsed();html=raw.events
    import re
    rows=re.findall(r'<tr>.*?</tr>',html,re.S)
    row=next(r for r in rows if 'Vorlesungszeit' in r and ('2026' in r and '2027' in r))
    p=prepare_uni_web(u,replace(raw,events=html.replace(row,'')),now=NOW)
    write_uni_web(u,p,State(),complete=p.complete)  # the source writes first, without release
    resolution=resolve_sources(p,p.complete)
    found=candidates(p,resolution)
    assert gone in found['general-WS2026-27']
    executable={k:frozenset() for k in p.files}
    write_uni_web(u,p,State(),complete=p.complete,delete=p.complete,executable=executable)
    assert any(t.id==gone for t in events(u))
    executable['general-WS2026-27']=frozenset({gone})
    p2=replace(p,files={k:replace(d,inventory=read(u.storage,k,d.path)) for k,d in p.files.items()})
    state=State(retired_stores={'general-WS2026-27':'2026-11-01T10:00:00Z','course-1':'2026-11-01T10:00:00Z'})
    write_uni_web(u,p2,state,complete=p.complete,delete=p.complete,executable=executable)
    assert not any(t.id==gone for t in events(u))
    assert state.retired_stores=={'course-1':'2026-11-01T10:00:00Z'}  # written again: no longer retired
    with pytest.raises(ValueError):
        write_uni_web(u,p2,State(),complete=p.complete,delete=p.complete,executable={})


def test_table_without_semester_row_and_without_baseline_is_incomplete_minimum_del14(d_environment,monkeypatch):
    import json
    from upb_sync.sources import uni_web
    from upb_sync_core.run import AreaStatus
    u=d_environment;prepare(u)
    real=uni_web.read_events
    monkeypatch.setattr(uni_web,'read_events',lambda text:tuple(z for z in real(text) if z.label!='semester'))
    p=prepare_uni_web(u,unparsed(),now=NOW)
    table=next(a for a in p.areas if a.name=='uni-web:table')
    assert (table.status,table.error)==(AreaStatus.INCOMPLETE,'uniweb_table_unknown')
    lines=[json.loads(z) for f in (u.storage.root/'logs').glob('*.log') for z in f.read_text().splitlines()]
    assert [(z['level'],z['error']) for z in lines if z.get('comparison')=='minimum']==[('error','uniweb_table_unknown')]
    save(u.storage,State(health={'uni-web:table:rows':5}))
    p=prepare_uni_web(u,unparsed(),now=NOW)
    assert next(a for a in p.areas if a.name=='uni-web:table').status==AreaStatus.COMPLETE


# CT13 (plan calendar-tweaks §5.1; D342, D349, D351): only the rules of the chosen faculties reach the store.

KW_ONLY={'lv-abmeldung-kw','pruefung-phase-1-kw'}
NON_KW_ONLY={'lv-abmeldung','pruefung-phase-1','pruefung-phase-2','pruefung-abmeldung'}
BOTH={'lv-phase-1','lv-phase-2'}


def rule_ids(u,sem='WS2026-27'):
    return {t.id.split(':')[2] for t in events(u,sem) if t.source==Source.RULES}


@pytest.mark.parametrize('faculties, expected',[
    ({'non-kw'},BOTH|NON_KW_ONLY),({'kw'},BOTH|KW_ONLY),({'non-kw','kw'},BOTH|NON_KW_ONLY|KW_ONLY)])
def test_rule_events_of_the_chosen_faculties_ct13(d_environment,faculties,expected):
    u=d_environment;prepare(u);u.faculties=frozenset(faculties)
    _,b,_=run(u)
    assert exit_code(b)==0
    assert rule_ids(u)==expected-{'pruefung-abmeldung'}  # no PAUL exam in this run: no exam-based rule


def test_kw_keeps_the_reference_to_the_general_phase_ct13(d_environment):
    """`pruefung-phase-1-kw` begins with `pruefung-phase-1`, which is computed but not written for kw alone."""
    u=d_environment;prepare(u);u.faculties=frozenset({'kw'})
    run(u)
    kw=next(t for t in events(u) if t.id=='rules:WS2026-27:pruefung-phase-1-kw')
    assert kw.time.start.isoformat()=='2026-10-22T08:00:00+02:00'
    assert 'rules:WS2026-27:pruefung-phase-1' not in {t.id for t in events(u)}


def test_default_environment_chooses_non_kw_ct13(d_environment):
    u=d_environment;prepare(u)
    assert u.faculties==frozenset({'non-kw'})
    run(u)
    assert not rule_ids(u)&KW_ONLY


def _whole_run(u,faculties,scope):
    """Source write, deletion phase and record as the CLI does it (plan deletion §3.5)."""
    from types import SimpleNamespace
    from upb_sync import deletion
    from upb_sync_core.storage import state as state_module
    u.faculties=frozenset(faculties)
    p=prepare_uni_web(u,unparsed(),now=NOW);s=state_module.load(u.storage)
    areas=write_uni_web(u,p,s,complete=p.complete);state_module.save(u.storage,s)
    source=SimpleNamespace(name='uni-web',readings={},events_plan=p,listing=None)
    areas=deletion.run(u.storage,u.log,list(areas),deletion.Readings.of([source]),scope,now='2026-10-28T10:00:00Z')
    state_module.record_run(u.storage,exit_code=exit_code(areas),scope=scope)
    return areas


def _tombstones(u):
    import json
    from upb_sync_core.events import tombstones
    path=u.storage.root/'state'/tombstones.FILE
    return set(json.loads(path.read_text())['removed'].get('general-WS2026-27',{})) if path.exists() else set()


def test_deselected_rules_go_in_a_full_run_with_tombstones_ct13(d_environment):
    u=d_environment;prepare(u)
    _whole_run(u,{'non-kw','kw'},'full')  # first run: baselines
    assert rule_ids(u)==(BOTH|NON_KW_ONLY|KW_ONLY)-{'pruefung-abmeldung'}
    _whole_run(u,{'non-kw'},'full')
    assert rule_ids(u)==(BOTH|NON_KW_ONLY)-{'pruefung-abmeldung'}
    assert _tombstones(u)>={f'rules:WS2026-27:{r}' for r in KW_ONLY}


def test_deselected_rules_stay_in_a_partial_run_ct13(d_environment):
    u=d_environment;prepare(u)
    _whole_run(u,{'non-kw','kw'},'full')
    _whole_run(u,{'non-kw'},'partial')
    assert rule_ids(u)==(BOTH|NON_KW_ONLY|KW_ONLY)-{'pruefung-abmeldung'}
    assert not _tombstones(u)&{f'rules:WS2026-27:{r}' for r in KW_ONLY}
