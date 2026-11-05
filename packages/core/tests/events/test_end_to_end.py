import hashlib
import json
from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from upb_sync_core.storage.state import State
from upb_sync_core.run import exit_code
from upb_sync_core.events.model import Date, Source, Subsource, EventType, from_json
from upb_sync_core.events.panda import (PandaEventsRaw, PandaDestinations, prepare_panda, write_panda)
from upb_sync_core.events.store import read, write
from events.test_model import cal_event
from events.test_panda import NOW, course_raw, month, line
from events.test_store import storage_for


def environment(tmp_path, *, dry_run=False):
    a,r,l,s = storage_for(tmp_path,dry_run=dry_run)
    return SimpleNamespace(storage=a,register=r,log=l,dry_run=dry_run),s


def destinations(tmp_path):
    return PandaDestinations({980001:tmp_path/'data/WS2026-27/A__c980001',
                       980002:tmp_path/'data/WS2026-27/B__c980002'},
                      {'L.999.00001.WS2627':980001})


def unparsed(*,events=(),kurse=(),ics=b'BEGIN:VCALENDAR\nEND:VCALENDAR',months=True,now=NOW):
    m = {'weeks':[{'days':[{'events':list(events)}]}]}
    return PandaEventsRaw(ics,now,{(2026,10):m} if months else None,now,tuple(kurse))


def event(id=9000001,kurs=980001,cmid=9900001,zeit=None):
    e = month()['weeks'][0]['days'][0]['events'][0].copy()
    e.update(id=id,course={'id':kurs},url=f'https://panda.uni-paderborn.de/mod/assign/view.php?id={cmid}')
    if zeit:
        e['timestart'] = int(zeit.timestamp())
    return e


def run(env,raw,targets,*,delete=None,complete=None,state=None):
    p = prepare_panda(env,raw,targets,now=raw.ics_fetched)
    state = State() if state is None else state
    b = write_panda(env,p,state,complete=p.complete if complete is None else complete,
                       delete=p.complete if delete is None else delete)
    return p,b,state


def inventory(env,targets,kurs=980001):
    return read(env.storage,f'kurs-{kurs}',targets.kurse[kurs]/'termine.json').cal_events


def hash_files(tmp_path):
    return {p.relative_to(tmp_path).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in tmp_path.rglob('*') if p.is_file()}


def test_prepare_writes_nothing_e2e_fetches(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    raw = unparsed(events=[event()],kurse=[course_raw(line())])
    before = hash_files(tmp_path)
    plan = prepare_panda(env,raw,targets,now=NOW)
    assert hash_files(tmp_path) == before
    s = State()
    assert exit_code(write_panda(env,plan,s,complete=plan.complete)) == 0
    t, = inventory(env,targets)
    assert t.id == 'panda:event:9000001' and t.typ is EventType.SUBMISSION
    assert t.herkunft == {Subsource.PANDA_MONTH_VIEW,Subsource.PANDA_HTML}
    assert 'panda-html:980001' in s.abrufe
    assert s.abrufe['panda-ics']['abgerufen'] == '2026-10-27T10:00:00Z'
    assert s.abrufe['panda-monatsansicht']['von'] == '2026-09-30T22:00:00Z'
    assert (tmp_path/'state/termine/kurs-980001.json').read_bytes() == (targets.kurse[980001]/'termine.json').read_bytes()


@pytest.mark.parametrize('release', ['keine','spaetes_h4','ja'])
def test_deletion_releases_and_old_fetch(tmp_path,release):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = cal_event(zeit=Date(date(2026,10,28),date(2026,10,28)))
    outer = cal_event(id='panda:event:9000002',zeit=Date(date(2026,9,1),date(2026,9,1)))
    write(env.storage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[old,outer])
    p,b,s = run(env,unparsed(),targets,delete=frozenset() if release != 'ja' else None,
                 complete=frozenset() if release=='spaetes_h4' else None)
    ts = inventory(env,targets)
    assert {t.id for t in ts} == ({outer.id} if release=='ja' else {old.id,outer.id})
    assert all(t.abgerufen == old.abgerufen for t in ts)
    assert bool(s.abrufe) == (release != 'spaetes_h4')
    if release == 'spaetes_h4':
        assert exit_code(b) == 1


def test_invalid_releases_are_rejected(tmp_path):
    env,_ = environment(tmp_path)
    p = prepare_panda(env,unparsed(months=False),destinations(tmp_path),now=NOW)
    with pytest.raises(ValueError):
        write_panda(env,p,State(),complete=frozenset({Subsource.PAUL_ICS}))
    with pytest.raises(ValueError):
        write_panda(env,p,State(),complete=p.complete,delete=frozenset({Subsource.PANDA_MONTH_VIEW}))


@pytest.mark.parametrize('ics,months', [(b'<html>Login</html>',True),(None,False)])
def test_incomplete_sources_protect_inventory(tmp_path,ics,months):
    env,stderr = environment(tmp_path)
    targets = destinations(tmp_path)
    old = cal_event(herkunft=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}))
    write(env.storage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[old])
    _,b,s = run(env,unparsed(ics=ics,months=months),targets)
    assert exit_code(b) == 1 and inventory(env,targets) == (old,)
    assert 'panda-ics' not in s.abrufe


def test_assignment_page_kept_after_grade_then_removal(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    row = line(label='Letzte Abgabemöglichkeit:',page='aufgabe')
    run(env,unparsed(kurse=[course_raw(row)]),targets)
    assert inventory(env,targets)[0].typ is EventType.CUTOFF
    run(env,unparsed(kurse=[course_raw(assignment_pages=frozenset())]),targets)
    assert len(inventory(env,targets)) == 1
    run(env,unparsed(kurse=[course_raw(cmids=frozenset(),assignment_pages=frozenset())]),targets)
    assert not inventory(env,targets)


def test_assignment_pages_cm_supersession_through_event(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    run(env,unparsed(kurse=[course_raw(line(page='aufgabe'))]),targets)
    assert inventory(env,targets)[0].id == 'panda:cm:9900001:abgabe'
    run(env,unparsed(events=[event()],kurse=[course_raw(assignment_pages=frozenset())]),targets)
    assert {t.id for t in inventory(env,targets)} == {'panda:event:9000001'}


def test_html_in_kept_event_outside_the_window(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = cal_event(typ=EventType.SUBMISSION,aktivitaet=9900001,kurs=980001,
                 zeit=Date(date(2026,9,1),date(2026,9,1)))
    write(env.storage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[old])
    run(env,unparsed(kurse=[course_raw(line())]),targets)
    t, = inventory(env,targets)
    assert t.id == old.id and t.zeit == old.zeit
    assert Subsource.PANDA_HTML in t.herkunft


@pytest.mark.parametrize('variant', ['vollstaendig', 'ausserhalb', 'monat_fehlt',
                                    'ohne_loeschfreigabe', 'spaetes_h4'])
def test_html_replaces_only_actually_deleted_old_event(tmp_path,variant):
    from upb_sync_core.events.times import from_utc
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old_time = from_utc(datetime(2026,9,28,10,tzinfo=UTC) if variant=='ausserhalb'
                      else datetime(2026,10,28,10,tzinfo=UTC))
    old = cal_event(typ=EventType.SUBMISSION,kurs=980001,aktivitaet=9900001,zeit=old_time,
                 herkunft=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW,
                                    Subsource.PANDA_HTML}))
    path = targets.kurse[980001]/'termine.json'
    write(env.storage,env.register,'kurs-980001',path,[old])
    raw = unparsed(months=variant!='monat_fehlt',
              kurse=[course_raw(line(val='Donnerstag, 29. Oktober 2026, 12:00'))])
    before = hash_files(tmp_path)
    plan = prepare_panda(env,raw,targets,now=NOW)
    assert hash_files(tmp_path) == before
    complete = frozenset() if variant=='spaetes_h4' else plan.complete
    delete = frozenset() if variant in ('ohne_loeschfreigabe','spaetes_h4') else complete
    write_panda(env,plan,State(),complete=complete,delete=delete)
    t, = inventory(env,targets)
    if variant=='vollstaendig':
        assert t.id == 'panda:cm:9900001:abgabe'
        assert t.zeit.start.isoformat() == '2026-10-29T12:00:00+01:00'
        assert t.herkunft == {Subsource.PANDA_HTML}
    else:
        assert t.id == old.id and t.zeit == old.zeit
    assert path.read_bytes() == (tmp_path/'state/termine/kurs-980001.json').read_bytes()


def test_same_plan_decides_html_join_first_with_later_release(tmp_path):
    from upb_sync_core.events.times import from_utc
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = cal_event(typ=EventType.SUBMISSION,kurs=980001,aktivitaet=9900001,
                 zeit=from_utc(datetime(2026,10,28,10,tzinfo=UTC)),
                 herkunft=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW,
                                    Subsource.PANDA_HTML}))
    write(env.storage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[old])
    raw = unparsed(kurse=[course_raw(line(val='Donnerstag, 29. Oktober 2026, 12:00'))])
    plan = prepare_panda(env,raw,targets,now=NOW)
    planned = dict(plan.dateien)
    write_panda(env,plan,State(),complete=plan.complete)
    assert inventory(env,targets)[0].id == old.id
    write_panda(env,plan,State(),complete=plan.complete,delete=plan.complete)
    t, = inventory(env,targets)
    assert t.id == 'panda:cm:9900001:abgabe'
    assert t.zeit.start.isoformat() == '2026-10-29T12:00:00+01:00'
    assert dict(plan.dateien) == planned


def run_with_current_and_kept_override(tmp_path):
    from upb_sync_core.events.times import from_utc
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = cal_event(id='panda:event:9000002',typ=EventType.SUBMISSION,kurs=980001,aktivitaet=9900001,
                 zeit=from_utc(datetime(2027,10,27,9,tzinfo=UTC)),
                 herkunft=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}))
    write(env.storage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[old])
    current = event(zeit=datetime(2026,10,28,10,tzinfo=UTC))
    ical = b'BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:9000001@panda.uni-paderborn.de\nSUMMARY:Aktuell\nDTSTART:20261028T100000Z\nEND:VEVENT\nEND:VCALENDAR'
    raw = replace(unparsed(ics=ical,kurse=[course_raw(line(val='Mittwoch, 27. Oktober 2027, 11:00'))]),
                  months={(2026,10):month(current),(2027,10):{'weeks':[]}})
    _,b,_ = run(env,raw,targets)
    assert exit_code(b) == 0
    return env,targets,old


def test_override_html_same_old_time_goes_before_current_event(tmp_path):
    env,targets,old = run_with_current_and_kept_override(tmp_path)
    ts = {t.id:t for t in inventory(env,targets)}
    assert set(ts) == {'panda:event:9000001',old.id}
    assert ts[old.id].herkunft == old.herkunft | {Subsource.PANDA_HTML}
    assert ts['panda:event:9000001'].herkunft == {Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}


@pytest.mark.parametrize('specify_correct_origin',[False,True])
def test_override_html_origin_protects_on_later_html_partial_outage(tmp_path,specify_correct_origin):
    env,targets,old = run_with_current_and_kept_override(tmp_path)
    path = targets.kurse[980001]/'termine.json'
    if specify_correct_origin:
        # Control check: with the correct origin the existing deletion protection must apply.
        ts = [replace(t,herkunft=t.herkunft|{Subsource.PANDA_HTML}) if t.id == old.id else t
              for t in inventory(env,targets)]
        write(env.storage,env.register,'kurs-980001',path,ts)
    later = NOW+timedelta(days=7)
    raw = replace(unparsed(now=later,kurse=[course_raw(complete=False,abgerufen=later)]),
                  months={(2027,10):{'weeks':[]}})
    _,b,_ = run(env,raw,targets)
    assert exit_code(b) == 1
    ts = {t.id:t for t in inventory(env,targets)}
    assert old.id in ts and ts[old.id].zeit == old.zeit
    assert Subsource.PANDA_HTML in ts[old.id].herkunft
    assert path.read_bytes() == (tmp_path/'state/termine/kurs-980001.json').read_bytes()


def test_destination_choice_general_and_foreign_sources(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    general = tmp_path/'data/WS2026-27/allgemein/termine.json'
    p = cal_event(id='paul:sitzung:42',quelle=Source.PAUL,herkunft=frozenset({Subsource.PAUL_ICS}))
    r = cal_event(id='regeln:WS2026-27:test',quelle=Source.RULES,herkunft=frozenset({Subsource.RULES}),verbindlich=False)
    write(env.storage,env.register,'allgemein-WS2026-27',general,[p,r])
    e = event()
    del e['course']
    run(env,unparsed(events=[e,event(9000002,kurs=980003)]),targets)
    ts = read(env.storage,'allgemein-WS2026-27',general).cal_events
    assert {t.id for t in ts} == {p.id,r.id,'panda:event:9000001'}
    assert all('9000002' not in p.read_text() for p in tmp_path.rglob('termine.json'))


@pytest.mark.parametrize('damage', ['geaendert','geloescht','kein_json'])
def test_data_from_state_restore_also_only_kept(tmp_path,damage):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = cal_event(zeit=Date(date(2026,9,1),date(2026,9,1)))
    path = targets.kurse[980001]/'termine.json'
    write(env.storage,env.register,'kurs-980001',path,[old])
    if damage=='geloescht':
        path.unlink()
    else:
        path.write_text('kein JSON' if damage=='kein_json' else path.read_text().replace('Termin','Lokal'))
    _,b,_ = run(env,unparsed(),targets)
    assert exit_code(b) == 0
    assert inventory(env,targets) == (old,)
    assert path.read_bytes() == (tmp_path/'state/termine/kurs-980001.json').read_bytes()


def test_broken_general_blocks_also_foreign_sources(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    path = tmp_path/'data/WS2026-27/allgemein/termine.json'
    write(env.storage,env.register,'allgemein-WS2026-27',path,[cal_event()])
    state = tmp_path/'state/termine/allgemein-WS2026-27.json'
    data = json.loads(state.read_text())
    data['termine'].append({'id':'kaputt'})
    state.write_text(json.dumps(data))
    before = (state.read_bytes(),path.read_bytes())
    _,b,_ = run(env,unparsed(),targets)
    assert exit_code(b) == 1
    assert (state.read_bytes(),path.read_bytes()) == before


@pytest.mark.parametrize('release,blocked', [(True,False),(False,False),(True,True)])
def test_destination_change_outside_window(tmp_path,release,blocked):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = cal_event(typ=EventType.SUBMISSION,kurs=980001,aktivitaet=9900001,
                 zeit=Date(date(2026,9,1),date(2026,9,1)))
    write(env.storage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[old])
    if blocked:
        write(env.storage,env.register,'kurs-980002',targets.kurse[980002]/'termine.json',[])
        (tmp_path/'state/termine/kurs-980002.json').write_text('kein JSON')
    run(env,unparsed(events=[event(kurs=980002)]),targets,delete=None if release else frozenset())
    assert bool(inventory(env,targets)) == (not release or blocked)
    if not blocked:
        assert inventory(env,targets,980002)[0].id == old.id


@pytest.mark.parametrize('error_on',[3,5,7])
def test_mutual_destination_change_write_abort_and_repair(tmp_path,monkeypatch,error_on):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    for kurs,id in [(980001,9000001),(980002,9000002)]:
        write(env.storage,env.register,f'kurs-{kurs}',targets.kurse[kurs]/'termine.json',
                 [cal_event(id=f'panda:event:{id}',kurs=kurs)])
    original = env.storage.write_json
    count = 0
    def failure(path,payload):
        nonlocal count
        count += 1
        if count == error_on:
            raise OSError('synthetischer Schreibfehler')
        return original(path,payload)
    monkeypatch.setattr(env.storage,'write_json',failure)
    raw = unparsed(events=[event(9000001,980002),event(9000002,980001,9900002)])
    _,b,_ = run(env,raw,targets)
    assert exit_code(b) == 1
    ids = Counter(t.id for kurs in targets.kurse for t in inventory(env,targets,kurs))
    assert ids['panda:event:9000001'] >= 1 and ids['panda:event:9000002'] >= 1
    monkeypatch.setattr(env.storage,'write_json',original)
    _,b,_ = run(env,raw,targets)
    assert exit_code(b) == 0
    assert [t.id for t in inventory(env,targets)] == ['panda:event:9000002']
    assert [t.id for t in inventory(env,targets,980002)] == ['panda:event:9000001']


def test_dry_run_and_second_run(tmp_path):
    env,_ = environment(tmp_path,dry_run=True)
    targets = destinations(tmp_path)
    state = State()
    run(env,unparsed(events=[event()]),targets,state=state)
    assert not hash_files(tmp_path) and not state.abrufe
    assert {p.name for _,p in env.storage.planned} >= {'termine.json','kurs-980001.json'}
    env.dry_run = env.storage.dry_run = False
    run(env,unparsed(events=[event()]),targets)
    before = inventory(env,targets)[0]
    run(env,unparsed(events=[event()],now=NOW+timedelta(days=1)),targets)
    after = inventory(env,targets)[0]
    assert after == replace(before,abgerufen=NOW+timedelta(days=1))


def test_zero_inventory_metric_and_month_structure(tmp_path):
    env,stderr = environment(tmp_path)
    targets = destinations(tmp_path)
    p,b,_ = run(env,unparsed(),targets)
    assert exit_code(b) == 0
    assert p.metrics[Subsource.PANDA_ICS] == 0
    assert 'events_panda_ics' in stderr.getvalue()
    old = cal_event(herkunft=frozenset({Subsource.PANDA_MONTH_VIEW}))
    write(env.storage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[old])
    raw = replace(unparsed(),months={(2026,10):{}})
    p,b,s = run(env,raw,targets)
    assert exit_code(b) == 1
    assert inventory(env,targets) == (old,)
    assert 'panda-monatsansicht' not in s.abrufe


def test_event_in_one_and_300_days_enriched(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    events,ical = [], ['BEGIN:VCALENDAR']
    for i,days in enumerate((1,300),1):
        start = NOW+timedelta(days=days)
        e = event(9000000+i,cmid=9900000+i,zeit=start)
        events.append(e)
        ical += ['BEGIN:VEVENT',f'UID:{9000000+i}@panda.uni-paderborn.de',
                 'SUMMARY:Titel ist kein Typ',start.strftime('DTSTART:%Y%m%dT%H%M%SZ'),'END:VEVENT']
    ical.append('END:VCALENDAR')
    raw = unparsed(events=events,ics='\n'.join(ical).encode())
    run(env,raw,targets)
    ts = inventory(env,targets)
    assert len(ts) == 2
    assert all(t.typ is EventType.SUBMISSION and t.aktivitaet and t.zuordnung == 'sicher' for t in ts)
    assert all(t.herkunft == {Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW} for t in ts)


def test_ics_categories_and_identity_over_destination_change(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    ical = b'BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:9000001@panda.uni-paderborn.de\nSUMMARY:Alter Titel\nDTSTART:20261101T120000Z\nCATEGORIES:L.999.00001.WS2627\nEND:VEVENT\nEND:VCALENDAR'
    run(env,unparsed(ics=ical),targets)
    t, = inventory(env,targets)
    assert t.kurs == 980001 and t.zuordnung == 'offen' and t.typ is EventType.OTHER
    raw = unparsed(ics=ical.replace(b'Alter Titel',b'Neuer Titel').replace(b'20261101',b'20261102'),
              events=[event(kurs=980002)])
    run(env,raw,targets)
    assert not inventory(env,targets)
    new, = inventory(env,targets,980002)
    assert new.id == t.id and new.titel == 'Neuer Titel' and new.zeit != t.zeit


def test_excluded_course_stays_byte_identical(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    path = tmp_path/'data/WS2026-27/C__c980003/termine.json'
    write(env.storage,env.register,'kurs-980003',path,[cal_event(kurs=980003)])
    before = path.read_bytes()
    run(env,unparsed(events=[event(kurs=980003)]),targets)
    assert path.read_bytes() == before
    assert (tmp_path/'state/termine/kurs-980003.json').read_bytes() == before
    assert not inventory(env,targets) and not inventory(env,targets,980002)


def test_invalid_html_blocks_delete_but_not_other_course(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = cal_event(id='panda:cm:9900001:abgabe',typ=EventType.SUBMISSION,aktivitaet=9900001,
                 herkunft=frozenset({Subsource.PANDA_HTML}))
    for kurs in targets.kurse:
        write(env.storage,env.register,f'kurs-{kurs}',targets.kurse[kurs]/'termine.json',[replace(old,kurs=kurs)])
    raw = unparsed(kurse=[course_raw(line(label='neues Label:')),
                    course_raw(kurs=980002,cmids=frozenset(),assignment_pages=frozenset())])
    _,b,s = run(env,raw,targets)
    assert exit_code(b) == 1
    assert len(inventory(env,targets)) == 1 and not inventory(env,targets,980002)
    assert 'panda-html:980001' not in s.abrufe and 'panda-html:980002' in s.abrufe


def test_inventory_fixtures_inside_outside_and_foreign_sources(tmp_path):
    from helpers.paths import EVENT_FIXTURES as FIXTURES
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    course_inventory = from_json(json.loads((FIXTURES/'bestand_kurs.json').read_text()))
    foreign = from_json(json.loads((FIXTURES/'bestand_allgemein.json').read_text()))
    write(env.storage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',course_inventory)
    general = tmp_path/'data/WS2026-27/allgemein/termine.json'
    write(env.storage,env.register,'allgemein-WS2026-27',general,foreign)
    run(env,unparsed(),targets)
    assert {t.id for t in inventory(env,targets)} == {'panda:event:9200001','panda:event:9200002','panda:cm:9900001:abgabe'}
    assert read(env.storage,'allgemein-WS2026-27',general).cal_events == foreign


def test_override_same_time_beats_smallest_event_id(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    a,b = event(),event(9000002,zeit=datetime(2026,10,19,9,tzinfo=UTC))
    a['timestart'] = int(datetime(2026,10,19,8,tzinfo=UTC).timestamp())
    _,areas,_ = run(env,unparsed(events=[a,b],kurse=[course_raw(line())]),targets)
    assert exit_code(areas) == 0
    ts = {t.id:t for t in inventory(env,targets)}
    assert Subsource.PANDA_HTML not in ts['panda:event:9000001'].herkunft
    assert Subsource.PANDA_HTML in ts['panda:event:9000002'].herkunft


def test_november_subsequent_event_and_outage(tmp_path):
    from upb_sync_core.events import months_to_read
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    nov1 = datetime(2026,11,1,12,tzinfo=UTC)
    nov8 = datetime(2026,11,8,12,tzinfo=UTC)
    nov29 = datetime(2026,11,29,12,tzinfo=UTC)
    state = State()
    run(env,replace(unparsed(now=nov1),months={(2026,11):{'weeks':[]}}),targets,state=state)
    last = datetime.fromisoformat(state.abrufe['panda-monatsansicht']['abgerufen'])
    assert months_to_read(last,date(2026,10,1),nov8)[0] == (2026,11)
    created = event(zeit=datetime(2026,11,2,12,tzinfo=UTC))
    raw = replace(unparsed(events=[created],now=nov8),months={(2026,11):month(created)})
    run(env,raw,targets,state=state)
    assert len(inventory(env,targets)) == 1
    last = datetime.fromisoformat(state.abrufe['panda-monatsansicht']['abgerufen'])
    assert months_to_read(last,date(2026,10,1),nov29)[0] == (2026,11)
