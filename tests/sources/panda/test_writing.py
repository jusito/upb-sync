import json
import hashlib

from bs4 import BeautifulSoup

from panda_sync.storage.state import FileEntry, State
from panda_sync.sources.panda.activities import ActivityPage
from panda_sync.sources.panda.course_list import CourseEntry
from panda_sync.sources.panda.writing import paths_for, write_course
from panda_sync.sources.panda.structure import structure_of


def structure(titel='Abschnitt', reordered=False):
    return structure_of({'course':{'id':'980011','sectionlist':['970001'],'editmode':False},
        'section':[{'id':'970001','title':titel,'visible':True,'cmlist':['9900002','9900001'] if reordered else ['9900001','9900002']}],
        'cm':[{'id':'9900001','name':'Aufgabe','module':'assign','sectionid':'970001','uservisible':True},
              {'id':'9900002','name':'Label','module':'label','sectionid':'970001','uservisible':True}]},980011)


def test_write_stable_ids_labels_and_idempotence(panda):
    u, _ = panda
    kurs = CourseEntry(980011,'L.999.00001.WS2627','Kurs',0,True)
    state = State()
    soup = BeautifulSoup('<li class="section" data-id="970001"><div class="summary">Abschnittstext</div><li id="module-9900002"><div class="activity-altcontent"><p>Labeltext</p></div></li></li>', 'html.parser')
    pages = {9900001:ActivityPage('<p>Aufgabentext</p>',assignment_page=True)}
    s = structure()
    p = paths_for(u.storage, kurs, 'WS2026-27', s)
    assert not (u.storage.root/'data/WS2026-27').exists()
    write_course(u,kurs,'WS2026-27',s,p,soup,pages,{},(),state)
    assignment = p.activities[9900001]
    assert (p.kurs/'kurs.json').exists()
    assert json.loads((assignment/'aktivitaet.json').read_text())['module'] == 'assign'
    assert 'Labeltext' in (p.topics[970001]/'anweisungen.md').read_text()
    assert not list(p.kurs.rglob('*__m9900002'))
    first = {f:f.stat().st_mtime_ns for f in (u.storage.root/'data').rglob('*') if f.is_file()}
    submission = next((u.storage.root/'abgaben').rglob('*__m9900001'))
    zeit = submission.stat().st_mtime_ns
    write_course(u,kurs,'WS2026-27',s,p,soup,pages,{},(),state)
    assert first == {f:f.stat().st_mtime_ns for f in first}
    assert submission.stat().st_mtime_ns == zeit
    # Ein selbst hinzugefügter Alt-Export bleibt bei Umbenennung und Umsortierung erhalten.
    old = assignment/'bewertung.json'
    old.write_text('{"grade":"10"}')
    file=assignment/'geladen.pdf'
    file.write_bytes(b'Geladen')
    state.dateien.append(FileEntry('/pluginfile.php/960001/mod_assign/intro/0/geladen.pdf',None,7,None,
                                    hashlib.sha256(b'Geladen').hexdigest(),str(file.relative_to(u.storage.root))))
    state.teile['probe']={'ziel':str(file.relative_to(u.storage.root)),'quellpfad':'/pluginfile.php/960001/mod_assign/intro/0/geladen.pdf'}
    s = structure('Umbenannt', reordered=True)
    p2 = paths_for(u.storage,kurs,'WS2026-27',s)
    write_course(u,kurs,'WS2026-27',s,p2,soup,pages,{},(),state)
    assert not p.topics[970001].exists()
    assert (p2.activities[9900001]/'bewertung.json').read_text() == '{"grade":"10"}'
    assert p2.activities[9900001].name.startswith('02_')
    assert state.dateien[0].lokaler_pfad==str((p2.activities[9900001]/'geladen.pdf').relative_to(u.storage.root))
    assert state.teile['probe']['ziel']==state.dateien[0].lokaler_pfad
    assert next((u.storage.root/'abgaben').rglob('*__m9900001')) == submission


def test_dry_run_writes_nothing(panda):
    u, _ = panda
    u.dry_run = u.storage.dry_run = True
    k = CourseEntry(980011,'L.999.00001.WS2627','Kurs',0,True)
    s = structure()
    p = paths_for(u.storage,k,'WS2026-27',s)
    write_course(u,k,'WS2026-27',s,p,BeautifulSoup('', 'html.parser'),{}, {},(),State())
    assert not list((u.storage.root/'data').iterdir())
    assert not list((u.storage.root/'abgaben').iterdir())
    assert u.storage.planned


def test_move_leads_copies_open_jobs_with(panda):
    """Plan Medien-zweistufig §7.2, M9: B aktualisiert auch `kodierung[*].kopien[*].ziel`."""
    u, _ = panda
    kurs = CourseEntry(980011,'L.999.00001.WS2627','Kurs',0,True)
    soup = BeautifulSoup('<li class="section" data-id="970001"><div class="summary">x</div></li>', 'html.parser')
    pages = {9900001:ActivityPage('<p>Aufgabentext</p>',assignment_page=True)}
    state = State()
    s = structure()
    p = paths_for(u.storage, kurs, 'WS2026-27', s)
    write_course(u,kurs,'WS2026-27',s,p,soup,pages,{},(),state)
    copy_item = str((p.activities[9900001]/'youtube__AbCdEfGhIj0.mp4').relative_to(u.storage.root))
    foreign = 'data/anderer__1/youtube__AbCdEfGhIj0.mp4'
    state.kodierung['a'*16] = {'kopien':[{'ziel':copy_item,'kurs':980011,'cmid':9900001},
                                         {'ziel':foreign,'kurs':1,'cmid':None}]}
    s = structure('Umbenannt', reordered=True)
    p2 = paths_for(u.storage,kurs,'WS2026-27',s)
    write_course(u,kurs,'WS2026-27',s,p2,soup,pages,{},(),state)
    destinations = [k['ziel'] for k in state.kodierung['a'*16]['kopien']]
    assert destinations == [str((p2.activities[9900001]/'youtube__AbCdEfGhIj0.mp4').relative_to(u.storage.root)), foreign]
