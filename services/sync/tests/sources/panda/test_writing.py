import json
import hashlib

from bs4 import BeautifulSoup

from upb_sync_core.storage.state import FileEntry, State
from upb_sync.sources.panda.activities import ActivityPage
from upb_sync.sources.panda.course_list import CourseEntry
from upb_sync.sources.panda.writing import paths_for, write_course
from upb_sync.sources.panda.structure import structure_of


def structure(title='Abschnitt', reordered=False):
    return structure_of({'course':{'id':'980011','sectionlist':['970001'],'editmode':False},
        'section':[{'id':'970001','title':title,'visible':True,'cmlist':['9900002','9900001'] if reordered else ['9900001','9900002']}],
        'cm':[{'id':'9900001','name':'Aufgabe','module':'assign','sectionid':'970001','uservisible':True},
              {'id':'9900002','name':'Label','module':'label','sectionid':'970001','uservisible':True}]},980011)


def test_write_stable_ids_labels_and_idempotence(panda):
    u, _ = panda
    course = CourseEntry(980011,'L.999.00001.WS2627','Kurs',0,True)
    state = State()
    soup = BeautifulSoup('<li class="section" data-id="970001"><div class="summary">Abschnittstext</div><li id="module-9900002"><div class="activity-altcontent"><p>Labeltext</p></div></li></li>', 'html.parser')
    pages = {9900001:ActivityPage('<p>Aufgabentext</p>',assignment_page=True)}
    s = structure()
    p = paths_for(u.storage, course, 'WS2026-27', s)
    assert not (u.storage.root/'data/WS2026-27').exists()
    write_course(u,course,'WS2026-27',s,p,soup,pages,{},(),state)
    assignment = p.activities[9900001]
    assert (p.course/'kurs.json').exists()
    assert json.loads((assignment/'aktivitaet.json').read_text())['module'] == 'assign'
    assert 'Labeltext' in (p.topics[970001]/'anweisungen.md').read_text()
    assert not list(p.course.rglob('*__m9900002'))
    first = {f:f.stat().st_mtime_ns for f in (u.storage.root/'data').rglob('*') if f.is_file()}
    submission = next((u.storage.root/'submissions').rglob('*__m9900001'))
    time = submission.stat().st_mtime_ns
    write_course(u,course,'WS2026-27',s,p,soup,pages,{},(),state)
    assert first == {f:f.stat().st_mtime_ns for f in first}
    assert submission.stat().st_mtime_ns == time
    # A self-added old export survives renaming and reordering.
    old = assignment/'bewertung.json'
    old.write_text('{"grade":"10"}')
    file=assignment/'geladen.pdf'
    file.write_bytes(b'Geladen')
    state.files.append(FileEntry('/pluginfile.php/960001/mod_assign/intro/0/geladen.pdf',None,7,None,
                                    hashlib.sha256(b'Geladen').hexdigest(),str(file.relative_to(u.storage.root))))
    state.parts['probe']={'target':str(file.relative_to(u.storage.root)),'source_path':'/pluginfile.php/960001/mod_assign/intro/0/geladen.pdf'}
    s = structure('Umbenannt', reordered=True)
    p2 = paths_for(u.storage,course,'WS2026-27',s)
    write_course(u,course,'WS2026-27',s,p2,soup,pages,{},(),state)
    assert not p.topics[970001].exists()
    assert (p2.activities[9900001]/'bewertung.json').read_text() == '{"grade":"10"}'
    assert p2.activities[9900001].name.startswith('02_')
    assert state.files[0].local_path==str((p2.activities[9900001]/'geladen.pdf').relative_to(u.storage.root))
    assert state.parts['probe']['target']==state.files[0].local_path
    assert next((u.storage.root/'submissions').rglob('*__m9900001')) == submission


def test_dry_run_writes_nothing(panda):
    u, _ = panda
    u.dry_run = u.storage.dry_run = True
    k = CourseEntry(980011,'L.999.00001.WS2627','Kurs',0,True)
    s = structure()
    p = paths_for(u.storage,k,'WS2026-27',s)
    write_course(u,k,'WS2026-27',s,p,BeautifulSoup('', 'html.parser'),{}, {},(),State())
    assert not list((u.storage.root/'data').iterdir())
    assert not list((u.storage.root/'submissions').iterdir())
    assert u.storage.planned


def test_move_leads_copies_open_jobs_with(panda):
    """Plan Medien-zweistufig §7.2, M9: B also updates `kodierung[*].kopien[*].ziel`."""
    u, _ = panda
    course = CourseEntry(980011,'L.999.00001.WS2627','Kurs',0,True)
    soup = BeautifulSoup('<li class="section" data-id="970001"><div class="summary">x</div></li>', 'html.parser')
    pages = {9900001:ActivityPage('<p>Aufgabentext</p>',assignment_page=True)}
    state = State()
    s = structure()
    p = paths_for(u.storage, course, 'WS2026-27', s)
    write_course(u,course,'WS2026-27',s,p,soup,pages,{},(),state)
    copy_item = str((p.activities[9900001]/'youtube__AbCdEfGhIj0.mp4').relative_to(u.storage.root))
    foreign = 'data/anderer__1/youtube__AbCdEfGhIj0.mp4'
    state.encoding_jobs['a'*16] = {'copies':[{'target':copy_item,'course':980011,'cmid':9900001},
                                         {'target':foreign,'course':1,'cmid':None}]}
    s = structure('Umbenannt', reordered=True)
    p2 = paths_for(u.storage,course,'WS2026-27',s)
    write_course(u,course,'WS2026-27',s,p2,soup,pages,{},(),state)
    destinations = [k['target'] for k in state.encoding_jobs['a'*16]['copies']]
    assert destinations == [str((p2.activities[9900001]/'youtube__AbCdEfGhIj0.mp4').relative_to(u.storage.root)), foreign]
