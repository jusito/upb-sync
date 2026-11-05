import io
from dataclasses import replace

import pytest

from upb_sync_core.storage.storage import Storage, PathInvalid, SecretInOutput
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.events.model import Source, Subsource, EventType
from upb_sync_core.events.store import read, write
from events.test_model import event


def storage_for(tmp_path, *, dry_run=False):
    register = SecretRegister()
    stderr = io.StringIO()
    log = Log.only_stderr(register,strict=True,stderr=stderr)
    return Storage(tmp_path,register,log,dry_run=dry_run),register,log,stderr


def test_state_authoritative_fallback_and_restoration(tmp_path):
    storage,register,_,_ = storage_for(tmp_path)
    path = tmp_path/'data/WS2026-27/kurs__c980001/events.json'
    assert read(storage,'course-980001',path).status == 'missing'
    write(storage,register,'course-980001',path,[event()])
    state = tmp_path/'state/events/course-980001.json'
    assert state.read_bytes() == path.read_bytes()
    path.write_text('kein JSON')
    inventory = read(storage,'course-980001',path)
    assert inventory.status == 'valid' and inventory.events == (event(),)
    write(storage,register,'course-980001',path,inventory.events)
    assert state.read_bytes() == path.read_bytes()
    state.unlink()
    assert read(storage,'course-980001',path).events == (event(),)


@pytest.mark.parametrize('broken', ['kein JSON', '{"version":1,"termine":[{"id":"panda:event:1"}]}'])
def test_broken_authoritative_inventory_blocks_completely(tmp_path,broken):
    storage,register,_,stderr = storage_for(tmp_path)
    path = tmp_path/'data/WS2026-27/general/events.json'
    write(storage,register,'general-WS2026-27',path,[event()])
    state = tmp_path/'state/events/general-WS2026-27.json'
    state.write_text(broken)
    before = (state.read_bytes(),path.read_bytes())
    inventory = read(storage,'general-WS2026-27',path)
    assert inventory.status == 'locked'
    assert not inventory.events
    assert (state.read_bytes(),path.read_bytes()) == before
    assert 'events_inventory_invalid' in stderr.getvalue()


def test_canonicalization_all_text_fields_and_secret_atomic(tmp_path):
    storage,register,_,_ = storage_for(tmp_path)
    path = tmp_path/'data/WS2026-27/kurs__c980001/events.json'
    link = 'https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001&sesskey=EXAMPLE'
    t = event(title='Titel '+link,location=link,scope=link,url=link,
               time=replace(event().time,raw_text=link))
    write(storage,register,'course-980001',path,[t])
    text = path.read_text()
    assert 'sesskey' not in text
    assert text.count('https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001') == 5
    assert 'https://panda.uni-paderborn.de' in text
    register.remember('synthetisches-Geheimnis-12345')
    before = path.read_bytes()
    with pytest.raises(SecretInOutput):
        write(storage,register,'course-980001',path,[event(title='synthetisches-Geheimnis-12345')])
    assert path.read_bytes() == before
    assert (tmp_path/'state/events/course-980001.json').read_bytes() == before


def test_vimp_link_is_removed(tmp_path):
    storage,register,_,_ = storage_for(tmp_path)
    path = tmp_path/'data/WS2026-27/kurs__c980001/events.json'
    t = event(title='Video https://videos.uni-paderborn.de/m/abc',
               url='https://videos.uni-paderborn.de/m/abc')
    write(storage,register,'course-980001',path,[t])
    assert 'videos.uni-paderborn.de' not in path.read_text()
    assert '[Link entfernt]' in path.read_text()


def test_interface_d_and_dry_run(tmp_path):
    from datetime import date
    from upb_sync_core.events import ids
    from upb_sync_core.events.model import Caveat
    from upb_sync_core.events.semester import SemesterBoundary, name
    storage,register,_,_ = storage_for(tmp_path,dry_run=True)
    p = event(id=ids.paul_exam_provisional('L.999.00001','Klausur'),source=Source.PAUL,
               subsources=frozenset({Subsource.PAUL_EXAMS}),type=EventType.EXAM,
               caveats=frozenset({Caveat.ID_PROVISIONAL}))
    r = event(id=ids.rule('WS2026-27','deregistration','L.999.00001:Klausur'),source=Source.RULES,
               subsources=frozenset({Subsource.RULES}),binding=False,scope='general')
    assert EventType.LECTURE_FREE == 'lecture-free'
    g = SemesterBoundary(name('WS',2026),date(2026,10,1),date(2027,3,31))
    assert SemesterBoundary.from_json(g.to_json()) == g
    path = tmp_path/'data/WS2026-27/general/timetable.json'
    write(storage,register,'timetable-WS2026-27',path,[p,r])
    assert not path.exists()
    assert len(storage.planned) == 2


def test_identical_canonicalized_bytes_preserve_state_and_data_mtime(tmp_path):
    storage,register,_,_ = storage_for(tmp_path)
    path=tmp_path/'data/WS2026-27/kurs__980001/events.json'
    original=event(title='Beispiel https://panda.uni-paderborn.de/course/view.php?id=980001&sesskey=EXAMPLE')
    write(storage,register,'course-980001',path,[original])
    state=tmp_path/'state/events/course-980001.json'
    before={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in (state,path)}
    # Different source URL, identical final output.
    equal=replace(original,title=original.title.replace('EXAMPLE','OTHER_EXAMPLE'))
    write(storage,register,'course-980001',path,[equal])
    assert before=={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in before}


@pytest.mark.parametrize('action',['veraendert','geloescht'])
def test_noop_repairs_local_data_further(tmp_path,action):
    storage,register,_,_=storage_for(tmp_path)
    path=tmp_path/'data/WS2026-27/kurs__980001/events.json'
    write(storage,register,'course-980001',path,[event()])
    state=tmp_path/'state/events/course-980001.json'
    before=(state.read_bytes(),state.stat().st_mtime_ns)
    if action=='veraendert':
        path.write_bytes(b'Lokale Aenderung')
    else:
        path.unlink()
    write(storage,register,'course-980001',path,[event()])
    assert path.read_bytes()==before[0]
    assert (state.read_bytes(),state.stat().st_mtime_ns)==before


@pytest.mark.parametrize('guard',['secret_name','secret_inhalt','symlink_datei','symlink_parent','fremde_wurzel','struktur'])
def test_equality_bypasses_no_guard(tmp_path,guard):
    storage,register,_,_=storage_for(tmp_path)
    path=tmp_path/'data/WS2026-27/kurs__980001/events.json'
    t=event(title='Vertraulicher Titel')
    write(storage,register,'course-980001',path,[t])
    before=path.read_bytes()
    error=PathInvalid
    if guard=='secret_name':
        register.remember('WS2026-27')
        error=SecretInOutput
    elif guard=='secret_inhalt':
        register.remember('Vertraulicher Titel')
        error=SecretInOutput
    elif guard=='symlink_datei':
        target=tmp_path/'kopie.json'
        path.rename(target)
        path.symlink_to(target)
    elif guard=='symlink_parent':
        target=tmp_path/'kopie'
        path.parent.rename(target)
        path.parent.symlink_to(target,target_is_directory=True)
    elif guard=='fremde_wurzel':
        storage.root=tmp_path/'andere_wurzel'
    else:
        object.__setattr__(t,'id','unknown')
        error=ValueError
    with pytest.raises(error):
        write(storage,register,'course-980001',path,[t])
    assert path.read_bytes()==before


def test_state_before_data_and_error_stops_data(tmp_path,monkeypatch):
    storage,register,_,_=storage_for(tmp_path)
    path=tmp_path/'data/WS2026-27/kurs__980001/events.json'
    write(storage,register,'course-980001',path,[event()])
    state=tmp_path/'state/events/course-980001.json'
    original=storage.write_json
    calls=[]

    def record(p,d):
        calls.append(p)
        original(p,d)

    monkeypatch.setattr(storage,'write_json',record)
    write(storage,register,'course-980001',path,[event(title='Neu')])
    assert calls==[state,path]
    before=path.read_bytes()

    def broken(p,d):
        assert p==state
        raise OSError

    monkeypatch.setattr(storage,'write_json',broken)
    with pytest.raises(OSError):
        write(storage,register,'course-980001',path,[event(title='Noch neuer')])
    assert path.read_bytes()==before


def test_general_events_md_beside_events_json(tmp_path):
    """D91: writing general-<semester> also writes events.md in the order of events.json; empty removes it."""
    storage,register,_,_ = storage_for(tmp_path)
    path = tmp_path/'data/WS2026-27/general/events.json'
    later = event(id='panda:event:9000002',title='Später',course=None,activity=None)
    earlier = event(title='Früher',course=None,activity=None,
                    time=replace(event().time,start=event().time.start.replace(day=1)))
    write(storage,register,'general-WS2026-27',path,[later,earlier])
    lines = (path.parent/'events.md').read_text().splitlines()
    assert lines[0] == '# Termine – Allgemein WS2026-27'
    assert [l.split(' | ')[1] for l in lines[4:]] == ['Früher','Später']
    write(storage,register,'general-WS2026-27',path,[])
    assert not (path.parent/'events.md').exists() and path.exists()


@pytest.mark.parametrize('entry_key, folder', [('course-980001','kurs'), ('timetable-WS2026-27','general')])
def test_no_events_md_from_store_for_courses_and_timetable(tmp_path, entry_key, folder):
    """Course events.md stays with the PANDA events step (§6.4); timetable.json gets no readable copy (D91)."""
    storage,register,_,_ = storage_for(tmp_path)
    path = tmp_path/f'data/WS2026-27/{folder}/'/('timetable.json' if entry_key.startswith('timetable') else 'events.json')
    write(storage,register,entry_key,path,[event()])
    assert not (path.parent/'events.md').exists()
