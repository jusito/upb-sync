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
from upb_sync.sources.panda.writing import course_dirs, paths_for, write_activity_texts, write_course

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


def run(u, state, s, *, course=COURSE, semester=SEM, pages=PAGES, grades=(), announcements=(), soup=SOUP, events=()):
    p = paths_for(u.storage, course, semester, s, state.manifest)
    links, texts = write_course(u, course, semester, s, p, soup, pages, grades, announcements, state)
    write_activity_texts(u, state, texts, events)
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
    course_text = (p.course / 'instructions.md').read_text()
    assert 'Abschnittstext' in course_text and 'Labeltext' in course_text
    assert not (p.sections[970001] / 'instructions.md').exists()
    assert (p.activities[9900001] / 'instructions.md').read_text().endswith('## Beschreibung\n\nAufgabentext\n')
    assert not any(n in {'kurs.json', 'aktivitaet.json', 'bewertung.json', 'anweisung.md', 'anweisungen.md'}
                   for n in (x.name for x in root.rglob('*')))
    m = state.manifest
    assert m['courses']['980011'] == {'path': f'data/{SEM}/Kurs', 'semester': SEM, 'shortname': COURSE.shortname,
                                      'fullname': COURSE.fullname,
                                      'url': 'https://panda.uni-paderborn.de/course/view.php?id=980011'}
    assert m['sections']['970001']['path'] == f'data/{SEM}/Kurs/01 Abschnitt'
    assert m['activities']['9900001']['module'] == 'assign' and '9900002' not in m['activities']
    assert 'submissions' not in m and not (root / 'submissions').exists()  # D154
    for kind in ('courses', 'sections', 'activities'):
        assert all((root / e['path']).is_dir() for e in m[kind].values())
    assert tree_problems(root / 'data') == []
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


# Plan readability §6 (RD16–RD19)

import json

from helpers.paths import FIXTURES
from upb_sync.sources.panda.grades import read_grade_rows


def test_empty_generated_file_is_removed_in_a_complete_run_only(panda):
    """RD16: an activity text that becomes empty disappears; feedback.md stays (D40)."""
    u, _ = panda
    state = State()
    p, _ = run(u, state, structure())
    text = p.activities[9900001] / 'instructions.md'
    feedback = p.activities[9900001] / 'feedback.md'
    feedback.write_text('Altes Feedback')
    assert text.is_file()
    run(u, state, structure(), pages={9900001: ActivityPage('<p> </p>', status={})},
        soup=BeautifulSoup('', 'html.parser'))
    assert not text.exists() and feedback.read_text() == 'Altes Feedback'
    assert not (p.course / 'instructions.md').exists()  # only the frame left: no course text


def test_vimp_instructions_without_completion_and_header_dates(panda, net):
    """RD17 with the fixture vimp.html: description kept, completion conditions and header dates gone."""
    from upb_sync.sources.panda.activities import read_activity
    from upb_sync.sources.panda.session import Session
    from upb_sync.sources.panda.structure import Activity
    from helpers.panda_routes import HOST
    u, r = panda
    html = (FIXTURES / 'panda/html/vimp.html').read_text()
    r.get('/mod/vimp/view.php', html)
    from upb_sync_core.net.context import Role
    net.context.assign_cm(9900031, 980011, 'vimp')
    net.context.set_role(980011, Role.STUDENT)
    page = read_activity(Session(u), Activity(9900031, 'Video 1', 'vimp', 970001, 1), 980011, u.storage.root / 'x')
    extra = [{'id': '9900031', 'name': 'Video 1', 'module': 'vimp', 'sectionid': '970001', 'uservisible': True}]
    p, _ = run(u, State(), structure(extra=extra), pages={9900031: page})
    text = (p.activities[9900031] / 'instructions.md').read_text()
    assert text.startswith('# Video 1\n\nVideo · [In PANDA öffnen](https://panda.uni-paderborn.de/mod/vimp/view.php?id=9900031)')
    assert 'Synthetische Videobeschreibung' in text and 'Abschlussbedingungen' not in text
    assert 'Geöffnet' not in text and HOST not in text.replace('https://panda.uni-paderborn.de', '')


def test_course_instructions_with_subsections_and_old_section_files_removed(panda):
    """RD18: kurs_unterabschnitte_rekonstruiert.html: texts in order, subsections ###; section files removed."""
    u, _ = panda
    raw = json.loads((FIXTURES / 'panda/ajax/state_unterabschnitte.json').read_text())
    s = structure_of(raw, 980011)
    soup = BeautifulSoup((FIXTURES / 'panda/html/kurs_unterabschnitte_rekonstruiert.html').read_text(), 'html.parser')
    state = State()
    p = paths_for(u.storage, COURSE, SEM, s, state.manifest)
    for dir in p.sections.values():
        dir.mkdir(parents=True, exist_ok=True)
        (dir / 'instructions.md').write_text('# Alt\n\nAltbestand')
    links, texts = write_course(u, COURSE, SEM, s, p, soup, {}, (), (), state)
    text = (p.course / 'instructions.md').read_text()
    titles = [t.title for t in s.topics if t.parents is None]
    assert text.startswith('# L.999.00001 Kurs(in English)\n\n[In PANDA öffnen](https://panda.uni-paderborn.de/course/view.php?id=980011)')
    assert [line[3:] for line in text.splitlines() if line.startswith('## ')] == titles
    subsections = [t.title for t in s.topics if t.parents is not None]
    assert subsections and all(f'### {t}' in text for t in subsections)
    assert not any((d / 'instructions.md').exists() for d in p.sections.values())


def _grade_run(u, state, html, course_page='<p></p>'):
    extra = [{'id': str(i), 'name': n, 'module': m, 'sectionid': '970001', 'uservisible': True}
             for i, n, m in ((9900010, 'Exercise 01', 'quiz'), (9900011, 'Exercise 02', 'quiz'),
                             (9900012, 'Abgabe 1', 'assign'))]
    s = structure(extra=extra)
    rows = read_grade_rows(BeautifulSoup(html, 'html.parser'), s.module)
    p, _ = run(u, state, s, grades=rows)
    return p, rows


def test_grades_md_and_keeping_rows_p13_no_longer_shows(panda):
    """RD19, RD20: every row in table order with kind; no menu text; rows P13 drops stay with value and feedback;
    "-" keeps the stored value; a new value replaces it; `cm-<cmid>` is merged into the row of its cmid."""
    u, _ = panda
    root = u.storage.root
    html = (FIXTURES / 'panda/html/grade_report.html').read_text()
    state = State()
    state.manifest['grade_items']['980011'] = {'cm-9900011': {'kind': 'item', 'position': 0, 'name': 'Exercise 02',
                                                              'cmid': 9900011, 'values': {'grade': '1,00', 'rank': '3'},
                                                              'feedback': 'Altes Feedback'}}
    p, rows = _grade_run(u, state, html)
    text = (p.course / 'grades.md').read_text()
    assert 'Aktionen' not in text and 'Bewertungsanalyse' not in text and '4242' not in (root / 'state/state.json').read_text()
    assert '| **CTFs** | Kategorie | | | |' in text
    # review F3: a cell P13 shows as ungraded reads "–", no "-" is stored (RD20)
    assert '| Exercises gesamt | Gesamtergebnis | – | 0–100 | – |' in text
    assert '| [Abgabe 1](https://panda.uni-paderborn.de/mod/assign/view.php?id=9900012) | Aufgabe | – | 0–20 | – |' in text
    assert '| [Exercise 01](https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900010) | Test | 8,50 | 0–10 | 85,00 % |' in text
    assert '## Feedback\n\n### CSR CTF\n\nGut gelöst, siehe Hinweise.' in text
    items = state.manifest['grade_items']['980011']
    assert 'cm-9900011' not in items and items['item-8007']['values']['rank'] == '3'
    assert items['item-8007']['values']['grade'] == '7,25' and items['item-8007']['feedback'] == 'Aufgabe 3 fehlt.'
    assert 'grade' not in items['item-8008']['values']  # "-" is ungraded: no grade stored
    assert not (p.activities[9900012] / 'instructions.md').exists()  # no grade, no page text: no content part
    assert '## Bewertung\n\n8,50 (Bereich 0–10, 85,00 %)' in (p.activities[9900010] / 'instructions.md').read_text()
    # Second run: P13 no longer shows a category, a manual and a computed aspect and an activity; one value is "-".
    soup = BeautifulSoup(html, 'html.parser')
    for key in ('cat_7003_4242', 'row_8002_4242', 'row_8005_4242', 'row_8006_4242'):
        soup.find(id=key).parent.decompose()
    soup.find(id='row_8007_4242').parent.select_one('.column-grade div div').string = '-'
    soup.find(id='row_8009_4242').parent.select_one('.column-grade').string = '20,00'
    _grade_run(u, state, str(soup))
    text = (p.course / 'grades.md').read_text()
    shown, hidden = text.split('## Nicht mehr in PANDA angezeigt')
    for name in ('**CTFs**', 'CSR CTF', 'Exercise Semester Average', 'Exercise 01'):
        assert name in hidden and name not in shown.split('## Feedback')[0]
    assert '| CSR CTF | Manueller Aspekt | 4,00 | 0–5 | 80,00 % |' in hidden and '### CSR CTF' in hidden
    assert '| [Exercise 02](https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900011) | Test | 7,25 |' in shown
    assert '| Kurs gesamt | Gesamtergebnis | 20,00 |' in shown
    # only categories → no file
    only = '<table class="user-grade"><tr><th class="column-itemname" id="cat_1_2">K</th></tr></table>'
    state.manifest['grade_items']['980011'] = {}
    _grade_run(u, state, only)
    assert not (p.course / 'grades.md').exists()


def test_course_page_text_is_not_repeated_in_another_rendering(panda):
    """Review F6 (D146): the course page text is only appended when it is not already in the page text,
    compared without whitespace and Markdown formatting."""
    u, _ = panda
    soup = BeautifulSoup('<li class="section" data-id="970001"><li id="module-9900001"><div class="activity-altcontent">'
                         '<p>Wichtig:  Abgabe bis<br>Freitag.</p></div></li></li>', 'html.parser')
    pages = {9900001: ActivityPage('<p><strong>Wichtig:</strong> Abgabe <em>bis</em> Freitag.</p><p>Details</p>',
                                   assignment_page=True)}
    p, _ = run(u, State(), structure(), pages=pages, soup=soup)
    text = (p.activities[9900001] / 'instructions.md').read_text()
    assert text.count('Freitag') == 1 and 'Details' in text
    other = BeautifulSoup('<li class="section" data-id="970001"><li id="module-9900001"><div class="activity-altcontent">'
                          '<p>Anderer Hinweis</p></div></li></li>', 'html.parser')
    p, _ = run(u, State(), structure(), pages=pages, soup=other)
    assert 'Anderer Hinweis' in (p.activities[9900001] / 'instructions.md').read_text()


@pytest.mark.parametrize("killed_after", ["phase1", "phase2"])
def test_hard_kill_after_a_move_recovers_the_carried_paths(panda, killed_after):
    """Review F7: the folder already moved, but state.json still names the old paths (no save after SIGKILL).
    The next run finds the folder (temporary name or wish path) and carries every path below it."""
    u, _ = panda
    root = u.storage.root
    state = State()
    p, _ = run(u, state, structure())
    file = p.activities[9900001] / 'geladen.pdf'
    file.write_bytes(b'Geladen')
    state.files.append(FileEntry('/pluginfile.php/960001/mod_assign/intro/0/geladen.pdf', None, 7, None,
                                 hashlib.sha256(b'Geladen').hexdigest(), file.relative_to(root).as_posix()))
    status.save(u.storage, state)
    renamed = CourseEntry(980011, COURSE.shortname, 'L.999.00001 Kurs neu', 0, True)
    wish = root / 'data' / SEM / 'Kurs neu'
    os.rename(p.course, wish.parent / '.tmp-move-c980011' if killed_after == 'phase1' else wish)
    p2, _ = run(u, status.load(u.storage), structure(), course=renamed)
    s = status.load(u.storage)
    assert p2.course == wish and (wish / '01 Abschnitt' / '01 Aufgabe' / 'geladen.pdf').read_bytes() == b'Geladen'
    assert s.files[0].local_path == (p2.activities[9900001] / 'geladen.pdf').relative_to(root).as_posix()
    assert s.manifest['activities']['9900001']['path'] == p2.activities[9900001].relative_to(root).as_posix()
    assert not list(wish.parent.glob('.tmp-move-*'))


def test_hard_kill_between_the_two_renames_of_a_swap(panda):
    """Review round 2, N1: A already sits at the old place of B, B still under its temporary name, state.json
    unchanged. The next run finishes the swap and carries both file paths; no path_invalid."""
    u, _ = panda
    root = u.storage.root
    extra = [{'id': '9900003', 'name': 'Tutorial', 'module': 'page', 'sectionid': '970001', 'uservisible': True}]
    state = State()
    p, _ = run(u, state, structure(names=('Tutorial', 'Label'), extra=extra))
    for cmid, text in ((9900001, b'erste'), (9900003, b'zweite')):
        file = p.activities[cmid] / 'a.pdf'
        file.write_bytes(text)
        state.files.append(FileEntry(f'/pluginfile.php/{cmid}/mod_page/content/0/a.pdf', None, len(text), None,
                                     hashlib.sha256(text).hexdigest(), file.relative_to(root).as_posix()))
    status.save(u.storage, state)
    section = p.sections[970001]
    # killed after phase 1 of both and the first rename of phase 2: A (9900001) took `03 Tutorial`
    os.rename(section / '01 Tutorial', section / '.tmp-move-m9900001')
    os.rename(section / '03 Tutorial', section / '.tmp-move-m9900003')
    os.rename(section / '.tmp-move-m9900001', section / '03 Tutorial')
    swapped = structure_of({'course': {'id': '980011', 'sectionlist': ['970001'], 'editmode': False},
                            'section': [{'id': '970001', 'title': 'Abschnitt', 'visible': True,
                                         'cmlist': ['9900003', '9900002', '9900001']}],
                            'cm': [{'id': '9900001', 'name': 'Tutorial', 'module': 'assign', 'sectionid': '970001',
                                    'uservisible': True},
                                   {'id': '9900002', 'name': 'Label', 'module': 'label', 'sectionid': '970001',
                                    'uservisible': True}, *extra]}, 980011)
    p2, _ = run(u, status.load(u.storage), swapped)
    assert (p2.activities[9900001] / 'a.pdf').read_bytes() == b'erste' and p2.activities[9900001].name == '03 Tutorial'
    assert (p2.activities[9900003] / 'a.pdf').read_bytes() == b'zweite' and p2.activities[9900003].name == '01 Tutorial'
    s = status.load(u.storage)
    assert {e.local_path for e in s.files} == {(p2.activities[c] / 'a.pdf').relative_to(root).as_posix()
                                               for c in (9900001, 9900003)}
    assert not list(section.glob('.tmp-move-*'))


def _two_sections(first, second):
    """Sections `01 Abschnitt` (970001) and `02 Zwei` (970002) with the given (cmid, name) lists in order."""
    cms = [{'id': str(i), 'name': n, 'module': 'page', 'sectionid': sid, 'uservisible': True}
           for sid, items in (('970001', first), ('970002', second)) for i, n in items]
    return structure_of({'course': {'id': '980011', 'sectionlist': ['970001', '970002'], 'editmode': False},
                         'section': [{'id': '970001', 'title': 'Abschnitt', 'visible': True,
                                      'cmlist': [str(i) for i, _ in first]},
                                     {'id': '970002', 'title': 'Zwei', 'visible': True,
                                      'cmlist': [str(i) for i, _ in second]}],
                         'cm': cms}, 980011)


@pytest.mark.parametrize("case", ["existing", "new", "control"])
def test_move_across_folders_frees_the_old_path_for_another_element(panda, case):
    """Review round 3, N2 (RD5, §5.4 step 4): X leaves its folder for a later one while Y takes X's old path."""
    u, _ = panda
    root = u.storage.root
    x, y = 9900001, 9900005
    if case == "existing":
        before, after = _two_sections([(x, 'Aufgabe')], [(y, 'Aufgabe')]), _two_sections([(y, 'Aufgabe')], [(x, 'Aufgabe')])
    elif case == "new":
        before, after = _two_sections([(x, 'Aufgabe')], []), _two_sections([(y, 'Aufgabe')], [(x, 'Aufgabe')])
    else:  # the reverse direction worked before
        before, after = _two_sections([], [(x, 'Aufgabe')]), _two_sections([(x, 'Aufgabe')], [(y, 'Aufgabe')])
    state = State()
    p, _ = run(u, state, before, pages={})
    for cmid, folder in p.activities.items():
        (folder / 'eigen.txt').write_text(str(cmid))
    for _ in range(2):  # the second run changes nothing
        p2, _ = run(u, status.load(u.storage), after, pages={})
    assert (p2.activities[x] / 'eigen.txt').read_text() == str(x)
    if case == "existing":
        assert (p2.activities[y] / 'eigen.txt').read_text() == str(y)
    else:
        assert p2.activities[y].is_dir()
    assert not list(root.rglob('.tmp-move-*'))
    m = status.load(u.storage).manifest['activities']
    assert m[str(x)]['path'] == p2.activities[x].relative_to(root).as_posix()


def test_hard_kill_after_a_cross_folder_pre_move(panda):
    """Review round 4, N3a: X lies under its own temporary name in its wish folder `02 Zwei`, the new Y already
    took X's old path, state.json still names X there. The next run finishes without path_invalid."""
    u, _ = panda
    root = u.storage.root
    x, y = 9900001, 9900005
    state = State()
    p, _ = run(u, state, _two_sections([(x, 'Aufgabe')], []), pages={})
    (p.activities[x] / 'eigen.txt').write_text('x')
    section = p.sections[970001]
    os.rename(section / '01 Aufgabe', p.sections[970002] / f'.tmp-move-m{x}')
    (section / '01 Aufgabe').mkdir()  # created for the new Y before the kill
    after = _two_sections([(y, 'Aufgabe')], [(x, 'Aufgabe')])
    p2, _ = run(u, status.load(u.storage), after, pages={})
    assert (p2.activities[x] / 'eigen.txt').read_text() == 'x' and p2.activities[y] == section / '01 Aufgabe'
    m = status.load(u.storage).manifest['activities']
    assert m[str(x)]['path'] == p2.activities[x].relative_to(root).as_posix()
    assert m[str(y)]['path'] == p2.activities[y].relative_to(root).as_posix()
    assert not list(root.rglob('.tmp-move-*'))


def test_pre_move_into_a_subsection_renamed_in_the_same_run(panda):
    """Review round 4, N3b: X leaves `01 Abschnitt` for a subsection that is renamed in the same run while a new Y
    takes X's old path; the subsection's own group still finds and renames it."""
    u, _ = panda
    root = u.storage.root
    x, y, sub = 9900001, 9900005, 9900030

    def shape(first, inner, title):
        cms = [{'id': str(i), 'name': n, 'module': 'page', 'sectionid': '970001', 'uservisible': True} for i, n in first]
        cms.append({'id': str(sub), 'name': title, 'module': 'subsection', 'sectionid': '970002', 'uservisible': True,
                    'hasdelegatedsection': True, 'delegatesectionid': '970003'})
        cms += [{'id': str(i), 'name': n, 'module': 'page', 'sectionid': '970003', 'uservisible': True} for i, n in inner]
        return structure_of({'course': {'id': '980011', 'sectionlist': ['970001', '970002', '970003'], 'editmode': False},
                             'section': [{'id': '970001', 'title': 'Abschnitt', 'visible': True,
                                          'cmlist': [str(i) for i, _ in first]},
                                         {'id': '970002', 'title': 'Zwei', 'visible': True, 'cmlist': [str(sub)]},
                                         {'id': '970003', 'title': title, 'visible': True,
                                          'cmlist': [str(i) for i, _ in inner]}],
                             'cm': cms}, 980011)

    state = State()
    p, _ = run(u, state, shape([(x, 'Aufgabe')], [], 'Unter'), pages={})
    (p.activities[x] / 'eigen.txt').write_text('x')
    p2, _ = run(u, status.load(u.storage), shape([(y, 'Aufgabe')], [(x, 'Aufgabe')], 'Neu'), pages={})
    assert p2.sections[970003].name == '01 Neu' and not (p.sections[970003]).exists()
    assert (p2.activities[x] / 'eigen.txt').read_text() == 'x' and p2.activities[x].parent == p2.sections[970003]
    assert p2.activities[y].is_dir() and not list(root.rglob('.tmp-move-*'))


# OC9, OC10 (plan operator-config §5; D174, D210, D216): folders whose elements number themselves get no `NN `.

def numbered_course(sections, labels=()):
    """`sections`: (section ID, title, parent section ID or None, [(cmid, name)]) in order; a subsection sits in its
    parent's list as a delegate activity 99<section ID>; `labels`: cmids of label activities."""
    cms, out = [], []
    for sid, title, parent, items in sections:
        ids = [str(i) for i, _ in items] + [f'99{c}' for c, _, p, _ in sections if p == sid]
        out.append({'id': str(sid), 'title': title, 'visible': True, 'cmlist': ids})
        cms += [{'id': str(i), 'name': n, 'module': 'label' if i in labels else 'page', 'sectionid': str(sid),
                 'uservisible': True} for i, n in items]
    for sid, title, parent, _ in sections:
        if parent is not None:
            cms.append({'id': f'99{sid}', 'name': title, 'module': 'subsection', 'sectionid': str(parent),
                        'uservisible': True, 'hasdelegatedsection': True, 'delegatesectionid': str(sid)})
    return structure_of({'course': {'id': '980011', 'sectionlist': [s['id'] for s in out if s['id']], 'editmode': False},
                         'section': out, 'cm': cms}, 980011)


def names_of(u, s, state=None):
    p = paths_for(u.storage, COURSE, SEM, s, (state or State()).manifest)
    return ({i: path.name for i, path in p.sections.items()}, {i: path.name for i, path in p.activities.items()})


B6 = [(1, 'General', None, []), (2, '03 TLS', None, [(11, '03 TLS'), (12, 'Exercise 04'), (13, 'Material Tutorial 04'),
                                                       (14, '03-TLS'), (15, '01_Certificates2'), (16, '01_Certificates2'),
                                                       (17, 'Tutorial 04'), (18, 'Tutorial 04')]),
      (3, '02 Certificates', None, []), (4, '01 Certificates', None, []), (5, '00 Intro & Intro Crypto', None, [])]


def test_real_world_crypto_engineering_sections_without_prefix_oc9(panda):
    u, _ = panda
    sections, activities = names_of(u, numbered_course(B6))
    assert [sections[i] for i in (1, 2, 3, 4, 5)] == ['General', '03 TLS', '02 Certificates', '01 Certificates',
                                                      '00 Intro & Intro Crypto']
    assert [activities[i] for i in range(11, 19)] == ['01 03 TLS', '02 Exercise 04', '03 Material Tutorial 04',
                                                      '04 03-TLS', '05 01_Certificates2', '06 01_Certificates2',
                                                      '07 Tutorial 04', '08 Tutorial 04']


@pytest.mark.parametrize('titles, expected', [
    (['00 Allgemein', '01 A', 'Zwei'], ['01 00 Allgemein', '02 01 A', '03 Zwei']),  # section 0 numbered counts
    (['00 Allgemein', '01 A', '02 B'], ['00 Allgemein', '01 A', '02 B']),
    (['General', '01 Intro'], ['01 General', '02 01 Intro']),  # only one counting element
    (['General', '01 Intro', '02 Basics'], ['General', '01 Intro', '02 Basics']),
    (['General', 'L1 Intro', 'L2 Basics', 'L3 Features'], ['General', 'L1 Intro', 'L2 Basics', 'L3 Features']),
    (['General', 'L1 Intro', 'Lecture 2'], ['01 General', '02 L1 Intro', '03 Lecture 2']),
    (['01 Intro', 'General', '02 Basics'], ['01 01 Intro', '02 General', '03 02 Basics']),  # only position 1
])
def test_group_rule_on_the_course_level_oc9(panda, titles, expected):
    u, _ = panda
    sections, _ = names_of(u, numbered_course([(i, t, None, []) for i, t in enumerate(titles, 1)]))
    assert [sections[i] for i in range(1, len(titles) + 1)] == expected


@pytest.mark.parametrize('items, expected', [
    ([(11, 'Allgemein'), (12, '01 A'), (13, '02 B')], ['01 Allgemein', '02 01 A', '03 02 B']),  # no exception here
    ([(11, '01 A'), (12, '02 B')], ['01 A', '02 B']),
    ([(11, '01 A')], ['01 01 A']),
    ([(11, '01 Slides'), (12, '01 Slides')], ['01 Slides', '01 Slides (2)']),
    ([(12, '01 slides'), (11, '01 Slides')], ['01 slides (2)', '01 Slides']),  # casefold, counter by ID
    ([(11, '01 Café'), (12, '01 Café')], ['01 Café', '01 Café (2)']),  # NFC
])
def test_group_rule_for_activities_oc9(panda, items, expected):
    u, _ = panda
    _, activities = names_of(u, numbered_course([(1, 'General', None, []), (2, 'Teil', None, items)]))
    assert [activities[i] for i, _ in items] == expected


def test_labels_do_not_count_and_subsections_form_their_own_group_oc9(panda):
    u, _ = panda
    s = numbered_course([(1, 'General', None, []), (2, 'Teil', None, [(11, '01 A'), (19, 'Hinweis'), (12, '02 B')]),
                         (3, 'L1 Intro', 2, []), (4, 'L2 Basics', 2, [])], labels=(19,))
    sections, activities = names_of(u, s)
    assert (activities[11], activities[12]) == ('01 A', '02 B') and 19 not in activities
    assert (sections[3], sections[4]) == ('L1 Intro', 'L2 Basics')
    s = numbered_course([(1, 'General', None, []), (2, 'Teil', None, [(11, 'A')]), (3, 'L1 Intro', 2, []),
                         (4, 'Basics', 2, [])])
    sections, activities = names_of(u, s)
    assert activities[11] == '01 A' and (sections[3], sections[4]) == ('02 L1 Intro', '03 Basics')


def test_name_held_by_a_foreign_manifest_entry_gets_the_next_counter_oc9(panda):
    u, _ = panda
    state = State()
    s = numbered_course([(1, 'General', None, []), (2, 'Teil', None, [(11, '01 A'), (12, '02 B')])])
    _, activities = names_of(u, s, state)
    parent = f'data/{SEM}/Kurs/02 Teil'
    state.manifest['activities']['9900077'] = {'course': 980011, 'section': 2, 'position': 9, 'name': 'Alt',
                                                'module': 'page', 'url': 'u', 'path': f'{parent}/01 A'}
    _, activities = names_of(u, s, state)
    assert (activities[11], activities[12]) == ('01 A (2)', '02 B')


def test_shortening_limit_unchanged_oc9(panda):
    u, _ = panda
    long = '01 ' + 'Sehr langer Titel ' * 6
    _, activities = names_of(u, numbered_course([(1, 'General', None, []),
                                                (2, 'Teil', None, [(11, long), (12, '02 ' + 'x' * 100)])]))
    assert units(activities[11]) == 64 and activities[11].startswith('01 Sehr') and '~' in activities[11]
    assert units(activities[12]) == 64


def _numbered_files(u, state, s):
    root = u.storage.root
    run(u, state, s, pages={})
    for key, entry in state.manifest['activities'].items():
        payload = f'Datei {key}'.encode()
        (root / entry['path'] / 'eigen.pdf').write_bytes(payload)
        state.files.append(FileEntry(f'/pluginfile.php/{key}/mod_page/content/0/eigen.pdf', None, len(payload), None,
                                     hashlib.sha256(payload).hexdigest(), f"{entry['path']}/eigen.pdf"))
    status.save(u.storage, state)


def test_switch_without_reload_and_back_oc10(panda):
    """Run 1 with prefix, run 2 all numbered → renamed, files and state follow; run 3 with a new element → back."""
    u, _ = panda
    root = u.storage.root
    state = State()
    first = numbered_course([(1, 'General', None, []), (2, 'Teil', None, [(11, '01 A'), (12, 'Zwei')])])
    _numbered_files(u, state, first)
    folder = root / state.manifest['activities']['11']['path']
    assert folder.name == '01 01 A'
    (folder / 'review-1.md').write_text('Review')
    (folder / 'review-1').mkdir()
    (folder / 'my-submission').mkdir()
    state.manifest['reviews']['990001'] = {'course': 980011, 'cmid': 11, 'number': 1,
                                           'path': f"{state.manifest['activities']['11']['path']}/review-1.md"}
    state.encoding_jobs['a' * 16] = {
        'inputs': ['a' * 16], 'source_content_sha256': '1' * 64, 'source_path': 'vimp/m106',
        'version': {'etag': None, 'size': 1, 'last_modified': None}, 'source_identity': None, 'tracks': [],
        'audio': None, 'duration': None, 'course': 980011, 'cmid': 11, 'since': '2026-11-03T09:00:00.000000Z',
        'copies': [{'target': f"{state.manifest['activities']['11']['path']}/v.mp4", 'course': 980011, 'cmid': 11}]}
    status.save(u.storage, state)
    second = numbered_course([(1, 'General', None, []), (2, 'Teil', None, [(11, '01 A'), (12, '02 Zwei')])])
    run(u, state, second, pages={})
    state = status.load(u.storage)
    a = state.manifest['activities']['11']['path']
    assert a.endswith('/02 Teil/01 A') and state.manifest['activities']['12']['path'].endswith('/02 Teil/02 Zwei')
    assert (root / a / 'eigen.pdf').read_bytes() == b'Datei 11' and (root / a / 'review-1').is_dir()
    assert (root / a / 'my-submission').is_dir() and (root / a / 'review-1.md').read_text() == 'Review'
    assert sorted(f.local_path for f in state.files) == sorted(
        f"{state.manifest['activities'][k]['path']}/eigen.pdf" for k in ('11', '12'))
    assert state.manifest['reviews']['990001']['path'] == f'{a}/review-1.md'
    assert state.encoding_jobs['a' * 16]['copies'][0]['target'] == f'{a}/v.mp4'
    third = numbered_course([(1, 'General', None, []), (2, 'Teil', None, [(11, '01 A'), (12, '02 Zwei'),
                                                                          (13, 'Neu')])])
    run(u, state, third, pages={})
    state = status.load(u.storage)
    assert state.manifest['activities']['11']['path'].endswith('/02 Teil/01 01 A')
    assert (root / state.manifest['activities']['11']['path'] / 'eigen.pdf').read_bytes() == b'Datei 11'
    assert not list(root.rglob('.tmp-move-*'))


def test_chain_swap_into_a_name_held_before_oc10(panda):
    """Y is now called `02 Intro`; X held that name (with prefix) before and moves on."""
    u, _ = panda
    root = u.storage.root
    state = State()
    X, Y = 11, 12
    _numbered_files(u, state, numbered_course([(1, 'General', None, []),
                                               (2, 'Teil', None, [(Y, 'Vorwort'), (X, 'Intro')])]))
    assert state.manifest['activities'][str(X)]['path'].endswith('/02 Teil/02 Intro')
    run(u, state, numbered_course([(1, 'General', None, []), (2, 'Teil', None, [(Y, '02 Intro'), (X, '01 Start')])]),
        pages={})
    state = status.load(u.storage)
    assert state.manifest['activities'][str(Y)]['path'].endswith('/02 Teil/02 Intro')
    assert state.manifest['activities'][str(X)]['path'].endswith('/02 Teil/01 Start')
    for key in (X, Y):
        assert (root / state.manifest['activities'][str(key)]['path'] / 'eigen.pdf').read_bytes() == f'Datei {key}'.encode()
    assert not list(root.rglob('.tmp-move-*'))


# OC17, OC18 (plan operator-config §5a; D217): a `resource` with one file and without instructions is a file.

from pathlib import Path  # noqa: E402

from upb_sync.media.job import Kind, MediaLink  # noqa: E402
from upb_sync.sources.panda.writing import single_files  # noqa: E402

PF = 'https://panda.uni-paderborn.de/pluginfile.php/960013/mod_resource/content/1'


def flat_structure(*items):
    """`items`: (cmid, name, module) in one section `Teil` after `General`."""
    return numbered_course([(1, 'General', None, []), (2, 'Teil', None, [(c, n) for c, n, _ in items])]) \
        if all(m == 'page' for *_, m in items) else _modules(items)


def _modules(items):
    out = [{'id': '1', 'title': 'General', 'visible': True, 'cmlist': []},
           {'id': '2', 'title': 'Teil', 'visible': True, 'cmlist': [str(c) for c, _, _ in items]}]
    cms = [{'id': str(c), 'name': n, 'module': m, 'sectionid': '2', 'uservisible': True} for c, n, m in items]
    return structure_of({'course': {'id': '980011', 'sectionlist': ['1', '2'], 'editmode': False},
                         'section': out, 'cm': cms}, 980011)


def link(cmid, name='folie.pdf', kind=Kind.FILE, url=None):
    return MediaLink(kind, url or f'{PF}/{name}', 980011, Path('/x'), cmid)


class _Event:
    def __init__(self, activity):
        self.activity = activity


def decide(items, pages, *, texts=None, links=None, events=(), graded=frozenset(), skipped=frozenset()):
    return single_files(flat_structure(*items), pages, links or {}, texts or {}, events, graded, skipped)


def test_resource_with_one_file_is_flat_oc17():
    one = ActivityPage('', (link(11),))
    assert decide([(11, 'Folie', 'resource')], {11: one}) == {11: one.links[0]}
    html = ActivityPage('<a href="x">Folie</a>', (link(11, 'a.pdf'),))  # HTML page with one pluginfile link
    assert decide([(11, 'Folie', 'resource')], {11: html}) == {11: html.links[0]}
    video = ActivityPage('', (link(11, 'v.mp4', Kind.VIDEO),))
    assert decide([(11, 'Folie', 'resource')], {11: video}) == {11: video.links[0]}


@pytest.mark.parametrize('case', ['course text', 'event', 'graded', 'two links', 'page and course text image',
                                  'youtube', 'vimp', 'no link', 'not read', 'skipped', 'same url twice'])
def test_resource_stays_a_folder_oc17(case):
    one = ActivityPage('', (link(11),))
    pages, kw = {11: one}, {}
    if case == 'course text':
        kw['texts'] = {11: 'Bitte bis Freitag lesen.'}
    elif case == 'event':
        kw['events'] = (_Event(11),)
    elif case == 'graded':
        kw['graded'] = frozenset({11})
    elif case == 'two links':
        pages = {11: ActivityPage('', (link(11), link(11, 'b.pdf')))}
    elif case == 'page and course text image':
        kw['links'] = {11: (link(11, 'bild.png'),)}
    elif case == 'youtube':
        pages = {11: ActivityPage('', (link(11, kind=Kind.YOUTUBE, url='https://www.youtube.com/watch?v=abcdefghijk'),))}
    elif case == 'vimp':
        pages = {11: ActivityPage('', (link(11, kind=Kind.VIMP, url='https://videos.uni-paderborn.de/media/embed'),))}
    elif case == 'no link':
        pages = {11: ActivityPage('<p>Text</p>', ())}
    elif case == 'not read':
        pages = {}
    elif case == 'skipped':
        kw['skipped'] = frozenset({11})
    if case == 'same url twice':  # page and course text with the same URL count once, but the text is instructions
        kw['links'], kw['texts'] = {11: (link(11),)}, {11: '[Folie](x)'}
    assert decide([(11, 'Folie', 'resource')], pages, **kw) == {}, case


def test_course_text_with_the_same_url_counts_once_oc17():
    one = ActivityPage('', (link(11),))
    assert decide([(11, 'Folie', 'resource')], {11: one}, links={11: (link(11),)}, texts={11: ''}) == {11: one.links[0]}


@pytest.mark.parametrize('module', ['folder', 'vimp', 'url', 'page', 'assign'])
def test_other_modules_stay_folders_oc17(module):
    assert decide([(11, 'Folie', module)], {11: ActivityPage('', (link(11),))}) == {}


def flat_names(u, items, flat, state=None):
    p = paths_for(u.storage, COURSE, SEM, flat_structure(*items), (state or State()).manifest, flat=flat)
    return {i: path.relative_to(p.sections[2]).as_posix() for i, path in p.activities.items()}, p


def test_flat_name_from_the_activity_oc18(panda):
    u, _ = panda
    names, p = flat_names(u, [(11, 'Lecture 1 - Introduction', 'resource'), (12, 'Slides', 'resource'),
                              (13, 'Ohne', 'resource'), (14, 'Ordner', 'folder')], {11: '.pdf', 12: '.pdf', 13: ''})
    assert names == {11: '01 Lecture 1 - Introduction.pdf', 12: '02 Slides.pdf', 13: '03 Ohne', 14: '04 Ordner'}
    assert set(p.files) == {11, 12, 13}


def test_flat_files_count_in_the_group_rule_oc18(panda):
    u, _ = panda
    names, _ = flat_names(u, [(11, 'L1 Intro', 'resource'), (12, 'L2 Basics', 'folder')], {11: '.pdf'})
    assert names == {11: 'L1 Intro.pdf', 12: 'L2 Basics'}


def test_flat_name_uniqueness_oc18(panda):
    u, _ = panda
    names, _ = flat_names(u, [(12, 'L1 Slides', 'resource'), (11, 'L1 Slides', 'resource')], {11: '.pdf', 12: '.pdf'})
    assert names == {11: 'L1 Slides.pdf', 12: 'L1 Slides (2).pdf'}
    names, _ = flat_names(u, [(11, '03 TLS', 'folder'), (12, '03 TLS', 'resource')], {12: '.pdf'})
    assert names == {11: '03 TLS', 12: '03 TLS.pdf'}  # a folder and a file of the same stem do not collide
    names, _ = flat_names(u, [(11, 'L1 A', 'resource'), (12, 'L1 a', 'resource')], {11: '.PDF', 12: '.pdf'})
    assert names == {11: 'L1 A.PDF', 12: 'L1 a (2).pdf'}  # casefold
    names, _ = flat_names(u, [(11, 'instructions', 'resource')], {11: '.md'})
    assert names[11] != 'instructions.md'


def test_flat_name_is_shortened_to_the_file_limit_oc18(panda):
    u, _ = panda
    long = 'Sehr langer Titel einer Vorlesungsfolie ' * 8
    names, p = flat_names(u, [(11, long, 'resource')], {11: '.pdf'})
    rel = p.activities[11].relative_to(u.storage.root / 'data').as_posix()
    assert units(rel) <= 200 and names[11].endswith('.pdf') and '~' in names[11]
    assert units(p.activities[11].name) == units(names[11])


def test_two_grade_items_of_one_workshop_are_both_stored_and_shown_field_fixes_2(panda):
    """Plan field-fixes-2 §3: both P13 rows of a workshop stay in `grade_items` under their item IDs; the activity
    `instructions.md` names every graded item, not one of them."""
    u, _ = panda
    html = ('<table class="user-grade">' + ''.join(
        f'<tr><th class="column-itemname" id="row_{item}_77"><span class="text-uppercase">Gegenseitige Beurteilung'
        f'</span><a href="https://panda.uni-paderborn.de/mod/workshop/view.php?id=9900020"><span class="rowtitle">'
        f'Final Paper ({kind})</span></a></th><td class="column-grade">{value}</td><td class="column-range">0–{top}</td>'
        f'</tr>' for item, kind, value, top in ((8101, 'Einreichung', '40,00', 80), (8102, 'Beurteilung', '15,00', 20)))
        + '</table>')
    s = structure(extra=[{'id': '9900020', 'name': 'Final Paper', 'module': 'workshop', 'sectionid': '970001',
                          'uservisible': True}])
    state = State()
    p, _ = run(u, state, s, grades=read_grade_rows(BeautifulSoup(html, 'html.parser'), s.module))
    items = state.manifest['grade_items']['980011']
    assert {k: (v['cmid'], v['values']['grade']) for k, v in items.items()} == {
        'item-8101': (9900020, '40,00'), 'item-8102': (9900020, '15,00')}
    text = (p.activities[9900020] / 'instructions.md').read_text()
    assert ('## Bewertung\n\n- Final Paper (Einreichung): 40,00 (Bereich 0–80)\n'
            '- Final Paper (Beurteilung): 15,00 (Bereich 0–20)\n') in text
