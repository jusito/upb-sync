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
    for name in ('data', 'submissions', 'state'):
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
