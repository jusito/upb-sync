"""Copies of the own submission below submissions/ (plan quiz-submissions §5.2, D13, D145; QS11).

Fault injection: every mutating file system operation of the copy step (create, write, fsync, rename, unlink) is a
kill point. A kill stops the process there: that operation and every later one never reach the disk. After each
kill the visible state is checked, then a clean rerun must reach exactly the state of a run without a kill: no
loss, no overwrite, no duplicate beyond the ` (2)` rule, no leftover temp file. One real SIGKILL per phase checks
the model against a killed process.
"""

import hashlib
import io
import os
import shutil
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import manifest as manifest_schema
from upb_sync_core.storage import storage as storage_module
from upb_sync_core.storage.state import FileEntry, State, load
from upb_sync_core.storage.storage import Storage
from upb_sync.sources.base import Environment
from upb_sync.sources.panda.writing import copy_submissions, drop_not_own_files

COURSE, CMID = 980011, 9900023
ACTIVITY = "data/WS2026-27/Kurs/01 Abschnitt/02 Aufgabe"
SUBMISSION = "submissions/WS2026-27/Kurs/Aufgabe"
MiB = 1 << 20


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# Scenarios: own files in my-submission/ (name → bytes), the submission folder before the run (name → bytes or
# None for a folder) and whether online-text.md exists. Sizes above the copy chunk give several writes per file.
SCENARIOS = {
    "empty_folder": ({"Loesung.pdf": b"A" * (2 * MiB + 17), "Skizze.png": b"PNG-Inhalt"}, {}, True),
    "user_files": ({"Loesung.pdf": b"B" * (MiB + 5), "notes.txt": b"gleich"},
                   {"Loesung.pdf": b"vom Nutzer", "LOESUNG (2).PDF": b"auch vom Nutzer", "notes.txt": b"gleich",
                    "Loesung (3).pdf": None}, True),
    "leftovers": ({"a.txt": b"eins", "b.txt": b"zwei"},
                  {".tmp-copy-0123456789abcdef": b"halbe Kopie", ".tmp-copy-notes.txt": b"Nutzerdatei",
                   ".tmp-copy-fedcba9876543210": None, "a.txt": b"eins"}, False),
}


def build(root: Path, scenario: str) -> State:
    files, existing, online = SCENARIOS[scenario]
    for name in ("data", "submissions", "state", "logs"):
        (root / name).mkdir(parents=True, exist_ok=True)
    own = root / ACTIVITY / "my-submission"
    own.mkdir(parents=True)
    state = State()
    for name, data in files.items():
        (own / name).write_bytes(data)
        state.files.append(FileEntry(f"/pluginfile.php/9600006/assignsubmission_file/submission_files/1/{name}",
                                     None, len(data), None, sha(data), f"{ACTIVITY}/my-submission/{name}"))
    if online:
        (own / "online-text.md").write_text("# Online-Text – Aufgabe\n\nMeine Antwort.\n", encoding="utf-8")
    target = root / SUBMISSION
    target.mkdir(parents=True)
    for name, data in existing.items():
        if data is None:
            (target / name).mkdir()
        else:
            (target / name).write_bytes(data)
    state.manifest = manifest_schema.empty()
    state.manifest["activities"][str(CMID)] = {"course": COURSE, "section": 1, "position": 2, "name": "Aufgabe",
                                               "module": "assign", "url": "u", "path": ACTIVITY}
    state.manifest["submissions"][str(CMID)] = {"course": COURSE, "path": SUBMISSION}
    return state


def environment(root: Path):
    register = SecretRegister()
    log = Log.only_stderr(register, strict=True, stderr=io.StringIO())
    return Environment(None, None, Storage(root, register, log), log, register, False)


def snapshot(root: Path) -> dict:
    """Every path below submissions/ and data/ with its bytes (None for a folder)."""
    found = {}
    for base in ("submissions", "data"):
        for path in sorted((root / base).rglob("*")):
            found[path.relative_to(root).as_posix()] = None if path.is_dir() else path.read_bytes()
    return found


class Killed(BaseException):
    """The process is gone: nothing after this point reaches the disk."""


class Injector:
    """Counts the mutating operations of the storage module; at operation `at` the process dies. `torn`: a write
    at the kill point lands with half of its bytes (a kill in the middle of a write)."""

    def __init__(self, at=None, torn=False):
        self.at, self.torn, self.count, self.dead, self.kinds = at, torn, 0, False, []

    def step(self, kind) -> bool:
        if self.dead:
            raise Killed
        self.count += 1
        self.kinds.append(kind)
        if self.count == self.at:
            self.dead = True
            return True
        return False


class OsProxy:
    def __init__(self, injector):
        self._injector = injector

    def __getattr__(self, name):
        return getattr(os, name)

    def open(self, path, flags, mode=0o777, **kw):
        if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT) and self._injector.step("create"):
            raise Killed
        return os.open(path, flags, mode, **kw)

    def write(self, fd, data):
        if self._injector.step("write"):
            if self._injector.torn:
                os.write(fd, bytes(data)[: len(data) // 2])
            raise Killed
        return os.write(fd, data)

    def fsync(self, fd):
        if self._injector.step("fsync"):
            raise Killed
        return os.fsync(fd)

    def unlink(self, path, **kw):
        if self._injector.step("unlink"):
            raise Killed
        return os.unlink(path, **kw)

    def close(self, fd):
        return os.close(fd)  # closing a descriptor changes nothing on the disk


def injected(monkeypatch, injector):
    original = storage_module.rename_noreplace

    def rename(old, new):
        if injector.step("rename"):
            raise Killed
        return original(old, new)

    monkeypatch.setattr(storage_module, "os", OsProxy(injector))
    monkeypatch.setattr(storage_module, "rename_noreplace", rename)


def check_visible_state(root: Path, initial: dict, scenario: str):
    """After a kill: every path that existed before is unchanged; every new visible file is a complete copy."""
    files, _, _ = SCENARIOS[scenario]
    complete = set(files.values()) | {(root / ACTIVITY / "my-submission/online-text.md").read_bytes()} \
        if (root / ACTIVITY / "my-submission/online-text.md").exists() else set(files.values())
    now = snapshot(root)
    for path, data in initial.items():
        if not (Path(path).name.startswith(".tmp-copy-") and Path(path).name[10:].isalnum()
                and len(Path(path).name) == 26 and data is not None):
            assert now.get(path, "missing") == data, path
    for path, data in now.items():
        if path not in initial and not Path(path).name.startswith(".tmp-copy-"):
            assert data in complete, path


def reference(tmp_path: Path, scenario: str) -> dict:
    root = tmp_path / "reference"
    state = build(root, scenario)
    copy_submissions(environment(root), state, COURSE)
    return {k.removeprefix("reference/"): v for k, v in snapshot(root).items()}


def operations(tmp_path: Path, scenario: str, monkeypatch) -> list[str]:
    root = tmp_path / "count"
    state = build(root, scenario)
    injector = Injector()
    with monkeypatch.context() as m:
        injected(m, injector)
        copy_submissions(environment(root), state, COURSE)
    return injector.kinds


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
def test_reference_run_adds_only_and_is_idempotent(tmp_path, scenario):
    """QS11: a run adds every own file and online-text.md, user files stay byte-identical, the copy of a name taken
    with other content is `(n)`, an equal file is enough, own leftovers go and nothing else; a second run is a
    no-op."""
    root = tmp_path / "r"
    state = build(root, scenario)
    initial = snapshot(root)
    u = environment(root)
    copy_submissions(u, state, COURSE)
    after = snapshot(root)
    files, existing, online = SCENARIOS[scenario]
    copies = {Path(k).name: v for k, v in after.items() if k.startswith(SUBMISSION + "/")}
    for name, data in existing.items():
        if not (name.startswith(".tmp-copy-") and len(name) == 26 and data is not None):
            assert copies[name] == data
    assert ".tmp-copy-0123456789abcdef" not in copies
    for data in files.values():
        assert data in copies.values()
    if scenario == "user_files":
        assert copies["Loesung (4).pdf"] == files["Loesung.pdf"]
        assert sum(v == b"gleich" for v in copies.values()) == 1
    stamps = {p: p.stat().st_mtime_ns for p in (root / SUBMISSION).rglob("*")}
    assert copy_submissions(u, state, COURSE) == 0
    assert snapshot(root) == after and {p: p.stat().st_mtime_ns for p in (root / SUBMISSION).rglob("*")} == stamps
    assert {k: v for k, v in initial.items() if k.startswith("data/")} == \
        {k: v for k, v in after.items() if k.startswith("data/")}


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
def test_kill_at_every_operation_then_rerun(tmp_path, monkeypatch, scenario):
    """Fault matrix: kill before each mutating operation (and, for writes, in the middle of it), check the visible
    state, rerun cleanly → exactly the reference state."""
    expected = reference(tmp_path, scenario)
    kinds = operations(tmp_path, scenario, monkeypatch)
    assert {"create", "write", "fsync", "rename"} <= set(kinds)
    # durability beyond a kill (power loss): the temp file is synced before its rename, the folder after it
    for i, kind in enumerate(kinds):
        if kind == "rename":
            since_create = kinds[len(kinds) - 1 - kinds[::-1].index("create", len(kinds) - 1 - i):i]
            assert since_create[-1] == "fsync" and kinds[i + 1] == "fsync", kinds
    cases = [(at, False) for at in range(1, len(kinds) + 1)]
    cases += [(at, True) for at, kind in enumerate(kinds, 1) if kind == "write"]
    for at, torn in cases:
        root = tmp_path / f"kill-{at}-{torn}"
        state = build(root, scenario)
        initial = {k.removeprefix(f"kill-{at}-{torn}/"): v for k, v in snapshot(root).items()}
        injector = Injector(at, torn)
        with monkeypatch.context() as m:
            injected(m, injector)
            with pytest.raises(Killed):
                copy_submissions(environment(root), state, COURSE)
        check_visible_state(root, initial, scenario)
        copy_submissions(environment(root), state, COURSE)
        assert snapshot(root) == expected, (at, torn, kinds[at - 1])


def test_kill_during_the_rerun_too(tmp_path, monkeypatch):
    """Two kills in a row (first run, then the rerun at every point), then a clean run → the reference state."""
    scenario = "user_files"
    expected = reference(tmp_path, scenario)
    first = operations(tmp_path, scenario, monkeypatch)
    checked = 0
    for at in range(1, len(first) + 1):
        base = tmp_path / f"first-{at}"
        state = build(base, scenario)
        with monkeypatch.context() as m:
            injected(m, Injector(at))
            with pytest.raises(Killed):
                copy_submissions(environment(base), state, COURSE)
        counter = Injector()
        probe = tmp_path / f"probe-{at}"
        shutil.copytree(base, probe, symlinks=True)
        with monkeypatch.context() as m:
            injected(m, counter)
            copy_submissions(environment(probe), state, COURSE)
        for second in range(1, counter.count + 1):
            root = tmp_path / f"second-{at}-{second}"
            shutil.copytree(base, root, symlinks=True)
            with monkeypatch.context() as m:
                injected(m, Injector(second))
                with pytest.raises(Killed):
                    copy_submissions(environment(root), state, COURSE)
            copy_submissions(environment(root), state, COURSE)
            assert {k.removeprefix(f"second-{at}-{second}/"): v for k, v in snapshot(root).items()} == expected
            checked += 1
    assert checked > len(first)


_CHILD = textwrap.dedent('''
    import io, os, sys, time
    from pathlib import Path
    sys.path.insert(0, sys.argv[4])
    from test_submission_copies import build, environment, COURSE
    from upb_sync_core.storage import storage as storage_module
    from upb_sync.sources.panda.writing import copy_submissions, drop_not_own_files

    root, phase, marker = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    state = build(root, "empty_folder")
    seen = {"write": 0}

    def pause():
        marker.write_text("paused")
        time.sleep(60)

    class Os:
        def __getattr__(self, name):
            return getattr(os, name)

        def write(self, fd, data):
            seen["write"] += 1
            if phase == "write" and seen["write"] == 2:  # first chunk of the large file is on the disk
                pause()
            return os.write(fd, data)

    original = storage_module.rename_noreplace

    def rename(old, new):
        if phase == "rename":
            pause()
        result = original(old, new)
        if phase == "after_rename":
            pause()
        return result

    storage_module.os = Os()
    storage_module.rename_noreplace = rename
    copy_submissions(environment(root), state, COURSE)
''')


@pytest.mark.parametrize("phase", ["write", "rename", "after_rename"])
def test_real_sigkill_then_rerun(tmp_path, phase):
    """The model against a real process: SIGKILL in the middle of writing the temp file, before the rename and
    after the rename (before the folder fsync); the rerun reaches the reference state."""
    expected = reference(tmp_path, "empty_folder")
    root, marker = tmp_path / "killed", tmp_path / "marker"
    script = tmp_path / "child.py"
    script.write_text(_CHILD, encoding="utf-8")
    child = subprocess.Popen([sys.executable, str(script), str(root), phase, str(marker),
                              str(Path(__file__).parent)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 30
        while not marker.exists():
            assert child.poll() is None, child.stderr.read().decode(errors="replace")[-2000:]
            assert time.monotonic() < deadline
            time.sleep(0.01)
        child.send_signal(signal.SIGKILL)
        assert child.wait(10) == -signal.SIGKILL
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        child.stderr.close()
    target = root / SUBMISSION
    names = sorted(p.name for p in target.iterdir())
    if phase == "after_rename":
        assert "Loesung.pdf" in names or "Skizze.png" in names
    else:
        assert any(n.startswith(".tmp-copy-") for n in names)
    state = build(tmp_path / "fresh", "empty_folder")  # the same state as the killed child had
    copy_submissions(environment(root), state, COURSE)
    assert {k.removeprefix("killed/"): v for k, v in snapshot(root).items()} == expected


def test_without_manifest_entry_no_copy(tmp_path):
    root = tmp_path / "r"
    state = build(root, "empty_folder")
    del state.manifest["submissions"][str(CMID)]
    before = snapshot(root)
    assert copy_submissions(environment(root), state, COURSE) == 0
    assert snapshot(root) == before


def test_other_course_is_not_copied(tmp_path):
    root = tmp_path / "r"
    state = build(root, "empty_folder")
    before = snapshot(root)
    assert copy_submissions(environment(root), state, COURSE + 1) == 0
    assert snapshot(root) == before


# Code review round 1, F2: only files of the submission plugins are the own submission. An assignment attachment that
# a build before the D144 fix saved into my-submission/ is never copied, and a run that read the assignment page
# removes it from my-submission/ in data/ (guarantees 4 and 5: the page is the complete inventory).

ATTACHMENT = "/pluginfile.php/9600006/mod_assign/introattachment/0/Aufgabenblatt.pdf"


def stage_misattributed(root: Path, state: State, *, encoded=False) -> Path:
    path = root / ACTIVITY / "my-submission" / "Aufgabenblatt.pdf"
    path.write_bytes(b"Aufgabe, nicht die eigene Abgabe")
    state.files.append(FileEntry(ATTACHMENT, None, 31, None, sha(path.read_bytes()),
                                 f"{ACTIVITY}/my-submission/Aufgabenblatt.pdf", encoded=encoded))
    return path


def test_old_misattributed_attachment_is_never_copied(tmp_path):
    root = tmp_path / "r"
    state = build(root, "empty_folder")
    attachment = stage_misattributed(root, state)
    copy_submissions(environment(root), state, COURSE)
    copies = {p.name for p in (root / SUBMISSION).iterdir()}
    assert "Aufgabenblatt.pdf" not in copies and copies == {"Loesung.pdf", "Skizze.png", "online-text.md"}
    assert attachment.is_file()  # the page was not read in this run: data/ stays as it is


def test_read_page_removes_the_misattributed_attachment_from_my_submission(tmp_path):
    root = tmp_path / "r"
    state = build(root, "empty_folder")
    attachment = stage_misattributed(root, state)
    drop_not_own_files(environment(root), state, COURSE, frozenset({CMID}))
    copy_submissions(environment(root), state, COURSE)
    assert not attachment.exists()
    assert not any(f.source_path == ATTACHMENT for f in state.files)
    assert not any(f.source_path == ATTACHMENT for f in load(environment(root).storage).files)
    assert "Aufgabenblatt.pdf" not in {p.name for p in (root / SUBMISSION).iterdir()}
    assert {f.local_path.rsplit("/", 1)[1] for f in state.files} == {"Loesung.pdf", "Skizze.png"}


def test_encoded_or_dry_run_misattributed_file_stays(tmp_path):
    root = tmp_path / "r"
    state = build(root, "empty_folder")
    attachment = stage_misattributed(root, state, encoded=True)
    drop_not_own_files(environment(root), state, COURSE, frozenset({CMID}))
    assert attachment.is_file()
    root = tmp_path / "dry"
    state = build(root, "empty_folder")
    attachment = stage_misattributed(root, state)
    u = environment(root)
    u.dry_run = u.storage.dry_run = True
    drop_not_own_files(u, state, COURSE, frozenset({CMID}))
    assert attachment.is_file() and any(f.source_path == ATTACHMENT for f in state.files)


def test_kill_during_the_cleanup_then_rerun(tmp_path, monkeypatch):
    """Kill injection for the cleanup (code review round 2): at each delete and at the state save, also between
    the deletes and the save; the rerun removes what is left, the own files stay, nothing is copied twice."""
    from upb_sync_core.storage import state as status_module
    from upb_sync.sources.panda import writing

    def staged(root):
        state = build(root, "empty_folder")
        first = stage_misattributed(root, state)
        second = first.with_name("Anhang 2.pdf")
        second.write_bytes(b"noch ein Anhang")
        state.files.append(FileEntry(ATTACHMENT.replace("Aufgabenblatt", "Anhang%202"), None, 15, None,
                                     sha(second.read_bytes()), f"{ACTIVITY}/my-submission/Anhang 2.pdf"))
        status_module.save(environment(root).storage, state)
        return state

    def step(u, state):
        drop_not_own_files(u, state, COURSE, frozenset({CMID}))
        copy_submissions(u, state, COURSE)

    reference_root = tmp_path / "reference"
    reference_state = staged(reference_root)
    step(environment(reference_root), reference_state)
    expected = snapshot(reference_root)
    points = ("delete-1", "delete-2", "save")
    for at in range(1, len(points) + 1):
        root = tmp_path / f"kill-{at}"
        staged(root)
        counter = {"n": 0}
        original_delete, original_save = Storage.delete, status_module.save

        def count():
            counter["n"] += 1
            if counter["n"] == at:
                raise Killed

        def delete(self, path):
            count()
            return original_delete(self, path)

        def save(storage, state):
            count()
            return original_save(storage, state)

        with monkeypatch.context() as m:
            m.setattr(Storage, "delete", delete)
            m.setattr(writing.status, "save", save)
            with pytest.raises(Killed):
                step(environment(root), load(environment(root).storage))
        assert not list((root / SUBMISSION).iterdir())  # killed before any copy
        state = load(environment(root).storage)  # what a new process reads
        step(environment(root), state)
        assert snapshot(root) == expected, points[at - 1]
        assert not any("introattachment" in f.source_path for f in load(environment(root).storage).files)
