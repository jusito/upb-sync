"""Replacing the files of a quiz review with fault injection (plan user-decisions §5.3, §8; UD7).

A review with files A, B, C, D is loaded; a new grade loads it again, and the new review drops C, changes B and
adds E. Every mutating file operation of the downloads, the cleanup of `review-<k>/` and the state saves of that
second run is a kill point (`helpers.kills`), writes also torn in half. After each kill the visible state is
valid (every file in `review-1/` is a complete old or new version, `review-1.md` the old or the new one); one clean
run then reaches exactly the state of a run without a kill. `OSError` (EACCES, ENOSPC, EIO) at the same points ends in
the same state after one clean run. One real SIGKILL per phase checks the model against a killed process.
"""

import errno
import os
import shutil
import signal
import subprocess
import sys
import textwrap
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from helpers.kills import Injector, Killed, injected, snapshot
from helpers.paths import ROOT
from helpers.panda_routes import FIXTURES, HOST, PandaScenario
from upb_sync_core.net.client import PolicyClient
from upb_sync_core.net.context import Context
from upb_sync_core.net.transport import Transport
from upb_sync_core.run import exit_code
from upb_sync_core.storage.state import load
from upb_sync_core.storage.storage import Storage
from upb_sync.sources import panda as panda_module
from upb_sync.sources.panda import PandaSource

QUIZ, ATTEMPT = 9900003, 990301
NOW = datetime(2026, 10, 28, 10, tzinfo=UTC)
CLOCK = datetime(2026, 10, 25, 10, tzinfo=UTC)
PF = '/pluginfile.php/9600009'
A = f'{PF}/question/questiontext/990100/1/990301/skizze.png'
B = f'{PF}/mod_quiz/feedback/77/Gesamtfeedback.pdf'
C = f'{PF}/question/answerfeedback/990100/2/990402/Loesung%20Teil%201.pdf'
D = f'{PF}/question/questiontext/990100/3/990303/skizze.png'
E = f'{PF}/question/questiontext/990100/4/990304/neu.png'
OLD = {A: b'PNG eins', B: b'%PDF gesamt alt' * 400, C: b'%PDF loesung', D: b'PNG zwei'}
NEW = {A: b'PNG eins', B: b'%PDF gesamt neu' * 500, D: b'PNG zwei', E: b'PNG neu'}
BODIES = {name: {v for v in (OLD.get(name), NEW.get(name)) if v} for name in (A, B, C, D, E)}


def html(version):
    """The old review names A, B, C, D; the new one drops C and adds E (in slot 4)."""
    text = (FIXTURES/'html/quiz_review_media.html').read_text(encoding='utf-8')
    if version == 'new':
        link = f'<a href="https://panda.uni-paderborn.de{C}?forcedownload=1">Lösung</a>'
        assert link in text
        text = text.replace(link, '').replace(
            '<p>Begriff X</p>', f'<p>Begriff X <img alt="neu" src="https://panda.uni-paderborn.de{E}"/></p>')
    return text


class Mock:
    """The mock in version `old` or `new` (review page, file bodies, grade)."""

    def __init__(self, panda, net):
        from urllib.parse import parse_qs, urlsplit
        self.u, self.r = panda
        self.net = net
        self.scenario = PandaScenario(self.r, four=False)
        self.scenario.updates[QUIZ] = [{'name': 'attempts', 'itemids': [ATTEMPT]}]
        self.version = 'old'

        def review(request):
            return self.r.html(html(self.version))

        net.server.routes[('GET', HOST, '/mod/quiz/review.php')] = review
        net.server.date = lambda: CLOCK.strftime('%a, %d %b %Y %H:%M:%S GMT')
        for path in BODIES:
            net.server.routes[('GET', HOST, path)] = lambda request, path=path: self._file(path)
        self.set('old')

    def _file(self, path):
        from helpers.testserver import Route
        bodies = OLD if self.version == 'old' else NEW
        if path not in bodies:
            return Route(status=404)
        return Route(body=bodies[path], header={'Content-Type': 'application/octet-stream'})

    def set(self, version):
        self.version = version
        if version == 'new':
            self.scenario.graded.add(QUIZ)
        else:
            self.scenario.graded.discard(QUIZ)

    def environment(self, root: Path):
        context = Context()
        client = PolicyClient(context, self.net.log, self.net.register, Transport(self.net.redirected))
        return replace(self.u, context=context, client=client,
                       storage=Storage(root, self.net.register, self.net.log))

    def run(self, root: Path):
        return exit_code(PandaSource(now=NOW, clock=lambda: CLOCK).sync(self.environment(root)))


def window(monkeypatch, injector):
    """Inject only while the media of the course load and its reviews are written (the review file phase)."""
    process, write = panda_module.media.process, panda_module.write_reviews

    def process_injected(links, u):
        with injected(monkeypatch, injector):
            return process(links, u)

    def write_injected(u, drafts, confirmed):
        with injected(monkeypatch, injector):
            return write(u, drafts, confirmed)

    monkeypatch.setattr(panda_module.media, 'process', process_injected)
    monkeypatch.setattr(panda_module, 'write_reviews', write_injected)


def _tmp(path: Path) -> bool:
    return path.name.startswith('.tmp-')


def picture(root: Path):
    state = load(Storage(root, None, None))
    entry = state.manifest['reviews'].get(str(ATTEMPT))
    files = sorted((f.source_path, f.local_path, f.sha256) for f in state.files if '/review-' in f.local_path)
    journal = sorted(p.name for p in (root / 'state' / 'temp-journal').glob('*'))
    return snapshot(root, 'data'), entry, files, journal  # no `.tmp-<8 hex>` and no journal entry (D159 d, UD-R1)


def prepare(mock, template: Path, root: Path):
    shutil.copytree(template, root, symlinks=True)


@pytest.fixture
def setup(panda, net, tmp_path):
    mock = Mock(panda, net)
    template = tmp_path / 'template'
    for name in ('data', 'state'):
        (template / name).mkdir(parents=True)
    mock.set('old')
    assert mock.run(template) == 0
    quiz = next(template.glob('data/*/*/*/*Aktivität 3'))
    assert sorted(p.name for p in (quiz/'review-1').iterdir())[:3] == ['Gesamtfeedback.pdf', 'Loesung Teil 1.pdf',
                                                                     'skizze.png']
    reference = tmp_path / 'reference'
    prepare(mock, template, reference)
    mock.set('new')
    assert mock.run(reference) == 0
    expected = picture(reference)
    assert mock.run(reference) == 0 and picture(reference) == expected  # a second run changes nothing
    return mock, template, expected, tmp_path


def check_visible(root: Path, old_md: bytes, new_md: bytes, error=None):
    """Every file in `review-1/` is a complete version; `review-1.md` is the old or the new one after a kill, after
    an error also a complete one with a canonical link for a file that failed."""
    quiz = next(root.glob('data/*/*/*/*Aktivität 3'))
    folder = quiz/'review-1'
    allowed = {body for bodies in BODIES.values() for body in bodies}
    for path in folder.iterdir() if folder.is_dir() else ():
        if not _tmp(path):
            assert path.read_bytes() in allowed, path.name
    md = (quiz/'review-1.md').read_bytes()
    if error is None:
        assert md in (old_md, new_md)
    else:
        assert md.startswith(old_md.split(b'\n', 1)[0]) and md.endswith(old_md[-80:])


def test_reference_drops_c_replaces_b_adds_e(setup):
    mock, template, expected, tmp_path = setup
    data, entry, files, journal = expected
    assert journal == []
    folder = next(k for k in data if k.endswith('/review-1'))
    names = {k.rpartition('/')[2]: v for k, v in data.items() if k.startswith(folder + '/')}
    assert set(names) == {'Gesamtfeedback.pdf', 'skizze.png', next(n for n in names if n.startswith('skizze~')), 'neu.png'}
    assert names['Gesamtfeedback.pdf'] == NEW[B] and names['neu.png'] == NEW[E]
    assert {s for s, _, _ in files} == {A, B, D, E}
    assert entry['sha256'] and entry['phase'] == 'later_while_open'


def _matrix(setup, monkeypatch, cases):
    mock, template, expected, tmp_path = setup
    quiz_md = lambda root: next(root.glob('data/*/*/*/*Aktivität 3')) / 'review-1.md'
    old_md = quiz_md(template).read_bytes()
    new_md = next(v for k, v in expected[0].items() if k.endswith('/review-1.md'))
    failures = []
    for at, torn, error in cases:
        root = tmp_path / f'case-{at}-{torn}-{error}'
        prepare(mock, template, root)
        injector = Injector(at, torn=torn, error=error)
        with monkeypatch.context() as m:
            window(m, injector)
            try:
                mock.run(root)
            except Killed:
                pass
        if error is None and not injector.dead:
            failures.append((at, torn, error, 'no kill'))
            continue
        check_visible(root, old_md, new_md, error)
        # one clean run (plan §8), after the cleanup of `.tmp-<8 hex>` that the CLI does at the start (D159 d)
        Storage(root, mock.net.register, mock.net.log).quarantine_temp_leftovers()
        mock.run(root)
        if picture(root) != expected:
            failures.append((at, torn, error, injector.kinds[at - 1] if at <= len(injector.kinds) else '?'))
    return failures


def _points(setup, monkeypatch):
    mock, template, expected, tmp_path = setup
    root = tmp_path / 'count'
    prepare(mock, template, root)
    injector = Injector()
    with monkeypatch.context() as m:
        window(m, injector)
        assert mock.run(root) == 0
    assert picture(root) == expected
    return injector.kinds


def test_kill_at_every_point_then_one_clean_run(setup, monkeypatch):
    kinds = _points(setup, monkeypatch)
    assert {'create', 'write', 'fsync', 'rename', 'unlink'} <= set(kinds), kinds
    cases = [(at, False, None) for at in range(1, len(kinds) + 1)]
    cases += [(at, True, None) for at, kind in enumerate(kinds, 1) if kind == 'write']
    failures = _matrix(setup, monkeypatch, cases)
    assert not failures, (len(kinds), failures)


@pytest.mark.parametrize('error', [errno.EACCES, errno.ENOSPC, errno.EIO])
def test_os_error_at_every_point_then_one_clean_run(setup, monkeypatch, error):
    kinds = _points(setup, monkeypatch)
    failures = _matrix(setup, monkeypatch, [(at, False, error) for at in range(1, len(kinds) + 1)])
    assert not failures, (len(kinds), failures)


def test_failed_download_deletes_nothing(setup):
    mock, template, expected, tmp_path = setup
    root = tmp_path / 'failed'
    prepare(mock, template, root)
    mock.set('new')
    from helpers.testserver import Route
    mock.net.server.routes[('GET', HOST, E)] = Route(status=500)
    try:
        assert mock.run(root) == 1
    finally:
        mock.net.server.routes[('GET', HOST, E)] = lambda request: mock._file(E)
    quiz = next(root.glob('data/*/*/*/*Aktivität 3'))
    assert (quiz/'review-1'/'Loesung Teil 1.pdf').read_bytes() == OLD[C]
    state = load(Storage(root, None, None))
    assert any(f.source_path == C for f in state.files)
    assert 'sha256' not in state.manifest['reviews'][str(ATTEMPT)]  # counts as changed: the next run loads again
    assert mock.run(root) == 0 and picture(root) == expected


def _stage_foreign(root: Path):
    """A user file, a symlink to a file outside, a subfolder; at the path of C's state entry a folder with content."""
    quiz = next(root.glob('data/*/*/*/*Aktivität 3'))
    folder = quiz/'review-1'
    outside = root / 'outside'
    outside.mkdir()
    (outside / 'ziel.txt').write_bytes(b'Ziel')
    (folder/'eigene Notiz.txt').write_bytes(b'Nutzer')
    os.symlink(outside / 'ziel.txt', folder/'link.txt')
    (folder/'Unterordner').mkdir()
    (folder/'Unterordner'/'x.txt').write_bytes(b'x')
    return folder, outside


@pytest.mark.parametrize('at_c', ['folder', 'symlink'])
def test_foreign_entries_stay_and_a_not_regular_entry_only_loses_its_state(setup, at_c):
    """F7, R5: files without a state entry, symlinks and subfolders stay byte-identical (the symlink target too); a
    folder at the path of a state entry stays with its content, only the entry goes, `not_regular`. A symlink at the
    path of a state entry already stops the downloads of the course (`path_invalid`, symlinks in tracked paths are
    rejected before any fetch): nothing is followed or deleted, the entry stays until the user removes the link."""
    mock, template, expected, tmp_path = setup
    root = tmp_path / f'foreign-{at_c}'
    prepare(mock, template, root)
    folder, outside = _stage_foreign(root)
    c = folder/'Loesung Teil 1.pdf'
    c.unlink()
    if at_c == 'folder':
        c.mkdir()
        (c/'drin.txt').write_bytes(b'drin')
    else:
        (outside/'ordner').mkdir()
        (outside/'ordner'/'y.txt').write_bytes(b'y')
        os.symlink(outside/'ordner', c)
    before = snapshot(root, 'outside')
    mock.set('new')
    lines = len(mock.net.log_lines())
    assert mock.run(root) == (0 if at_c == 'folder' else 1)
    assert (folder/'eigene Notiz.txt').read_bytes() == b'Nutzer'
    assert os.readlink(folder/'link.txt') == str(outside/'ziel.txt')
    assert snapshot(root, 'outside') == before
    assert (folder/'Unterordner'/'x.txt').read_bytes() == b'x'
    state = load(Storage(root, None, None))
    new = mock.net.log_lines()[lines:]
    if at_c == 'folder':
        assert (c/'drin.txt').read_bytes() == b'drin'
        assert not any(f.source_path == C for f in state.files)
        assert any(z.get('step') == 'review_files' and z.get('comparison') == 'not_regular'
                   and z['level'] == 'warning' for z in new)
    else:
        assert c.is_symlink() and os.readlink(c) == str(outside/'ordner')
        assert any(f.source_path == C for f in state.files)
        assert any(z.get('error') == 'path_invalid' for z in new)


def test_empty_review_folder_goes(setup):
    """A review that no longer names any file: its files go and the empty `review-<k>/` with them."""
    mock, template, expected, tmp_path = setup
    root = tmp_path / 'empty'
    prepare(mock, template, root)
    mock.set('new')
    text = html('old')
    for path in (A, B, C, D):
        text = text.replace(path, '/mod/page/view.php?id=9900001').replace(
            path.replace('%20', ' '), '/mod/page/view.php?id=9900001')
    route = mock.net.server.routes[('GET', HOST, '/mod/quiz/review.php')]
    mock.net.server.routes[('GET', HOST, '/mod/quiz/review.php')] = lambda request: mock.r.html(text)
    try:
        assert mock.run(root) == 0
    finally:
        mock.net.server.routes[('GET', HOST, '/mod/quiz/review.php')] = route
    quiz = next(root.glob('data/*/*/*/*Aktivität 3'))
    assert not (quiz/'review-1').exists() and (quiz/'review-1.md').is_file()


_CHILD = textwrap.dedent('''
    import sys, time
    from pathlib import Path
    sys.path.insert(0, sys.argv[3])  # tests/ for `helpers`
    from upb_sync_core.storage import storage as storage_module

    root, phase, marker = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[4])
    seen = {"n": 0}

    def pause():
        marker.write_text("paused")
        time.sleep(60)

    original_rename, original_unlink = storage_module.rename_noreplace, storage_module.os.unlink
    original_replace = storage_module.os.replace

    class Os:
        def __getattr__(self, name):
            return getattr(storage_module.__dict__["_os"], name)

        def replace(self, src, dst):
            if phase == "download" and "review-1" in str(dst) and "Gesamtfeedback" in str(dst):
                pause()
            return original_replace(src, dst)

        def unlink(self, path, **kw):
            result = original_unlink(path, **kw)
            if phase == "delete" and "Loesung" in str(path):
                pause()
            return result

    storage_module.__dict__["_os"] = storage_module.os
    storage_module.os = Os()
    import runpy
    runpy.run_path(sys.argv[5], run_name="__child__")
''')


def test_real_sigkill_per_phase_then_clean_runs(setup, tmp_path):
    """The model against a real process: SIGKILL before the rename of a downloaded review file and after the deletion
    of a dropped one; two clean runs reach the reference state."""
    pytest.importorskip('upb_sync')
    mock, template, expected, _ = setup
    for phase in ('download', 'delete'):
        root = tmp_path / f'sigkill-{phase}'
        prepare(mock, template, root)
        mock.set('new')
        driver = tmp_path / f'driver-{phase}.py'
        driver.write_text(_driver(mock, root), encoding='utf-8')
        script = tmp_path / 'child.py'
        script.write_text(_CHILD, encoding='utf-8')
        marker = tmp_path / f'marker-{phase}'
        child = subprocess.Popen([sys.executable, str(script), str(root), phase, str(ROOT / 'tests'),
                                  str(marker), str(driver)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 60
            while not marker.exists():
                assert child.poll() is None, child.stderr.read().decode(errors='replace')[-3000:]
                assert time.monotonic() < deadline
                time.sleep(0.02)
            child.send_signal(signal.SIGKILL)
            assert child.wait(10) == -signal.SIGKILL
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            child.stderr.close()
        quiz = next(root.glob('data/*/*/*/*Aktivität 3'))
        names = {p.name for p in (quiz/'review-1').iterdir()}
        if phase == 'download':
            assert any(n.startswith('.tmp-') for n in names)
        else:
            assert 'Loesung Teil 1.pdf' not in names
        Storage(root, mock.net.register, mock.net.log).quarantine_temp_leftovers()  # the CLI at the start (D159 d)
        mock.run(root)
        mock.run(root)
        assert picture(root) == expected, phase


def _driver(mock, root):
    """A child run of the second sync against the same mock server (its port), with the same synthetic secrets."""
    credentials = mock.u.credentials
    return textwrap.dedent(f'''
        import io
        from datetime import UTC, datetime
        from pathlib import Path
        from helpers.testserver import RedirectingTransport
        from upb_sync_core.net.client import PolicyClient
        from upb_sync_core.net.context import Context
        from upb_sync_core.net.transport import Transport
        from upb_sync_core.output.log import Log
        from upb_sync_core.secret.credentials import Credentials
        from upb_sync_core.secret.register import SecretRegister
        from upb_sync_core.storage.storage import Storage
        from upb_sync.sources.base import Environment
        from upb_sync.sources.panda import PandaSource

        register = SecretRegister()
        for value in {list(mock.r.secrets.values()) + [credentials.user, credentials.user_password]!r}:
            register.remember(value)
        log = Log.only_stderr(register, strict=True, stderr=io.StringIO())
        context = Context()
        client = PolicyClient(context, log, register, Transport(RedirectingTransport({mock.net.server.port})))
        root = Path({str(root)!r})
        u = Environment(client, context, Storage(root, register, log), log, register,
                        Credentials({credentials.user!r}, {credentials.user_password!r}))
        PandaSource(now=datetime(2026, 10, 28, 10, tzinfo=UTC),
                    clock=lambda: datetime(2026, 10, 25, 10, tzinfo=UTC)).sync(u)
    ''')
