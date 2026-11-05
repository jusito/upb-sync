"""Course output without IDs, identity through the manifest (plan readability §4, §5, §7)."""

import hashlib
import os

import pytest
from bs4 import BeautifulSoup

from helpers.portable import tree_problems, units
from upb_sync_core.storage import state as status
from upb_sync_core.storage.state import FileEntry, State
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput
from upb_sync.sources.panda.activities import ActivityPage
from upb_sync.sources.panda.announcements import Announcement
from upb_sync.sources.panda.course_list import CourseEntry
from upb_sync.sources.panda.grades import GradeRow
from upb_sync.sources.panda.structure import structure_of
from upb_sync.sources.panda.writing import course_dirs, paths_for, write_course

COURSE = CourseEntry(980011, 'L.999.00001.WS2627', 'L.999.00001 Kurs(in English)', 0, True)
SEM = 'WS2026-27'
SOUP = BeautifulSoup('<li class="section" data-id="970001"><div class="summary">Abschnittstext</div>'
                     '<li id="module-9900002"><div class="activity-altcontent"><p>Labeltext</p></div></li></li>',
                     'html.parser')
PAGES = {9900001: ActivityPage('<p>Aufgabentext</p>', assignment_page=True)}


def structure(title='Abschnitt', reordered=False, names=('Aufgabe', 'Label'), extra=(), sections=None):
    cms = [{'id': '9900001', 'name': names[0], 'module': 'assign', 'sectionid': '970001', 'uservisible': True},
           {'id': '9900002', 'name': names[1], 'module': 'label', 'sectionid': '970001', 'uservisible': True},
           *extra]
    order = [c['id'] for c in cms if c['sectionid'] == '970001']
    if reordered:
        order = order[::-1]
    section_list = [{'id': '970001', 'title': title, 'visible': True, 'cmlist': order}]
    for sid, stitle in (sections or {}).items():
        section_list.append({'id': sid, 'title': stitle, 'visible': True,
                             'cmlist': [c['id'] for c in cms if c['sectionid'] == sid]})
    return structure_of({'course': {'id': '980011', 'sectionlist': [s['id'] for s in section_list], 'editmode': False},
                         'section': section_list, 'cm': cms}, 980011)


def run(u, state, s, *, course=COURSE, semester=SEM, pages=PAGES, grades=(), announcements=(), soup=SOUP):
    p = paths_for(u.storage, course, semester, s, state.manifest)
    links = write_course(u, course, semester, s, p, soup, pages, grades, announcements, state)
    if not u.dry_run:
        status.save(u.storage, state)
    return p, links


def tree(root):
    return {p.relative_to(root).as_posix(): (p.read_bytes() if p.is_file() else None)
            for p in sorted(root.rglob('*'))}


def test_layout_without_ids_manifest_and_idempotence(panda):
    """RD3, RD4, RD29: names without IDs, course name without course number, manifest, second run identical."""
    u, _ = panda
    state = State()
    p, _ = run(u, state, structure())
    root = u.storage.root
    assert p.course == root / 'data' / SEM / 'Kurs'
    assert p.sections[970001] == p.course / '01 Abschnitt'
    assert p.activities[9900001] == p.sections[970001] / '01 Aufgabe'
    assert 'Labeltext' in (p.sections[970001] / 'instructions.md').read_text()
    assert (p.activities[9900001] / 'instructions.md').read_text().strip() == 'Aufgabentext'
    assert not any(n in {'kurs.json', 'aktivitaet.json', 'bewertung.json', 'anweisung.md', 'anweisungen.md'}
                   for n in (x.name for x in root.rglob('*')))
    m = state.manifest
    assert m['courses']['980011'] == {'path': f'data/{SEM}/Kurs', 'semester': SEM, 'shortname': COURSE.shortname,
                                      'fullname': COURSE.fullname,
                                      'url': 'https://panda.uni-paderborn.de/course/view.php?id=980011'}
    assert m['sections']['970001']['path'] == f'data/{SEM}/Kurs/01 Abschnitt'
    assert m['activities']['9900001']['module'] == 'assign' and '9900002' not in m['activities']
    assert m['submissions']['9900001'] == {'course': 980011, 'path': f'submissions/{SEM}/Kurs/Aufgabe'}
    for kind in ('courses', 'sections', 'activities', 'submissions'):
        assert all((root / e['path']).is_dir() for e in m[kind].values())
    assert tree_problems(root / 'data') == [] and tree_problems(root / 'submissions') == []
    before, state_bytes = tree(root / 'data'), (root / 'state/state.json').read_bytes()
    mtimes = {f: f.stat().st_mtime_ns for f in (root / 'data').rglob('*') if f.is_file()}
    run(u, status.load(u.storage), structure())
    assert tree(root / 'data') == before and (root / 'state/state.json').read_bytes() == state_bytes
    assert mtimes == {f: f.stat().st_mtime_ns for f in mtimes}


def test_rename_through_manifest_keeps_files_and_paths(panda):
    """RD5: new title, new position, other semester → moved; inode, state paths and copies follow."""
    u, _ = panda
    root = u.storage.root
    state = State()
    p, _ = run(u, state, structure())
    file = p.activities[9900001] / 'geladen.pdf'
    file.write_bytes(b'Geladen')
    inode = file.stat().st_ino
    rel = file.relative_to(root).as_posix()
    state.files.append(FileEntry('/pluginfile.php/960001/mod_assign/intro/0/geladen.pdf', None, 7, None,
                                 hashlib.sha256(b'Geladen').hexdigest(), rel))
    state.parts['a' * 16] = {'target': rel, 'source_path': '/pluginfile.php/960001/mod_assign/intro/0/geladen.pdf'}
    state.encoding_jobs['a' * 16] = {
        'inputs': ['a' * 16], 'source_content_sha256': '1' * 64, 'source_path': 'vimp/m106',
        'version': {'etag': None, 'size': 1, 'last_modified': None}, 'source_identity': None, 'tracks': [],
        'audio': None, 'duration': None, 'course': 980011, 'cmid': 9900001, 'since': '2026-11-03T09:00:00.000000Z',
        'copies': [{'target': rel, 'course': 980011, 'cmid': 9900001},
                   {'target': 'data/anderer/x.mp4', 'course': 1, 'cmid': None}]}
    submissions = tree(root / 'submissions')
    s = structure('Umbenannt', reordered=True, extra=[{'id': '9900003', 'name': 'Neu', 'module': 'page',
                                                      'sectionid': '970001', 'uservisible': True}])
    p2, _ = run(u, state, s, semester='SS2027')
    new = p2.activities[9900001] / 'geladen.pdf'
    assert p2.activities[9900001] == root / 'data/SS2027/Kurs/01 Umbenannt/03 Aufgabe'
    assert new.stat().st_ino == inode and not p.course.exists()
    assert state.files[0].local_path == state.parts['a' * 16]['target'] == new.relative_to(root).as_posix()
    assert [c['target'] for c in state.encoding_jobs['a' * 16]['copies']] == [new.relative_to(root).as_posix(),
                                                                             'data/anderer/x.mp4']
    assert state.manifest['activities']['9900001']['path'] == 'data/SS2027/Kurs/01 Umbenannt/03 Aufgabe'
    assert tree(root / 'submissions') == submissions  # D13: nothing renamed below submissions/


def test_swap_of_same_named_activities_and_resume_after_abort(panda):
    """RD5: a swap goes through `.tmp-move-*`; a leftover from an abort between the phases is finished."""
    u, _ = panda
    root = u.storage.root
    extra = [{'id': '9900003', 'name': 'Tutorial', 'module': 'page', 'sectionid': '970001', 'uservisible': True}]
    state = State()
    p, _ = run(u, state, structure(names=('Tutorial', 'Label'), extra=extra))
    first = p.activities[9900001] / 'a.txt'
    first.write_text('erste')
    assert p.activities[9900001].name == '01 Tutorial' and p.activities[9900003].name == '03 Tutorial'
    s = structure_of({'course': {'id': '980011', 'sectionlist': ['970001'], 'editmode': False},
                      'section': [{'id': '970001', 'title': 'Abschnitt', 'visible': True,
                                   'cmlist': ['9900003', '9900002', '9900001']}],
                      'cm': [{'id': '9900001', 'name': 'Tutorial', 'module': 'assign', 'sectionid': '970001',
                              'uservisible': True},
                             {'id': '9900002', 'name': 'Label', 'module': 'label', 'sectionid': '970001',
                              'uservisible': True}, *extra]}, 980011)
    p2, _ = run(u, state, s)
    assert (p2.activities[9900001] / 'a.txt').read_text() == 'erste'
    assert p2.activities[9900001].name == '03 Tutorial' and p2.activities[9900003].name == '01 Tutorial'
    assert not list(p2.sections[970001].glob('.tmp-move-*'))
    # Abort between the phases: the activity lies under its temporary name, the manifest still names the old path.
    os.rename(p2.activities[9900001], p2.sections[970001] / '.tmp-move-m9900001')
    p3, _ = run(u, status.load(u.storage), s)
    assert (p3.activities[9900001] / 'a.txt').read_text() == 'erste'
    assert not list(p3.sections[970001].glob('.tmp-move-*'))


def test_foreign_entry_at_the_target_moves_nothing(panda):
    """RD5: a renamed element whose wish path holds something outside the manifest → path_invalid."""
    u, _ = panda
    root = u.storage.root
    state = State()
    p, _ = run(u, state, structure())
    (p.course / '01 Umbenannt').mkdir()
    (p.course / '01 Umbenannt' / 'fremd.txt').write_text('fremd')
    before = tree(root / 'data')
    with pytest.raises(PathInvalid):
        run(u, state, structure('Umbenannt'))
    assert tree(root / 'data') == before


def test_vanished_entry_keeps_its_name_and_folder(panda):
    """RD5: a new element with the name of a vanished manifest entry gets ` (2)`; a held folder is never adopted."""
    u, _ = panda
    root = u.storage.root
    state = State()
    p, _ = run(u, state, structure())
    (p.activities[9900001] / 'alt.txt').write_text('alt')
    s = structure(extra=[], names=('Aufgabe', 'Label'))
    s2 = structure_of({'course': {'id': '980011', 'sectionlist': ['970001'], 'editmode': False},
                       'section': [{'id': '970001', 'title': 'Abschnitt', 'visible': True,
                                    'cmlist': ['9900009', '9900002']}],
                       'cm': [{'id': '9900009', 'name': 'Aufgabe', 'module': 'page', 'sectionid': '970001',
                               'uservisible': True},
                              {'id': '9900002', 'name': 'Label', 'module': 'label', 'sectionid': '970001',
                               'uservisible': True}]}, 980011)
    del s
    p2, _ = run(u, state, s2, pages={})
    assert p2.activities[9900009].name == '01 Aufgabe (2)'
    assert (p.activities[9900001] / 'alt.txt').read_text() == 'alt'
    assert state.manifest['activities']['9900001']['path'] == p.activities[9900001].relative_to(root).as_posix()


def test_without_state_adopts_deterministic_tree(panda):
    """RD6: empty manifest, existing tree with the wish names → adopted, nothing moved; ID folders untouched."""
    u, _ = panda
    root = u.storage.root
    state = State()
    p, _ = run(u, state, structure())
    marker = p.activities[9900001] / 'eigen.txt'
    marker.write_text('x')
    inode = marker.stat().st_ino
    old = root / 'data' / SEM / 'Kurs__980011'
    old.mkdir()
    (root / 'state/state.json').unlink()
    state = State()
    p2, _ = run(u, state, structure())
    assert p2.activities[9900001] == p.activities[9900001] and marker.stat().st_ino == inode
    assert old.is_dir() and list(old.iterdir()) == []
    assert state.manifest['activities']['9900001']['path'] == p.activities[9900001].relative_to(root).as_posix()


def test_submission_folders(panda):
    """RD22: new assign without ID; existing folder in the manifest stays; same-named user folder adopted,
    same-named file → ` (2)`; second assignment of the same name → ` (2)`; old course folder keeps new ones."""
    u, _ = panda
    root = u.storage.root
    sub = root / 'submissions' / SEM
    (sub / 'Kurs').mkdir(parents=True)
    (sub / 'Kurs' / 'Aufgabe').mkdir()
    (sub / 'Kurs' / 'Aufgabe' / 'eigen.pdf').write_bytes(b'x')
    (sub / 'Kurs' / 'Blatt').write_bytes(b'Datei')
    extra = [{'id': '9900005', 'name': 'Blatt', 'module': 'assign', 'sectionid': '970001', 'uservisible': True},
             {'id': '9900006', 'name': 'Aufgabe', 'module': 'assign', 'sectionid': '970001', 'uservisible': True}]
    state = State()
    run(u, state, structure(extra=extra))
    m = state.manifest['submissions']
    assert m['9900001']['path'] == f'submissions/{SEM}/Kurs/Aufgabe'
    assert m['9900005']['path'] == f'submissions/{SEM}/Kurs/Blatt (2)'
    assert m['9900006']['path'] == f'submissions/{SEM}/Kurs/Aufgabe (2)'
    assert (sub / 'Kurs' / 'Aufgabe' / 'eigen.pdf').read_bytes() == b'x'
    assert state.manifest['submission_courses']['980011'] == f'submissions/{SEM}/Kurs'
    # an old course folder from the migration keeps receiving new activities
    state.manifest['submission_courses']['980011'] = f'submissions/{SEM}/Kurs__980011'
    (sub / 'Kurs__980011').mkdir()
    extra.append({'id': '9900007', 'name': 'Neu', 'module': 'assign', 'sectionid': '970001', 'uservisible': True})
    run(u, state, structure(extra=extra))
    assert m['9900007']['path'] == f'submissions/{SEM}/Kurs__980011/Neu'
    assert m['9900001']['path'] == f'submissions/{SEM}/Kurs/Aufgabe'
    # deleted by the user → created again in the same place
    (sub / 'Kurs' / 'Blatt (2)').rmdir()
    run(u, state, structure(extra=extra))
    assert (sub / 'Kurs' / 'Blatt (2)').is_dir()


def test_secret_in_names_and_texts_never_written(panda):
    """RD25: secret in an activity name, an announcement subject, grade feedback or a section text."""
    u, _ = panda
    root = u.storage.root
    secret = 'synthetisches-Geheimnis-' + 'a1b2c3d4e5'
    u.register.remember(secret)
    cases = [
        dict(s=structure(names=(f'Aufgabe {secret}', 'Label'))),
        dict(s=structure(), announcements=(Announcement(1, '2026-10-28', f'Betreff {secret}', '<p>x</p>', ()),)),
        dict(s=structure(), grades=(GradeRow('item-1', 'item', None, 1, 'Test', 'A', 9900001, {'grade': '1'},
                                             f'<p>{secret}</p>', False),)),
        dict(s=structure(), soup=BeautifulSoup(f'<li class="section" data-id="970001"><div class="summary">{secret}'
                                               '</div></li>', 'html.parser')),
        dict(s=structure(title=f'Abschnitt {secret}')),
    ]
    for case in cases:
        state = State()
        try:
            run(u, state, case.pop('s'), **case)
        except SecretInOutput:
            pass
        for path in root.rglob('*'):
            assert secret not in str(path)
            if path.is_file():
                assert secret.encode() not in path.read_bytes()


def test_path_limits_worst_case_and_shortening(panda):
    """RD28: long names are shortened with a hash; every level keeps at least 16 units; my-submission fits."""
    u, _ = panda
    root = u.storage.root
    long = 'Sehr langer Titel ' * 6
    course = CourseEntry(980011, 'L.999.00001', 'X' * 100, 0, True)
    extra = [{'id': '9900030', 'name': long, 'module': 'subsection', 'sectionid': '970001', 'uservisible': True,
              'hasdelegatedsection': True, 'delegatesectionid': '970002'},
             {'id': '9900031', 'name': long, 'module': 'assign', 'sectionid': '970002', 'uservisible': True}]
    s = structure(title=long, extra=extra, sections={'970002': long})
    state = State()
    p, _ = run(u, state, s, course=course, semester='unassigned')
    activity = p.activities[9900031]
    rel = activity.relative_to(root / 'data').as_posix()
    assert [units(x) for x in rel.split('/')] == [10, 64, 36, 16, 16]
    assert units(rel) + len('/my-submission') <= 160
    assert tree_problems(root / 'data') == []
    assert p.course.name.startswith('XXX') and '~' in p.course.name
    again, _ = run(u, status.load(u.storage), s, course=course, semester='unassigned')
    assert again.activities[9900031] == activity
    (activity / 'x.txt').write_text('x')
    # shorter parent names → the child gets its full name back (rename, nothing new)
    short = structure(title='Kurz', extra=extra, sections={'970002': 'Kurz'})
    p2, _ = run(u, status.load(u.storage), short, course=CourseEntry(980011, 'L.999.00001', 'K', 0, True),
                semester='unassigned')
    assert units(p2.activities[9900031].name) == 64 and (p2.activities[9900031] / 'x.txt').exists()


def test_course_names_counter_by_id_and_rename(panda):
    """RD29: two courses with the same name in one semester → ` (2)` by course ID; changed fullname → moved."""
    u, _ = panda
    root = u.storage.root
    a = CourseEntry(980011, 'L.079.05704.WS2627', 'L.079.05704 Real World Crypto Engineering(in English)', 0, True)
    b = CourseEntry(980012, 'L.079.05705.WS2627', 'L.079.05705 Real World Crypto Engineering', 0, True)
    for order in ([(b, SEM), (a, SEM)], [(a, SEM), (b, SEM)]):
        dirs = course_dirs(u.storage, State().manifest, order)
        assert dirs[980011].name == 'Real World Crypto Engineering'
        assert dirs[980012].name == 'Real World Crypto Engineering (2)'
    state = State()
    p, _ = run(u, state, structure(), course=a)
    (p.course / 'x.txt').write_text('x')
    renamed = CourseEntry(980011, a.shortname, 'L.079.05704 Applied Cryptography', 0, True)
    p2, _ = run(u, state, structure(), course=renamed)
    assert p2.course.name == 'Applied Cryptography' and (p2.course / 'x.txt').read_text() == 'x'
    assert not p.course.exists()


def test_dry_run_writes_nothing(panda):
    u, _ = panda
    u.dry_run = u.storage.dry_run = True
    run(u, State(), structure(), soup=BeautifulSoup('', 'html.parser'), pages={})
    assert not list((u.storage.root / 'data').iterdir())
    assert not list((u.storage.root / 'submissions').iterdir())
    assert u.storage.planned


def test_announcements_stem_file_and_attachment_folder(panda):
    """§5.2 (review M1): one stem per announcement for `.md` and attachment folder; a new title renames both."""
    u, _ = panda
    root = u.storage.root
    news = (Announcement(950001, '2026-10-28', 'Klausur: Termin?', '<p>Nachricht</p>', ()),)
    state = State()
    p, links = run(u, state, structure(), announcements=news)
    md = p.course / 'announcements' / '2026-10-28 Klausur - Termin.md'
    assert md.read_text().strip() and state.manifest['announcements']['950001']['path'] == md.relative_to(root).as_posix()
    (p.course / 'announcements' / '2026-10-28 Klausur - Termin').mkdir()
    news = (Announcement(950001, '2026-10-28', 'Klausur verschoben', '<p>Nachricht</p>', ()),)
    run(u, state, structure(), announcements=news)
    assert (p.course / 'announcements' / '2026-10-28 Klausur verschoben.md').is_file()
    assert (p.course / 'announcements' / '2026-10-28 Klausur verschoben').is_dir()
    assert not md.exists()
    long = tuple(Announcement(950010 + i, '2026-10-28', 'Gleicher langer Anfang ' * 5 + str(i), '<p>x</p>', ())
                 for i in range(2))
    p, _ = run(u, State(), structure(), announcements=long)
    stems = sorted(x.name for x in (p.course / 'announcements').glob('2026-10-28 Gleicher*.md'))
    assert len(stems) == 2 and stems[0] != stems[1] and all(units(x.removesuffix('.md')) <= 64 for x in stems)
