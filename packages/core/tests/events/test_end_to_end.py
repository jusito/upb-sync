import hashlib
import json
from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from upb_sync_core.storage.state import State
from upb_sync_core.run import exit_code
from upb_sync_core.events.model import Date, Source, Subsource, EventType, TimePoint, from_json
from upb_sync_core.events.panda import (PandaEventsRaw, PandaDestinations, prepare_panda, write_panda)
from upb_sync_core.events.store import read, write
from upb_sync_core.events.times import BERLIN
from events.test_model import event
from events.test_panda import NOW, course_raw, month, line
from events.test_store import storage_for


def environment(tmp_path):
    a,r,l,s = storage_for(tmp_path)
    return SimpleNamespace(storage=a,register=r,log=l),s


def destinations(tmp_path):
    return PandaDestinations({980001:tmp_path/'data/WS2026-27/A__c980001',
                       980002:tmp_path/'data/WS2026-27/B__c980002'},
                      {'L.999.00001.WS2627':980001})


def unparsed(*,events=(),courses=(),ics=b'BEGIN:VCALENDAR\nEND:VCALENDAR',months=True,now=NOW):
    m = {'weeks':[{'days':[{'events':list(events)}]}]}
    return PandaEventsRaw(ics,now,{(2026,10):m} if months else None,now,tuple(courses))


def moodle_event(id=9000001,course=980001,cmid=9900001,time=None):
    e = month()['weeks'][0]['days'][0]['events'][0].copy()
    e.update(id=id,course={'id':course},url=f'https://panda.uni-paderborn.de/mod/assign/view.php?id={cmid}')
    if time:
        e['timestart'] = int(time.timestamp())
    return e


def run(env,raw,targets,*,delete=None,complete=None,state=None):
    p = prepare_panda(env,raw,targets,now=raw.ics_fetched)
    state = State() if state is None else state
    b = write_panda(env,p,state,complete=p.complete if complete is None else complete,
                       delete=p.complete if delete is None else delete)
    return p,b,state


def inventory(env,targets,course=980001):
    return read(env.storage,f'course-{course}',targets.courses[course]/'events.json').events


def hash_files(tmp_path):
    return {p.relative_to(tmp_path).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in tmp_path.rglob('*') if p.is_file()}


def test_prepare_writes_nothing_e2e_fetches(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    raw = unparsed(events=[moodle_event()],courses=[course_raw(line())])
    before = hash_files(tmp_path)
    plan = prepare_panda(env,raw,targets,now=NOW)
    assert hash_files(tmp_path) == before
    s = State()
    assert exit_code(write_panda(env,plan,s,complete=plan.complete)) == 0
    t, = inventory(env,targets)
    assert t.id == 'panda:event:9000001' and t.type is EventType.SUBMISSION
    assert t.subsources == {Subsource.PANDA_MONTH_VIEW,Subsource.PANDA_HTML}
    assert 'panda-html:980001' in s.fetches
    assert s.fetches['panda-ics']['fetched'] == '2026-10-27T10:00:00Z'
    assert s.fetches['panda-month-view']['from'] == '2026-09-30T22:00:00Z'
    assert (tmp_path/'state/events/course-980001.json').read_bytes() == (targets.courses[980001]/'events.json').read_bytes()


@pytest.mark.parametrize('release', ['keine','spaetes_h4','ja'])
def test_deletion_releases_and_old_fetch(tmp_path,release):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = event(time=Date(date(2026,10,28),date(2026,10,28)))
    outer = event(id='panda:event:9000002',time=Date(date(2026,9,1),date(2026,9,1)))
    write(env.storage,env.register,'course-980001',targets.courses[980001]/'events.json',[old,outer])
    p,b,s = run(env,unparsed(),targets,delete=frozenset() if release != 'ja' else None,
                 complete=frozenset() if release=='spaetes_h4' else None)
    ts = inventory(env,targets)
    assert {t.id for t in ts} == ({outer.id} if release=='ja' else {old.id,outer.id})
    assert all(t.fetched == old.fetched for t in ts)
    assert bool(s.fetches) == (release != 'spaetes_h4')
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
    old = event(subsources=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}))
    write(env.storage,env.register,'course-980001',targets.courses[980001]/'events.json',[old])
    _,b,s = run(env,unparsed(ics=ics,months=months),targets)
    assert exit_code(b) == 1 and inventory(env,targets) == (old,)
    assert 'panda-ics' not in s.fetches


def test_assignment_page_kept_after_grade_then_removal(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    row = line(label='Letzte Abgabemöglichkeit:',page='assignment')
    run(env,unparsed(courses=[course_raw(row)]),targets)
    assert inventory(env,targets)[0].type is EventType.CUTOFF
    run(env,unparsed(courses=[course_raw(assignment_pages=frozenset())]),targets)
    assert len(inventory(env,targets)) == 1
    run(env,unparsed(courses=[course_raw(cmids=frozenset(),assignment_pages=frozenset())]),targets)
    assert not inventory(env,targets)


def test_assignment_pages_cm_supersession_through_event(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    run(env,unparsed(courses=[course_raw(line(page='assignment'))]),targets)
    assert inventory(env,targets)[0].id == 'panda:cm:9900001:submission'
    run(env,unparsed(events=[moodle_event()],courses=[course_raw(assignment_pages=frozenset())]),targets)
    assert {t.id for t in inventory(env,targets)} == {'panda:event:9000001'}


def test_html_in_kept_event_outside_the_window(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = event(type=EventType.SUBMISSION,activity=9900001,course=980001,
                 time=Date(date(2026,9,1),date(2026,9,1)))
    write(env.storage,env.register,'course-980001',targets.courses[980001]/'events.json',[old])
    run(env,unparsed(courses=[course_raw(line())]),targets)
    t, = inventory(env,targets)
    assert t.id == old.id and t.time == old.time
    assert Subsource.PANDA_HTML in t.subsources


@pytest.mark.parametrize('variant', ['complete', 'ausserhalb', 'monat_fehlt',
                                    'ohne_loeschfreigabe', 'spaetes_h4'])
def test_html_replaces_only_actually_deleted_old_event(tmp_path,variant):
    from upb_sync_core.events.times import from_utc
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old_time = from_utc(datetime(2026,9,28,10,tzinfo=UTC) if variant=='ausserhalb'
                      else datetime(2026,10,28,10,tzinfo=UTC))
    old = event(type=EventType.SUBMISSION,course=980001,activity=9900001,time=old_time,
                 subsources=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW,
                                    Subsource.PANDA_HTML}))
    path = targets.courses[980001]/'events.json'
    write(env.storage,env.register,'course-980001',path,[old])
    raw = unparsed(months=variant!='monat_fehlt',
              courses=[course_raw(line(val='Donnerstag, 29. Oktober 2026, 12:00'))])
    before = hash_files(tmp_path)
    plan = prepare_panda(env,raw,targets,now=NOW)
    assert hash_files(tmp_path) == before
    complete = frozenset() if variant=='spaetes_h4' else plan.complete
    delete = frozenset() if variant in ('ohne_loeschfreigabe','spaetes_h4') else complete
    write_panda(env,plan,State(),complete=complete,delete=delete)
    t, = inventory(env,targets)
    if variant=='complete':
        assert t.id == 'panda:cm:9900001:submission'
        assert t.time.start.isoformat() == '2026-10-29T12:00:00+01:00'
        assert t.subsources == {Subsource.PANDA_HTML}
    else:
        assert t.id == old.id and t.time == old.time
    assert path.read_bytes() == (tmp_path/'state/events/course-980001.json').read_bytes()


def test_same_plan_decides_html_join_first_with_later_release(tmp_path):
    from upb_sync_core.events.times import from_utc
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = event(type=EventType.SUBMISSION,course=980001,activity=9900001,
                 time=from_utc(datetime(2026,10,28,10,tzinfo=UTC)),
                 subsources=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW,
                                    Subsource.PANDA_HTML}))
    write(env.storage,env.register,'course-980001',targets.courses[980001]/'events.json',[old])
    raw = unparsed(courses=[course_raw(line(val='Donnerstag, 29. Oktober 2026, 12:00'))])
    plan = prepare_panda(env,raw,targets,now=NOW)
    planned = dict(plan.files)
    write_panda(env,plan,State(),complete=plan.complete)
    assert inventory(env,targets)[0].id == old.id
    write_panda(env,plan,State(),complete=plan.complete,delete=plan.complete)
    t, = inventory(env,targets)
    assert t.id == 'panda:cm:9900001:submission'
    assert t.time.start.isoformat() == '2026-10-29T12:00:00+01:00'
    assert dict(plan.files) == planned


def run_with_current_and_kept_override(tmp_path):
    from upb_sync_core.events.times import from_utc
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = event(id='panda:event:9000002',type=EventType.SUBMISSION,course=980001,activity=9900001,
                 time=from_utc(datetime(2027,10,27,9,tzinfo=UTC)),
                 subsources=frozenset({Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}))
    write(env.storage,env.register,'course-980001',targets.courses[980001]/'events.json',[old])
    current = moodle_event(time=datetime(2026,10,28,10,tzinfo=UTC))
    ical = b'BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:9000001@panda.uni-paderborn.de\nSUMMARY:Aktuell\nDTSTART:20261028T100000Z\nEND:VEVENT\nEND:VCALENDAR'
    raw = replace(unparsed(ics=ical,courses=[course_raw(line(val='Mittwoch, 27. Oktober 2027, 11:00'))]),
                  months={(2026,10):month(current),(2027,10):{'weeks':[]}})
    _,b,_ = run(env,raw,targets)
    assert exit_code(b) == 0
    return env,targets,old


def test_override_html_same_old_time_goes_before_current_event(tmp_path):
    env,targets,old = run_with_current_and_kept_override(tmp_path)
    ts = {t.id:t for t in inventory(env,targets)}
    assert set(ts) == {'panda:event:9000001',old.id}
    assert ts[old.id].subsources == old.subsources | {Subsource.PANDA_HTML}
    assert ts['panda:event:9000001'].subsources == {Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW}


@pytest.mark.parametrize('specify_correct_origin',[False,True])
def test_override_html_origin_protects_on_later_html_partial_outage(tmp_path,specify_correct_origin):
    env,targets,old = run_with_current_and_kept_override(tmp_path)
    path = targets.courses[980001]/'events.json'
    if specify_correct_origin:
        # Control check: with the correct origin the existing deletion protection must apply.
        ts = [replace(t,subsources=t.subsources|{Subsource.PANDA_HTML}) if t.id == old.id else t
              for t in inventory(env,targets)]
        write(env.storage,env.register,'course-980001',path,ts)
    later = NOW+timedelta(days=7)
    raw = replace(unparsed(now=later,courses=[course_raw(complete=False,fetched=later)]),
                  months={(2027,10):{'weeks':[]}})
    _,b,_ = run(env,raw,targets)
    assert exit_code(b) == 1
    ts = {t.id:t for t in inventory(env,targets)}
    assert old.id in ts and ts[old.id].time == old.time
    assert Subsource.PANDA_HTML in ts[old.id].subsources
    assert path.read_bytes() == (tmp_path/'state/events/course-980001.json').read_bytes()


def test_destination_choice_general_and_foreign_sources(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    general = tmp_path/'data/WS2026-27/general/events.json'
    p = event(id='paul:session:42',source=Source.PAUL,subsources=frozenset({Subsource.PAUL_ICS}))
    r = event(id='rules:WS2026-27:test',source=Source.RULES,subsources=frozenset({Subsource.RULES}),binding=False)
    write(env.storage,env.register,'general-WS2026-27',general,[p,r])
    e = moodle_event()
    del e['course']
    run(env,unparsed(events=[e,moodle_event(9000002,course=980003)]),targets)
    ts = read(env.storage,'general-WS2026-27',general).events
    assert {t.id for t in ts} == {p.id,r.id,'panda:event:9000001'}
    assert all('9000002' not in p.read_text() for p in tmp_path.rglob('events.json'))


@pytest.mark.parametrize('damage', ['changed','geloescht','kein_json'])
def test_data_from_state_restore_also_only_kept(tmp_path,damage):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = event(time=Date(date(2026,9,1),date(2026,9,1)))
    path = targets.courses[980001]/'events.json'
    write(env.storage,env.register,'course-980001',path,[old])
    if damage=='geloescht':
        path.unlink()
    else:
        path.write_text('kein JSON' if damage=='kein_json' else path.read_text().replace('Termin','Lokal'))
    _,b,_ = run(env,unparsed(),targets)
    assert exit_code(b) == 0
    assert inventory(env,targets) == (old,)
    assert path.read_bytes() == (tmp_path/'state/events/course-980001.json').read_bytes()


def test_broken_general_blocks_also_foreign_sources(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    path = tmp_path/'data/WS2026-27/general/events.json'
    write(env.storage,env.register,'general-WS2026-27',path,[event()])
    state = tmp_path/'state/events/general-WS2026-27.json'
    data = json.loads(state.read_text())
    data['events'].append({'id':'kaputt'})
    state.write_text(json.dumps(data))
    before = (state.read_bytes(),path.read_bytes())
    _,b,_ = run(env,unparsed(),targets)
    assert exit_code(b) == 1
    assert (state.read_bytes(),path.read_bytes()) == before


@pytest.mark.parametrize('release,blocked', [(True,False),(False,False),(True,True)])
def test_destination_change_outside_window(tmp_path,release,blocked):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = event(type=EventType.SUBMISSION,course=980001,activity=9900001,
                 time=Date(date(2026,9,1),date(2026,9,1)))
    write(env.storage,env.register,'course-980001',targets.courses[980001]/'events.json',[old])
    if blocked:
        write(env.storage,env.register,'course-980002',targets.courses[980002]/'events.json',[])
        (tmp_path/'state/events/course-980002.json').write_text('kein JSON')
    run(env,unparsed(events=[moodle_event(course=980002)]),targets,delete=None if release else frozenset())
    assert bool(inventory(env,targets)) == (not release or blocked)
    if not blocked:
        assert inventory(env,targets,980002)[0].id == old.id


@pytest.mark.parametrize('error_on',[3,5,7])
def test_mutual_destination_change_write_abort_and_repair(tmp_path,monkeypatch,error_on):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    for course,id in [(980001,9000001),(980002,9000002)]:
        write(env.storage,env.register,f'course-{course}',targets.courses[course]/'events.json',
                 [event(id=f'panda:event:{id}',course=course)])
    original = env.storage.write_json
    count = 0
    def failure(path,payload):
        nonlocal count
        count += 1
        if count == error_on:
            raise OSError('synthetischer Schreibfehler')
        return original(path,payload)
    monkeypatch.setattr(env.storage,'write_json',failure)
    raw = unparsed(events=[moodle_event(9000001,980002),moodle_event(9000002,980001,9900002)])
    _,b,_ = run(env,raw,targets)
    assert exit_code(b) == 1
    ids = Counter(t.id for course in targets.courses for t in inventory(env,targets,course))
    assert ids['panda:event:9000001'] >= 1 and ids['panda:event:9000002'] >= 1
    monkeypatch.setattr(env.storage,'write_json',original)
    _,b,_ = run(env,raw,targets)
    assert exit_code(b) == 0
    assert [t.id for t in inventory(env,targets)] == ['panda:event:9000002']
    assert [t.id for t in inventory(env,targets,980002)] == ['panda:event:9000001']


def test_second_run(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    run(env,unparsed(events=[moodle_event()]),targets)
    before = inventory(env,targets)[0]
    run(env,unparsed(events=[moodle_event()],now=NOW+timedelta(days=1)),targets)
    after = inventory(env,targets)[0]
    assert after == replace(before,fetched=NOW+timedelta(days=1))


def test_zero_inventory_metric_and_month_structure(tmp_path):
    env,stderr = environment(tmp_path)
    targets = destinations(tmp_path)
    p,b,_ = run(env,unparsed(),targets)
    assert exit_code(b) == 0
    assert p.metrics[Subsource.PANDA_ICS] == 0
    assert 'events_panda_ics' in stderr.getvalue()
    old = event(subsources=frozenset({Subsource.PANDA_MONTH_VIEW}))
    write(env.storage,env.register,'course-980001',targets.courses[980001]/'events.json',[old])
    raw = replace(unparsed(),months={(2026,10):{}})
    p,b,s = run(env,raw,targets)
    assert exit_code(b) == 1
    assert inventory(env,targets) == (old,)
    assert 'panda-month-view' not in s.fetches


def test_event_in_one_and_300_days_enriched(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    events,ical = [], ['BEGIN:VCALENDAR']
    for i,days in enumerate((1,300),1):
        start = NOW+timedelta(days=days)
        e = moodle_event(9000000+i,cmid=9900000+i,time=start)
        events.append(e)
        ical += ['BEGIN:VEVENT',f'UID:{9000000+i}@panda.uni-paderborn.de',
                 'SUMMARY:Titel ist kein Typ',start.strftime('DTSTART:%Y%m%dT%H%M%SZ'),'END:VEVENT']
    ical.append('END:VCALENDAR')
    raw = unparsed(events=events,ics='\n'.join(ical).encode())
    run(env,raw,targets)
    ts = inventory(env,targets)
    assert len(ts) == 2
    assert all(t.type is EventType.SUBMISSION and t.activity and t.attribution == 'safe' for t in ts)
    assert all(t.subsources == {Subsource.PANDA_ICS,Subsource.PANDA_MONTH_VIEW} for t in ts)


def test_ics_categories_and_identity_over_destination_change(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    ical = b'BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:9000001@panda.uni-paderborn.de\nSUMMARY:Alter Titel\nDTSTART:20261101T120000Z\nCATEGORIES:L.999.00001.WS2627\nEND:VEVENT\nEND:VCALENDAR'
    run(env,unparsed(ics=ical),targets)
    t, = inventory(env,targets)
    assert t.course == 980001 and t.attribution == 'open' and t.type is EventType.OTHER
    raw = unparsed(ics=ical.replace(b'Alter Titel',b'Neuer Titel').replace(b'20261101',b'20261102'),
              events=[moodle_event(course=980002)])
    run(env,raw,targets)
    assert not inventory(env,targets)
    new, = inventory(env,targets,980002)
    assert new.id == t.id and new.title == 'Neuer Titel' and new.time != t.time


def test_excluded_course_stays_byte_identical(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    path = tmp_path/'data/WS2026-27/C__c980003/events.json'
    write(env.storage,env.register,'course-980003',path,[event(course=980003)])
    before = path.read_bytes()
    run(env,unparsed(events=[moodle_event(course=980003)]),targets)
    assert path.read_bytes() == before
    assert (tmp_path/'state/events/course-980003.json').read_bytes() == before
    assert not inventory(env,targets) and not inventory(env,targets,980002)


def test_invalid_html_blocks_delete_but_not_other_course(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    old = event(id='panda:cm:9900001:submission',type=EventType.SUBMISSION,activity=9900001,
                 subsources=frozenset({Subsource.PANDA_HTML}))
    for course in targets.courses:
        write(env.storage,env.register,f'course-{course}',targets.courses[course]/'events.json',[replace(old,course=course)])
    raw = unparsed(courses=[course_raw(line(label='neues Label:')),
                    course_raw(course=980002,cmids=frozenset(),assignment_pages=frozenset())])
    _,b,s = run(env,raw,targets)
    assert exit_code(b) == 1
    assert len(inventory(env,targets)) == 1 and not inventory(env,targets,980002)
    assert 'panda-html:980001' not in s.fetches and 'panda-html:980002' in s.fetches


def test_inventory_fixtures_inside_outside_and_foreign_sources(tmp_path):
    from helpers.paths import EVENT_FIXTURES as FIXTURES
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    course_inventory = from_json(json.loads((FIXTURES/'bestand_kurs.json').read_text()))
    foreign = from_json(json.loads((FIXTURES/'bestand_allgemein.json').read_text()))
    write(env.storage,env.register,'course-980001',targets.courses[980001]/'events.json',course_inventory)
    general = tmp_path/'data/WS2026-27/general/events.json'
    write(env.storage,env.register,'general-WS2026-27',general,foreign)
    run(env,unparsed(),targets)
    assert {t.id for t in inventory(env,targets)} == {'panda:event:9200001','panda:event:9200002','panda:cm:9900001:submission'}
    assert read(env.storage,'general-WS2026-27',general).events == foreign


def test_override_same_time_beats_smallest_event_id(tmp_path):
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    a,b = moodle_event(),moodle_event(9000002,time=datetime(2026,10,19,9,tzinfo=UTC))
    a['timestart'] = int(datetime(2026,10,19,8,tzinfo=UTC).timestamp())
    _,areas,_ = run(env,unparsed(events=[a,b],courses=[course_raw(line())]),targets)
    assert exit_code(areas) == 0
    ts = {t.id:t for t in inventory(env,targets)}
    assert Subsource.PANDA_HTML not in ts['panda:event:9000001'].subsources
    assert Subsource.PANDA_HTML in ts['panda:event:9000002'].subsources


def test_november_subsequent_event_and_outage(tmp_path):
    from upb_sync_core.events import months_to_read
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    nov1 = datetime(2026,11,1,12,tzinfo=UTC)
    nov8 = datetime(2026,11,8,12,tzinfo=UTC)
    nov29 = datetime(2026,11,29,12,tzinfo=UTC)
    state = State()
    run(env,replace(unparsed(now=nov1),months={(2026,11):{'weeks':[]}}),targets,state=state)
    last = datetime.fromisoformat(state.fetches['panda-month-view']['fetched'])
    assert months_to_read(last,date(2026,10,1),nov8)[0] == (2026,11)
    created = moodle_event(time=datetime(2026,11,2,12,tzinfo=UTC))
    raw = replace(unparsed(events=[created],now=nov8),months={(2026,11):month(created)})
    run(env,raw,targets,state=state)
    assert len(inventory(env,targets)) == 1
    last = datetime.fromisoformat(state.fetches['panda-month-view']['fetched'])
    assert months_to_read(last,date(2026,10,1),nov29)[0] == (2026,11)


# Plan deletion §3.5 (DS-R6, DS-R8, DS-R9; DEL10): one event processing for candidates and writing

from upb_sync_core.events.merge import candidates as removal_candidates  # noqa: E402
from upb_sync_core.events.panda import resolve_panda  # noqa: E402
from upb_sync_core.events.store import Inventory  # noqa: E402


def _again(env, plan):
    """The plan with the inventories as they are on disk now (after the write of the source)."""
    files = {k: replace(d, inventory=read(env.storage, k, d.path)) for k, d in plan.files.items()}
    return replace(plan, files=files)


def _html_lines(n):
    return [line(cmid=9900000 + i, activity_name=f'Aufgabe {i}') for i in range(1, n + 1)]


def _html_raw(n, cmids=None):
    cmids = frozenset(9900000 + i for i in range(1, 7)) if cmids is None else cmids
    return course_raw(*_html_lines(n), cmids=cmids, assignment_pages=frozenset())


def test_unchanged_html_events_are_no_candidates_ds_r8_del10(tmp_path):
    env, _ = environment(tmp_path)
    targets = destinations(tmp_path)
    raw = unparsed(courses=[_html_raw(6)])
    p, _, _ = run(env, raw, targets, delete=frozenset())
    assert len(inventory(env, targets)) == 6
    plan = prepare_panda(env, raw, targets, now=NOW)
    write_panda(env, plan, State(), complete=plan.complete, delete=frozenset())  # the source writes first
    plan = _again(env, plan)
    resolution, _ = resolve_panda(plan, plan.complete)
    assert removal_candidates(plan, resolution) == {k: frozenset() for k in resolution}


def test_vanished_html_events_are_candidates_ds_r8_del10(tmp_path):
    env, _ = environment(tmp_path)
    targets = destinations(tmp_path)
    run(env, unparsed(courses=[_html_raw(6)]), targets, delete=frozenset())
    before = {t.id for t in inventory(env, targets)}
    raw = unparsed(courses=[_html_raw(2)])  # four activities lose their date line, the activities stay
    plan = prepare_panda(env, raw, targets, now=NOW)
    write_panda(env, plan, State(), complete=plan.complete, delete=frozenset())
    plan = _again(env, plan)
    resolution, _ = resolve_panda(plan, plan.complete)
    found = removal_candidates(plan, resolution)['course-980001']
    assert len(found) == 4 and found < before
    executable = {k: frozenset() for k in resolution}
    write_panda(env, plan, State(), complete=plan.complete, delete=plan.complete, executable=executable)
    assert {t.id for t in inventory(env, targets)} == before  # nothing executable: nothing removed
    executable['course-980001'] = found
    write_panda(env, _again(env, plan), State(), complete=plan.complete, delete=plan.complete, executable=executable)
    assert {t.id for t in inventory(env, targets)} == before - found


def test_supersession_and_moves_are_no_candidates_ds_r8_del10(tmp_path):
    env, _ = environment(tmp_path)
    targets = destinations(tmp_path)
    run(env, unparsed(courses=[course_raw(line())]), targets, delete=frozenset())  # panda:cm: from the page only
    (old,) = inventory(env, targets)
    assert old.id.startswith('panda:cm:')
    raw = unparsed(events=[moodle_event()], courses=[course_raw(line())])
    plan = prepare_panda(env, raw, targets, now=NOW)
    write_panda(env, plan, State(), complete=plan.complete, delete=frozenset())
    plan = _again(env, plan)
    resolution, _ = resolve_panda(plan, plan.complete)
    assert removal_candidates(plan, resolution) == {k: frozenset() for k in resolution}
    assert old.id in resolution['course-980001'].replaced
    write_panda(env, plan, State(), complete=plan.complete, delete=plan.complete,
                executable={k: frozenset() for k in resolution})
    assert [t.id for t in inventory(env, targets)] == ['panda:event:9000001']  # replaced despite nothing executable


def test_explicit_executable_needs_every_store_ds_r6_del10(tmp_path):
    env, _ = environment(tmp_path)
    targets = destinations(tmp_path)
    plan = prepare_panda(env, unparsed(courses=[course_raw(line())]), targets, now=NOW)
    with pytest.raises(ValueError):
        write_panda(env, plan, State(), complete=plan.complete, delete=plan.complete, executable={})


def _moving(tmp_path):
    """E in course-980001 (A) whose course becomes unknown: it moves to general-WS2026-27 (B)."""
    env, _ = environment(tmp_path)
    targets = destinations(tmp_path)
    e = moodle_event(id=9000005, course=980001)
    run(env, unparsed(events=[e]), targets)
    moved = dict(e, course={'id': 1})
    plan = prepare_panda(env, unparsed(events=[moved]), targets, now=NOW)
    return env, targets, plan


def test_move_between_stores_phase_one_keeps_both_copies_final_only_the_target_ds_r9_del10(tmp_path):
    env, targets, plan = _moving(tmp_path)
    resolution, _ = resolve_panda(plan, plan.complete)
    a, b = resolution['course-980001'], resolution['general-WS2026-27']
    assert 'panda:event:9000005' in {t.id for t in a.phase_one} and 'panda:event:9000005' in {t.id for t in b.final}
    assert 'panda:event:9000005' not in {t.id for t in a.final}
    assert removal_candidates(plan, resolution)['course-980001'] == frozenset()


def test_write_error_in_phase_one_keeps_the_old_copy_and_skips_phase_two_ds_r9_del10(tmp_path, monkeypatch):
    from upb_sync_core.events import panda as events_panda

    env, targets, plan = _moving(tmp_path)
    original = events_panda.write

    def failing(storage, register, key, path, events):
        if key == 'general-WS2026-27':
            raise OSError(28, 'voll')
        return original(storage, register, key, path, events)

    monkeypatch.setattr(events_panda, 'write', failing)
    areas = write_panda(env, plan, State(), complete=plan.complete, delete=plan.complete,
                        executable={k: frozenset() for k in plan.files})
    assert any(a.name == 'panda:events-write' for a in areas)
    assert [t.id for t in inventory(env, targets)] == ['panda:event:9000005']
    monkeypatch.setattr(events_panda, 'write', original)
    write_panda(env, _again(env, plan), State(), complete=plan.complete, delete=plan.complete,
                executable={k: frozenset() for k in plan.files})
    assert inventory(env, targets) == ()
    assert [t.id for t in read(env.storage, 'general-WS2026-27', tmp_path / 'data/WS2026-27/general/events.json')
            .events] == ['panda:event:9000005']


def test_locked_target_store_keeps_the_event_in_the_old_one_ds_r9_del10(tmp_path):
    env, targets, plan = _moving(tmp_path)
    files = dict(plan.files)
    files['general-WS2026-27'] = replace(files['general-WS2026-27'], inventory=Inventory('locked'))
    plan = replace(plan, files=files)
    resolution, _ = resolve_panda(plan, plan.complete)
    assert 'general-WS2026-27' not in resolution
    assert 'panda:event:9000005' in {t.id for t in resolution['course-980001'].final}


# CC2 (plan calendar-confirmation §3.1, D326): every reason to leave a store leaves a tombstone, in that store only

def _tombstones(tmp_path):
    from upb_sync_core.events import tombstones
    p = tmp_path / 'state' / tombstones.FILE
    return {k: set(v) for k, v in json.loads(p.read_text())['removed'].items()} if p.exists() else {}


def test_supersession_leaves_a_tombstone_of_the_old_id_cc2(tmp_path):
    env, _ = environment(tmp_path)
    targets = destinations(tmp_path)
    run(env, unparsed(courses=[course_raw(line())]), targets, delete=frozenset())
    (old,) = inventory(env, targets)
    assert _tombstones(tmp_path) == {}
    plan = prepare_panda(env, unparsed(events=[moodle_event()], courses=[course_raw(line())]), targets, now=NOW)
    write_panda(env, plan, State(), complete=plan.complete, delete=frozenset())
    write_panda(env, _again(env, plan), State(), complete=plan.complete, delete=plan.complete,
                executable={k: frozenset() for k in plan.files})
    assert _tombstones(tmp_path) == {'course-980001': {old.id}}


def test_move_leaves_a_tombstone_only_in_the_old_store_cc2(tmp_path):
    env, targets, plan = _moving(tmp_path)
    write_panda(env, plan, State(), complete=plan.complete, delete=plan.complete,
                executable={k: frozenset() for k in plan.files})
    assert _tombstones(tmp_path) == {'course-980001': {'panda:event:9000005'}}
    assert [t.id for t in read(env.storage, 'general-WS2026-27', tmp_path / 'data/WS2026-27/general/events.json')
            .events] == ['panda:event:9000005']


def test_write_without_release_and_first_write_leave_no_tombstone_cc2(tmp_path):
    env, _ = environment(tmp_path)
    targets = destinations(tmp_path)
    run(env, unparsed(events=[moodle_event(id=9000001), moodle_event(id=9000002, cmid=9900002)]), targets)
    run(env, unparsed(events=[moodle_event(id=9000001)]), targets, delete=frozenset())  # pilot or single source
    assert len(inventory(env, targets)) == 2 and _tombstones(tmp_path) == {}


def test_unknown_label_log_names_course_activity_and_module_field_fixes_5(tmp_path):
    """Plan field-fixes-5 §4 (D571): one warning per unknown date line with `ids=[course, cmid]` and the module
    name as `comparison`; the label text never reaches the log."""
    env,stderr = environment(tmp_path)
    targets = destinations(tmp_path)
    rows = (line(),line(cmid=9900002,module_name='workshop',label='Fremdes Label:'))
    p,b,_ = run(env,unparsed(courses=[course_raw(*rows,cmids=frozenset({9900001,9900002}))]),targets)
    assert exit_code(b) == 1
    lines = [x for x in stderr.getvalue().splitlines() if 'event_label_unknown' in x]
    assert len(lines) == 1
    assert 'comparison=workshop' in lines[0] and '980001' in lines[0] and '9900002' in lines[0]
    assert 'Fremdes' not in stderr.getvalue()


def test_unknown_label_log_module_from_fixed_list_and_per_line_field_fixes_5_r1_r2(tmp_path):
    """Review round 1: FF5-R1 a module name outside the fixed list (D244) is logged as `other`; FF5-R2 two unknown
    date lines of one activity give two warning lines."""
    env,stderr = environment(tmp_path)
    targets = destinations(tmp_path)
    rows = (line(cmid=9900002,module_name='operator_private_value',label='Erstes:'),
            line(cmid=9900003,module_name='workshop',label='Zweites:'),
            line(cmid=9900003,module_name='workshop',label='Drittes:'))
    run(env,unparsed(courses=[course_raw(*rows,cmids=frozenset({9900002,9900003}))]),targets)
    lines = [x for x in stderr.getvalue().splitlines() if 'event_label_unknown' in x]
    assert 'operator_private_value' not in stderr.getvalue()
    assert sum('9900002' in x and 'comparison=other' in x for x in lines) == 1
    assert sum('9900003' in x and 'comparison=workshop' in x for x in lines) == 2
    assert len(lines) == 3


def _store_version_2(tmp_path, key, path, events):
    """A store as the code before D573 wrote it: version 2, the copy in `data/` byte-identical."""
    payload = json.dumps({'version':2,'events':[e.to_json() for e in events]},ensure_ascii=False,indent=1,
                         sort_keys=True).encode('utf-8')
    for target in (tmp_path/'state/events'/f'{key}.json',path):
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(payload)


def test_stored_html_titles_decoded_once_without_new_ids_field_fixes_6(tmp_path):
    """Plan field-fixes-6 §2 (D573): a store of version 2 holds the PANDA titles as HTML. The next run writes version
    3 with plain titles, also for an event outside the ICS window and one whose title comes from the store (an HTML
    date joined with a kept event); same IDs, no new ones, no tombstones; another source stays as it is. A second
    run changes no byte: the titles are decoded once."""
    env,_ = environment(tmp_path)
    targets = destinations(tmp_path)
    course_path, general_path = targets.courses[980001]/'events.json', tmp_path/'data/WS2026-27/general/events.json'
    window = event(title='Research &amp; Writing beginnt',course=980001,
                   time=TimePoint(datetime(2026,11,23,12,0,tzinfo=BERLIN)))  # delivered again by the ICS
    outside = event(id='panda:event:9000002',title='Q&amp;A &amp;lt;Sitzung&amp;gt;',course=980001,
                    time=Date(date(2026,9,1),date(2026,9,1)))  # outside the ICS window: kept as stored
    joined = event(id='panda:event:9000003',title='Abgabe &amp; Test',type=EventType.SUBMISSION,course=980001,
                   activity=9900001,time=TimePoint(datetime(2026,10,19,11,0,tzinfo=BERLIN)))  # takes the HTML date
    general = event(id='panda:event:9000004',title='Sprechstunde &amp; Fragen',time=Date(date(2026,9,2),date(2026,9,2)))
    web = event(id='uni-web:WS2026-27:other-a-amp-b',source=Source.UNI_WEB,subsources=frozenset({Subsource.UNI_WEB}),
                title='A &amp; B')
    _store_version_2(tmp_path,'course-980001',course_path,[window,outside,joined])
    _store_version_2(tmp_path,'general-WS2026-27',general_path,[general,web])
    ics = ('BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:9000001@panda.uni-paderborn.de\r\n'
           'SUMMARY:Research &amp\\; Writing beginnt\r\nDTSTART:20261123T110000Z\r\n'
           'CATEGORIES:L.999.00001.WS2627\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n').encode()
    raw = unparsed(ics=ics,courses=[course_raw(line(activity_name='Abgabe & Test'))])
    _,b,_ = run(env,raw,targets)
    assert exit_code(b) == 0
    assert {t.id:t.title for t in inventory(env,targets)} == {
        window.id:'Research & Writing beginnt',outside.id:'Q&A &lt;Sitzung&gt;',joined.id:'Abgabe & Test'}
    assert {t.id:t.title for t in read(env.storage,'general-WS2026-27',general_path).events} == {
        general.id:'Sprechstunde & Fragen',web.id:'A &amp; B'}
    for key,path in (('course-980001',course_path),('general-WS2026-27',general_path)):
        assert (tmp_path/'state/events'/f'{key}.json').read_bytes() == path.read_bytes()
        assert json.loads(path.read_bytes())['version'] == 3
    assert not (tmp_path/'state/event-tombstones.json').exists()
    stores = lambda: {k:v for k,v in hash_files(tmp_path).items() if k.startswith(('state/events/','data/'))}
    before = stores()
    run(env,raw,targets)
    assert stores() == before
