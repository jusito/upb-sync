"""Hard kill at every point of the folder placement (code review round 5, N5; plan readability §5.4, RD5).

Each scenario moves activities between and inside folders. For every rename, every state save and the removal of
the placement journal in the second run, a hard kill is simulated there: the run stops, and no later state save happens (`finally` included). The
sync then runs twice more. The end must equal the run without a kill: no exception, no `path_invalid`, every
activity folder with its own files where the run without a kill put it, every file entry pointing at its file,
no file lost, no `.tmp-move-*` and no placement journal left.
"""

import hashlib
from dataclasses import replace

import pytest
from bs4 import BeautifulSoup

from upb_sync_core.storage import state as status_module
from upb_sync_core.storage.state import FileEntry, State
from upb_sync_core.storage.storage import Storage
from upb_sync.sources.panda.course_list import CourseEntry
from upb_sync.sources.panda.structure import structure_of
from upb_sync.sources.panda.writing import paths_for, recover_placement, write_activity_texts, write_course

COURSE = CourseEntry(980011, 'L.999.00001.WS2627', 'Kurs', 0, True)
SEM = 'WS2026-27'


class Kill(BaseException):
    """A hard kill: nothing after it runs, not even a `finally` save."""


def course(sections):
    """`sections`: (section ID, title, parent section ID or None, [(cmid, name)]) in order; a subsection sits in its
    parent's list as a delegate activity 99<section ID>."""
    cms, out = [], []
    for sid, title, parent, items in sections:
        ids = [str(i) for i, _ in items]
        ids += [f'99{c}' for c, _, p, _ in sections if p == sid]
        out.append({'id': str(sid), 'title': title, 'visible': True, 'cmlist': ids})
        cms += [{'id': str(i), 'name': n, 'module': 'page', 'sectionid': str(sid), 'uservisible': True}
                for i, n in items]
    for sid, title, parent, _ in sections:
        if parent is not None:
            cms.append({'id': f'99{sid}', 'name': title, 'module': 'subsection', 'sectionid': str(parent),
                        'uservisible': True, 'hasdelegatedsection': True, 'delegatesectionid': str(sid)})
    return structure_of({'course': {'id': '980011', 'sectionlist': [s['id'] for s in out], 'editmode': False},
                         'section': out, 'cm': cms}, 980011)


X, Y, Z = 9900001, 9900005, 9900007
A = 'Aufgabe'
SCENARIOS = {
    'swap in one folder': (course([(1, 'Eins', None, [(X, A), (Y, A)])]), course([(1, 'Eins', None, [(Y, A), (X, A)])])),
    'swap across folders': (course([(1, 'Eins', None, [(X, A)]), (2, 'Zwei', None, [(Y, A)])]),
                            course([(1, 'Eins', None, [(Y, A)]), (2, 'Zwei', None, [(X, A)])])),
    'cycle of three': (course([(1, 'Eins', None, [(X, A)]), (2, 'Zwei', None, [(Y, A)]), (3, 'Drei', None, [(Z, A)])]),
                       course([(1, 'Eins', None, [(Z, A)]), (2, 'Zwei', None, [(X, A)]), (3, 'Drei', None, [(Y, A)])])),
    'chain of three forward': (
        course([(1, 'Eins', None, [(X, A)]), (2, 'Zwei', None, [(Y, A)]), (3, 'Drei', None, [(Z, A)])]),
        course([(1, 'Eins', None, []), (2, 'Zwei', None, [(X, A)]), (3, 'Drei', None, [(Y, A), (Z, A)])])),
    'chain of three backward': (
        course([(1, 'Eins', None, [(X, A)]), (2, 'Zwei', None, [(Y, A)]), (3, 'Drei', None, [(Z, A)])]),
        course([(1, 'Eins', None, [(Y, A), (X, A)]), (2, 'Zwei', None, [(Z, A)]), (3, 'Drei', None, [])])),
    'new element takes an old path': (course([(1, 'Eins', None, [(X, A)]), (2, 'Zwei', None, [])]),
                                      course([(1, 'Eins', None, [(Y, A)]), (2, 'Zwei', None, [(X, A)])])),
    'pre-move into a renamed subsection': (
        course([(1, 'Eins', None, [(X, A)]), (2, 'Zwei', None, []), (3, 'Unter', 2, [])]),
        course([(1, 'Eins', None, [(Y, A)]), (2, 'Zwei', None, []), (3, 'Neu', 2, [(X, A)])])),
}


def sync(u, s):
    """One sync of the course as PandaSource runs it: recovery, paths, writing, activity texts, state save."""
    state = status_module.load(u.storage)
    recover_placement(u.storage, state)
    p = paths_for(u.storage, COURSE, SEM, s, state.manifest)
    _, texts = write_course(u, COURSE, SEM, s, p, BeautifulSoup('', 'html.parser'), {}, (), (), state)
    write_activity_texts(u, state, texts, ())
    status_module.save(u.storage, state)


def prepare(u, before):
    sync(u, before)
    state = status_module.load(u.storage)
    root = u.storage.root
    for key, entry in state.manifest['activities'].items():
        payload = key.encode()
        (root / entry['path'] / 'eigen.pdf').write_bytes(payload)
        state.files.append(FileEntry(f'/pluginfile.php/{key}/mod_page/content/0/eigen.pdf', None, len(payload), None,
                                     hashlib.sha256(payload).hexdigest(), f"{entry['path']}/eigen.pdf"))
    status_module.save(u.storage, state)


def picture(u):
    """Activity → (folder, own file content); file entries with their content; leftovers."""
    root = u.storage.root
    state = status_module.load(u.storage)
    folders = {k: (e['path'], (root / e['path'] / 'eigen.pdf').read_bytes() if (root / e['path'] / 'eigen.pdf').exists()
                   else None) for k, e in state.manifest['activities'].items()}
    entries = sorted((e.local_path, (root / e.local_path).read_bytes()) for e in state.files)
    files = sorted(p.relative_to(root).as_posix() for p in (root / 'data').rglob('eigen.pdf'))
    leftovers = [p.name for p in root.rglob('.tmp-move-*')] + [p.name for p in (root / 'state').glob('placement*')]
    return folders, entries, files, leftovers


def events(monkeypatch, u, kill_at):
    """Counts renames, state saves and the removal of the placement journal; with `kill_at`, kills after that
    rename, before that save or before that removal."""
    seen, killed = [], []
    move, save = u.storage.move, status_module.save

    def counted_move(source, destination):
        move(source, destination)
        seen.append('move')
        if len(seen) == kill_at:
            killed.append(True)
            raise Kill

    def counted_save(storage, state):
        if killed:
            return  # dead process: no save after the kill
        seen.append('save')
        if len(seen) == kill_at:
            killed.append(True)
            raise Kill
        save(storage, state)

    delete_state = u.storage.delete_state

    def counted_delete_state(path):
        if killed:
            return
        if path.name == 'placement.json':  # after the state save, before the journal goes
            seen.append('journal')
            if len(seen) == kill_at:
                killed.append(True)
                raise Kill
        delete_state(path)

    def dead(function):
        def call(*args, **kwargs):
            if not killed:
                return function(*args, **kwargs)
        return call

    monkeypatch.setattr(u.storage, 'move', counted_move)
    monkeypatch.setattr(status_module, 'save', counted_save)
    for name in ('write', 'write_json', 'delete', 'create_folder'):  # a dead process writes nothing
        monkeypatch.setattr(u.storage, name, dead(getattr(u.storage, name)))
    monkeypatch.setattr(u.storage, 'delete_state', counted_delete_state)
    return seen


def root_for(u, path):
    for name in ('data', 'state'):
        (path / name).mkdir(parents=True)
    return replace(u, storage=Storage(path, u.register, u.log))


@pytest.mark.parametrize('scenario', list(SCENARIOS))
def test_hard_kill_at_every_placement_point_ends_like_no_kill(panda, monkeypatch, tmp_path, scenario):
    u, _ = panda
    before, after = SCENARIOS[scenario]
    clean = root_for(u, tmp_path / 'clean')
    prepare(clean, before)
    with monkeypatch.context() as m:
        points = events(m, clean, None)
        sync(clean, after)
    expected = picture(clean)
    assert not expected[3] and all(content == key.encode() for key, (_, content) in expected[0].items() if content)
    failures = []
    for k in range(1, len(points) + 1):
        v = root_for(u, tmp_path / f'k{k}')
        prepare(v, before)
        with monkeypatch.context() as m:
            events(m, v, k)
            try:
                sync(v, after)
            except Kill:
                pass
        try:
            sync(v, after)
            sync(v, after)
        except Exception as exc:  # noqa: BLE001 - every escaping exception is a finding
            failures.append((k, points[k - 1], type(exc).__name__))
            continue
        got = picture(v)
        if got != expected:
            failures.append((k, points[k - 1], 'layout'))
    assert not failures, (scenario, len(points), failures)


def prepare_with_reviews(u, before):
    """`prepare`, and per activity a `review-1.md` with a manifest entry and `review-1/bild.png` with a state entry
    (plan user-decisions §5.3, UD8)."""
    prepare(u, before)
    state = status_module.load(u.storage)
    root = u.storage.root
    for n, (key, entry) in enumerate(sorted(state.manifest['activities'].items()), 1):
        folder = root / entry['path']
        (folder / 'review-1.md').write_bytes(f'Review {key}'.encode())
        (folder / 'review-1').mkdir()
        payload = f'Bild {key}'.encode()
        (folder / 'review-1' / 'bild.png').write_bytes(payload)
        state.manifest['reviews'][str(990000 + n)] = {'course': COURSE.id, 'cmid': int(key), 'number': 1,
                                                       'path': f"{entry['path']}/review-1.md"}
        state.files.append(FileEntry(f'/pluginfile.php/9/question/questiontext/1/1/{key}/bild.png', None,
                                     len(payload), None, hashlib.sha256(payload).hexdigest(),
                                     f"{entry['path']}/review-1/bild.png"))
    status_module.save(u.storage, state)


def review_picture(u):
    """Each review entry → (its path, the bytes there, the bytes of review-1/bild.png beside it)."""
    root = u.storage.root
    state = status_module.load(u.storage)
    reviews = {}
    for key, entry in state.manifest['reviews'].items():
        md = root / entry['path']
        image = md.parent / 'review-1' / 'bild.png'
        reviews[key] = (entry['path'], md.read_bytes() if md.exists() else None,
                        image.read_bytes() if image.exists() else None)
    return reviews


@pytest.mark.parametrize('scenario', list(SCENARIOS))
def test_reviews_and_their_files_move_with_the_activity_at_every_kill_point(panda, monkeypatch, tmp_path, scenario):
    """UD8: `review-<k>.md` and `review-<k>/` move with their activity folder; manifest reviews and state files follow;
    a kill at every point of the move ends, after two runs, like the run without a kill."""
    u, _ = panda
    before, after = SCENARIOS[scenario]
    clean = root_for(u, tmp_path / 'clean')
    prepare_with_reviews(clean, before)
    with monkeypatch.context() as m:
        points = events(m, clean, None)
        sync(clean, after)
    expected = (picture(clean), review_picture(clean))
    manifest = status_module.load(clean.storage).manifest
    for key, (path, md, image) in expected[1].items():
        cmid = manifest['reviews'][key]['cmid']
        assert path == manifest['activities'][str(cmid)]['path'] + '/review-1.md'
        assert md == f'Review {cmid}'.encode() and image == f'Bild {cmid}'.encode(), key
    failures = []
    for k in range(1, len(points) + 1):
        v = root_for(u, tmp_path / f'k{k}')
        prepare_with_reviews(v, before)
        with monkeypatch.context() as m:
            events(m, v, k)
            try:
                sync(v, after)
            except Kill:
                pass
        try:
            sync(v, after)
            sync(v, after)
        except Exception as exc:  # noqa: BLE001 - every escaping exception is a finding
            failures.append((k, points[k - 1], type(exc).__name__))
            continue
        if (picture(v), review_picture(v)) != expected:
            failures.append((k, points[k - 1], 'layout'))
    assert not failures, (scenario, len(points), failures)


# OC11 (plan operator-config §5, §7): switching the `NN ` prefix of a group, with a kill at every mutating file
# operation of the storage layer (helpers.kills: every rename, every state save, writing and removing the
# placement journal, every folder creation and deletion); two runs later the end equals the run without a kill.

from helpers.kills import Injector, Killed, injected, snapshot  # noqa: E402

NUMBERING = {
    'prefix to own numbering': (course([(1, 'General', None, []), (2, 'Teil', None, [(X, '01 A'), (Y, 'Zwei')])]),
                                course([(1, 'General', None, []), (2, 'Teil', None, [(X, '01 A'), (Y, '02 Zwei')])])),
    'own numbering to prefix': (course([(1, 'General', None, []), (2, 'Teil', None, [(X, '01 A'), (Y, '02 Zwei')])]),
                                course([(1, 'General', None, []), (2, 'Teil', None, [(X, '01 A'), (Y, '02 Zwei'),
                                                                                     (Z, 'Neu')])])),
    'chain swap': (course([(1, 'General', None, []), (2, 'Teil', None, [(Y, 'Vorwort'), (X, 'Intro')])]),
                   course([(1, 'General', None, []), (2, 'Teil', None, [(Y, '02 Intro'), (X, '01 Start')])])),
    'subsection group': (course([(1, 'General', None, []), (2, 'Teil', None, []), (3, 'L1 Intro', 2, [(X, A)]),
                                 (4, 'Basics', 2, [(Y, A)])]),
                         course([(1, 'General', None, []), (2, 'Teil', None, []), (3, 'L1 Intro', 2, [(X, A)]),
                                 (4, 'L2 Basics', 2, [(Y, A)])])),
    'sections of the course': (course([(1, 'General', None, []), (2, 'Eins', None, [(X, A)]), (3, '02 Zwei', None, [(Y, A)])]),
                               course([(1, 'General', None, []), (2, '01 Eins', None, [(X, A)]),
                                       (3, '02 Zwei', None, [(Y, A)])])),
}


def sync_cleaning(u, s):
    """`sync` with the start of a CLI run: journaled temp leftovers of a kill go first (D159 (7))."""
    u.storage.remove_temp_leftovers()
    sync(u, s)


def full_picture(u):
    root = u.storage.root
    state = status_module.load(u.storage)
    # A killed state save leaves `state/.tmp-<8 hex>` (only data/ is journaled, D159 (7)); it is no part of the layout.
    leftovers = [p.relative_to(root).as_posix() for p in root.rglob('*')
                 if (p.name.startswith('.tmp-') and p.parent != root / 'state') or p.name == 'placement.json'
                 or (p.parent.name == 'temp-journal' and p.is_file())]
    files = sorted((f.source_path, f.local_path, f.sha256) for f in state.files)
    return snapshot(root, 'data'), state.manifest, files, state.parts, state.encoding_jobs, leftovers


def kill_matrix(u, tmp_path, monkeypatch, prepare_root, run_after, picture_of=full_picture):
    """The run `run_after` once without a kill, then once per kill point and two runs after it."""
    clean = root_for(u, tmp_path / 'clean')
    prepare_root(clean)
    counter = Injector()
    with injected(monkeypatch, counter):
        run_after(clean)
    expected = picture_of(clean)
    assert not expected[-1], expected[-1]
    failures = []
    for k in range(1, counter.count + 1):
        v = root_for(u, tmp_path / f'k{k}')
        prepare_root(v)
        with injected(monkeypatch, Injector(at=k)):
            try:
                run_after(v)
            except Killed:
                pass
        try:
            run_after(v)
            run_after(v)
        except Exception as exc:  # noqa: BLE001 - every escaping exception is a finding
            failures.append((k, counter.kinds[k - 1], type(exc).__name__))
            continue
        got = picture_of(v)
        if got != expected:
            failures.append((k, counter.kinds[k - 1], 'layout', _difference(got, expected)))
    return counter.kinds, failures


def _difference(got, expected):
    """A short description of the first differing part of two pictures, for the failure message."""
    for i, (a, b) in enumerate(zip(got, expected)):
        if a != b:
            if isinstance(a, dict) and isinstance(b, dict):
                keys = sorted(set(a) ^ set(b)) or sorted(k for k in a if a[k] != b[k])
                return i, keys[:4]
            return i, str(a)[:200], str(b)[:200]
    return None


@pytest.mark.parametrize('scenario', list(NUMBERING))
def test_kill_while_the_prefix_switches_oc11(panda, monkeypatch, tmp_path, scenario):
    u, _ = panda
    before, after = NUMBERING[scenario]
    kinds, failures = kill_matrix(u, tmp_path, monkeypatch, lambda v: prepare_with_reviews(v, before),
                                  lambda v: sync_cleaning(v, after))
    assert 'rename' in kinds and failures == [], (scenario, len(kinds), failures)


# OC20, OC23, OC24 (plan operator-config §5a.4; D217): folding and unfolding single-file activities in whole runs
# with real downloads; a kill at every mutating file operation of the storage layer, including the journal, every
# move, the temporary folder, every state save, the removal of `instructions.md` and of the old folder, and the
# `_follow` of the media processing. Two runs later the end equals the run without a kill: no `.tmp-move-*`, no
# journal, no orphaned folder, no file lost, no new download, no `path_invalid`.

import shutil  # noqa: E402
from pathlib import Path  # noqa: E402

from helpers.media_course import MediaCourse, source  # noqa: E402
from helpers.portable import units  # noqa: E402
from upb_sync_core.run import AreaStatus  # noqa: E402

PANDA = 'https://panda.uni-paderborn.de'


def _complete(result):
    """Every area complete but the encoding report (open jobs wait for the encoding service)."""
    bad = [(a.name, a.error) for a in result if a.status != AreaStatus.COMPLETE and a.name != 'panda:encoding']
    assert not bad, bad


def run_picture(u):
    root = u.storage.root
    state = status_module.load(u.storage)
    leftovers = [p.relative_to(root).as_posix() for p in root.rglob('*')
                 if (p.name.startswith('.tmp-') and p.parent != root / 'state') or p.name == 'placement.json'
                 or (p.parent.name == 'temp-journal' and p.is_file())]
    jobs = sorted(t for j in state.encoding_jobs.values()
                  for t in [state.parts[j['inputs'][0]]['target'], *(c['target'] for c in j['copies'])])
    files = sorted((f.local_path, f.sha256) for f in state.files)
    parts = sorted(p['target'] for p in state.parts.values() if p.get('target'))
    return snapshot(root, 'data'), state.manifest['activities'], files, parts, jobs, leftovers


GENERATED = {'instructions.md', 'events.json', 'events.md', 'grades.md'}


def _inodes(root):
    """Inodes of the downloaded files below data/: a new download would show a new one."""
    return {p.stat().st_ino for p in (root / 'data').rglob('*') if p.is_file() and p.name not in GENERATED}


def run_kill_matrix(course, tmp_path, monkeypatch, change, *, prepare=1):
    """`prepare` runs build the start; `change` alters the course; then the matrix over the run after it."""
    template = tmp_path / 'template'
    for name in ('data', 'state'):
        (template / name).mkdir(parents=True)
    for _ in range(prepare):
        _complete(course.run(template))
    change()
    clean = tmp_path / 'clean'
    shutil.copytree(template, clean, symlinks=True)
    counter = Injector()
    with injected(monkeypatch, counter):
        _complete(course.run(clean))
    expected = run_picture(course.environment(clean))
    assert not expected[-1], expected[-1]
    failures = []
    for k in range(1, counter.count + 1):
        v = tmp_path / f'k{k}'
        shutil.copytree(template, v, symlinks=True)
        before = _inodes(v)
        with injected(monkeypatch, Injector(at=k)):
            try:
                course.run(v)
            except Killed:
                pass
        try:
            _complete(course.run(v))
            _complete(course.run(v))
        except Exception as exc:  # noqa: BLE001 - every escaping exception is a finding
            failures.append((k, counter.kinds[k - 1], type(exc).__name__, str(exc)[:200]))
            continue
        got = run_picture(course.environment(v))
        if got != expected:
            failures.append((k, counter.kinds[k - 1], 'layout', _difference(got, expected)))
        elif not _inodes(v) <= before:
            failures.append((k, counter.kinds[k - 1], 'downloaded again'))
        shutil.rmtree(v)
    return counter.kinds, failures


def _resource(panda, net, *, text, name='lecture1.pdf', body=b'%PDF Vorlesung' * 40, content_type=None,
              title='Lecture 1', section='Teil'):
    course = MediaCourse(panda, net)
    course.serve(source(name), body, **({'content_type': content_type} if content_type else {}))
    course.redirects[9900301] = source(name)
    if text:
        course.texts[9900301] = '<p>Bitte lesen.</p>'
    course.set([(9700301, 'General', []), (9700302, section, [(9900301, title, 'resource'),
                                                              (9900302, 'Blatt', 'page')])])
    course.pages[9900302] = '<p>Seite</p>'
    return course


def _drop_text(course):
    return lambda: course.texts.pop(9900301)


def _add_text(course):
    return lambda: course.texts.__setitem__(9900301, '<p>Bitte lesen.</p>')


@pytest.mark.parametrize('direction', ['fold', 'unfold'])
def test_kill_while_a_resource_changes_its_form_oc20(panda, net, monkeypatch, tmp_path, direction):
    course = _resource(panda, net, text=direction == 'fold')
    change = _drop_text(course) if direction == 'fold' else _add_text(course)
    kinds, failures = run_kill_matrix(course, tmp_path, monkeypatch, change)
    assert 'rename' in kinds and failures == [], (direction, len(kinds), failures)


@pytest.mark.parametrize('direction', ['fold', 'unfold'])
def test_kill_while_a_video_with_an_open_job_changes_its_form_oc20(panda, net, monkeypatch, tmp_path, clips,
                                                                   direction):
    course = _resource(panda, net, text=direction == 'fold', name='lecture.bin', body=clips['aac'].read_bytes(),
                       content_type='video/mp4')
    change = _drop_text(course) if direction == 'fold' else _add_text(course)
    kinds, failures = run_kill_matrix(course, tmp_path, monkeypatch, change)
    assert failures == [], (direction, len(kinds), failures)


def test_kill_in_a_chain_with_a_fold_and_a_numbering_switch_oc20(panda, net, monkeypatch, tmp_path):
    course = MediaCourse(panda, net)
    for cmid, name in ((9900301, 'a.pdf'), (9900302, 'b.pdf')):
        course.serve(source(name, cmid), name.encode() * 100)
        course.redirects[cmid] = source(name, cmid)
    course.texts[9900302] = '<p>Text</p>'
    course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900301, 'Folie', 'resource'),
                                                              (9900302, 'Blatt', 'resource')])])

    def change():
        del course.texts[9900302]
        course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900302, '01 Folie', 'resource'),
                                                                  (9900301, '02 Folie', 'resource')])])
    kinds, failures = run_kill_matrix(course, tmp_path, monkeypatch, change)
    assert 'rename' in kinds and failures == [], (len(kinds), failures)


@pytest.mark.parametrize('change_kind', ['rename', 'unfold', 'fold'])
def test_kill_with_two_flat_activities_of_one_source_oc23(panda, net, monkeypatch, tmp_path, change_kind):
    course = MediaCourse(panda, net)
    course.serve(source('gemeinsam.pdf'), b'%PDF gemeinsam' * 30)
    for cmid in (9900301, 9900302):
        course.redirects[cmid] = source('gemeinsam.pdf')
    if change_kind == 'fold':
        course.texts[9900301] = '<p>Text</p>'
    course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900301, 'L1 Folie', 'resource'),
                                                              (9900302, 'L2 Folie', 'resource')])])

    def change():
        if change_kind == 'rename':
            course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900301, 'L1 Neu', 'resource'),
                                                                      (9900302, 'L2 Folie', 'resource')])])
        elif change_kind == 'unfold':
            course.texts[9900301] = '<p>Text</p>'
        else:
            del course.texts[9900301]
    kinds, failures = run_kill_matrix(course, tmp_path, monkeypatch, change)
    assert failures == [], (change_kind, len(kinds), failures)


def _long(panda, net, *, text):
    """OC24: a flat path of 188 units, a wish folder near 64 units and a long source name."""
    return _resource(panda, net, text=text, name='Vorlesungsfolien%20' + 'x' * 120 + '.pdf',
                     title='Lecture ' + 'Einführung in die Kryptographie und ihre Anwendungen ' * 2,
                     section='Kapitel ' + 'Grundlagen der angewandten Sicherheit ' * 2)


class _Spy:
    """Every target of a move or a folder creation in data/, with its length in UTF-16 units below data/."""

    def __init__(self, monkeypatch):
        from upb_sync_core.storage import paths as paths_module
        from upb_sync_core.storage.storage import Storage as StorageClass
        self.seen = []
        move, create = StorageClass.move, StorageClass.create_folder

        def spy_move(storage, source_path, destination):
            self._note(storage, destination, file=not source_path.is_dir())
            return move(storage, source_path, destination)

        def spy_create(storage, path):
            self._note(storage, path, file=False)
            return create(storage, path)
        self.units = paths_module.units
        monkeypatch.setattr(StorageClass, 'move', spy_move)
        monkeypatch.setattr(StorageClass, 'create_folder', spy_create)

    def _note(self, storage, path, *, file):
        rel = path.relative_to(storage.root)
        if rel.parts[0] == 'data':
            self.seen.append((self.units('/'.join(rel.parts[1:])), file, path.parent.name))

    def beyond(self):
        return [s for s in self.seen if s[0] > (200 if s[1] else 160)]


def test_unfold_keeps_every_path_within_the_limits_oc24(panda, net, monkeypatch, tmp_path):
    course = _long(panda, net, text=False)
    root = course.u.storage.root
    _complete(course.run())
    flat = root / status_module.load(course.u.storage).manifest['activities']['9900301']['path']
    assert 180 <= units(flat.relative_to(root / 'data').as_posix()) <= 200
    spy = _Spy(monkeypatch)
    journals = []
    original = status_module.save
    write_json = course.u.storage.write_json

    def keep_journal(path, payload):
        if path.name == 'placement.json':
            journals.append(payload)
        return write_json(path, payload)
    monkeypatch.setattr(course.u.storage, 'write_json', keep_journal)
    course.texts[9900301] = '<p>Bitte lesen.</p>'
    _complete(course.run())
    assert spy.seen and spy.beyond() == []
    entry = status_module.load(course.u.storage).manifest['activities']['9900301']
    folder = root / entry['path']
    assert units(folder.relative_to(root / 'data').as_posix()) <= 160 and 'file' not in entry
    (inner,) = [f for f in folder.iterdir() if f.name != 'instructions.md']
    assert units(inner.relative_to(root / 'data').as_posix()) <= 200
    files = [e for j in journals for e in j['entries'] if e.get('kind') == 'file']
    assert files and all('inner' in e for e in files)
    del original


class _AfterTemp(Injector):
    """A kill right after the file moved into `.tmp-move-m<cmid>`: the next operation dies."""

    armed = False

    def step(self, kind):
        if self.armed:
            self.dead = True
        return super().step(kind)

    def act(self, kind, path=None):
        super().act(kind, path)
        if kind == 'rename' and path is not None and Path(str(path)).parent.name.startswith('.tmp-move-m'):
            self.armed = True


def test_unfold_resumed_with_a_longer_wish_folder_renames_in_temp_first_oc24(panda, net, monkeypatch, tmp_path):
    course = _long(panda, net, text=False)
    root = course.u.storage.root
    _complete(course.run())
    before = _inodes(root)
    course.texts[9900301] = '<p>Bitte lesen.</p>'
    course.set([(9700301, 'General', []), (9700302, 'Kapitel ' + 'Grundlagen der angewandten Sicherheit ' * 2,
                                           [(9900301, 'L ' + 'x' * 30, 'resource'), (9900302, 'Blatt', 'page')])])
    with pytest.raises(Killed):
        with injected(monkeypatch, _AfterTemp()):
            course.run(root)
    assert (root / 'state/placement.json').exists() and list(root.rglob('.tmp-move-m9900301/*'))
    course.set([(9700301, 'General', []), (9700302, 'Kapitel ' + 'Grundlagen der angewandten Sicherheit ' * 2,
                                           [(9900301, 'Lecture ' + 'Einführung in die Kryptographie ' * 3, 'resource'),
                                            (9900302, 'Blatt', 'page')])])
    spy = _Spy(monkeypatch)
    _complete(course.run(root))
    _complete(course.run(root))
    assert spy.beyond() == []
    assert any(file and parent == '.tmp-move-m9900301' for _, file, parent in spy.seen)  # renamed in temp first
    entry = status_module.load(course.u.storage).manifest['activities']['9900301']
    assert 'file' not in entry and not list(root.rglob('.tmp-move-*')) and not (root / 'state/placement.json').exists()
    assert _inodes(root) & before  # the file was moved, not loaded again


def test_kill_while_a_long_resource_unfolds_oc24(panda, net, monkeypatch, tmp_path):
    course = _long(panda, net, text=False)
    kinds, failures = run_kill_matrix(course, tmp_path, monkeypatch, _add_text(course))
    assert failures == [], (len(kinds), failures)


@pytest.mark.parametrize('move', ['section renamed', 'subsection moved'])
def test_kill_while_folding_and_the_section_moves_ocr_r1(panda, net, monkeypatch, tmp_path, move):
    """Code review round 1, OCR-R1: fold and a section or subsection move in the same run, kill at every point."""
    course = MediaCourse(panda, net)
    course.serve(source('lecture1.pdf'), b'%PDF Vorlesung' * 40)
    course.redirects[9900301] = source('lecture1.pdf')
    course.texts[9900301] = '<p>Bitte lesen.</p>'
    resource = [(9900301, 'Lecture 1', 'resource')]
    if move == 'section renamed':
        course.set([(9700301, 'General', []), (9700302, 'Teil', resource)])
    else:
        course.set([(9700301, 'General', []), (9700302, 'Teil', []), (9700303, 'Zwei', []),
                    (9700304, 'Unter', resource, 9700302)])

    def change():
        del course.texts[9900301]
        if move == 'section renamed':
            course.set([(9700301, 'General', []), (9700302, 'Kapitel', resource)])
        else:
            course.set([(9700301, 'General', []), (9700302, 'Teil', []), (9700303, 'Zwei', []),
                        (9700304, 'Unter', resource, 9700303)])
    kinds, failures = run_kill_matrix(course, tmp_path, monkeypatch, change)
    assert 'rename' in kinds and failures == [], (move, len(kinds), failures)
