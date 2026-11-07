"""The work file of `ffmpeg` and the takeover into data/ with fault injection (plan user-decisions §6b, §8; UD18, UD19).

A job replaces an old version of its target. Every mutating file operation of the job tick (work file, service state,
the copy into `.tmp-<8 hex>` beside the target, fsync, `os.replace`, the state commit, the removal of raw files and
work file) is a kill point (`helpers.kills`), writes also torn in half, and an `OSError` (EACCES, ENOSPC, EIO) point.
After each kill the target is the old or the new complete version, never a half one. A restarted service leaves no
`ffmpeg-*.mp4` below `state/encoding-work/`, finishes the job like a run without a kill, and the next sync leaves no
`.tmp-<8 hex>` in data/ and no unreferenced `.part` below state/parts/ (plan known-bugs). Real SIGKILLs: while `ffmpeg` writes, while the takeover copies, after `os.replace`.
"""

import errno
import io
import os
import shutil
import signal
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest

from helpers.kills import Injector, Killed, injected, snapshot
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage.state import load, remove_unreferenced_parts, save
from upb_sync_core.storage.storage import Storage
from upb_sync_encode_videos import encoding_service
from test_encoding_service import DESTINATION, Creation

OLD = b"alte fassung"


def _tmp(path: Path) -> bool:
    return path.name.startswith(".tmp-")


def picture(root: Path):
    """data/ without temp names, file entries, jobs, parts and the raw files the state references. A raw file that no
    state entry references any more (a kill after the state commit, before the raw files go) is checked in
    `orphans`."""
    s = load(Storage(root, SecretRegister(), Log.only_stderr(SecretRegister(), strict=False, stderr=io.StringIO())))
    files = sorted((e.local_path, e.sha256, e.encoded) for e in s.files)
    parts = sorted((root / "state" / "parts").glob("*.part")) if (root / "state" / "parts").exists() else []
    referenced = [p.name for p in parts if p.name.removesuffix(".part") in s.parts]
    journal = sorted(p.name for p in (root / "state" / "temp-journal").glob("*"))
    return snapshot(root, "data", skip=_tmp), files, sorted(s.encoding_jobs), sorted(s.parts), referenced, journal


def orphans(root: Path) -> list[str]:
    s = load(Storage(root, SecretRegister(), Log.only_stderr(SecretRegister(), strict=False, stderr=io.StringIO())))
    folder = root / "state" / "parts"
    return [p.name for p in folder.glob("*.part") if p.name.removesuffix(".part") not in s.parts] if folder.exists() \
        else []


def work_files(root: Path) -> list[str]:
    folder = root / "state" / "encoding-work"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def prepare(creation: Creation):
    destination = creation.root / DESTINATION
    creation.storage.write(destination, OLD)
    creation.job()


def next_sync(creation: Creation):
    """What the next sync does first under the storage lock: remove `.tmp-<8 hex>` and unreferenced raw files."""
    creation.storage.remove_temp_leftovers()
    remove_unreferenced_parts(creation.storage)


def finish(creation: Creation):
    """Restart after the kill: a sync while the job may still be open, a new service (its start removes work
    leftovers), then ticks until the queue is empty, then the next sync."""
    remove_unreferenced_parts(creation.storage)
    d = creation.service()
    assert work_files(creation.root) == []
    for _ in range(12):
        if not load(creation.storage).encoding_jobs:
            break
        d.tick()
        creation.time_of_day.now += timedelta(hours=1)  # past any spacing
    next_sync(creation)
    assert not [p for p in (creation.root / "data").rglob(".tmp-*")]


@pytest.fixture
def world(tmp_path, fake_ffmpeg, clips):
    made = []

    def make(name):
        (tmp_path / name).mkdir()
        c = Creation(tmp_path / name, fake_ffmpeg, clips)
        made.append(c)
        return c

    yield make
    for c in made:
        c.close()


def _kill_service(creation, d):
    """A dead process: its locks go with it, nothing is saved."""
    creation._services.remove(d)
    d._end_heartbeat.set()
    d._service_lock.release()


def _reference(world, monkeypatch):
    c = world("reference")
    prepare(c)
    d = c.service()
    injector = Injector()
    with monkeypatch.context() as m, injected(m, injector):
        assert d.tick() == 0
    expected = picture(c.root)
    assert expected[0][DESTINATION] == c.fake.output.read_bytes() and not expected[2] and not expected[4]
    assert work_files(c.root) == []
    return expected, injector.kinds


def test_kill_and_error_at_every_point_of_a_job_ud18(world, monkeypatch):
    expected, kinds = _reference(world, monkeypatch)
    assert {"create", "write", "fsync", "rename", "unlink"} <= set(kinds), kinds
    new = expected[0][DESTINATION]
    cases = [(at, False, None) for at in range(1, len(kinds) + 1)]
    cases += [(at, True, None) for at, kind in enumerate(kinds, 1) if kind == "write"]
    cases += [(at, False, e) for e in (errno.EACCES, errno.ENOSPC, errno.EIO) for at in range(1, len(kinds) + 1)]
    failures = []
    for at, torn, error in cases:
        c = world(f"case-{at}-{torn}-{error}")
        prepare(c)
        d = c.service()
        injector = Injector(at, torn=torn, error=error)
        with monkeypatch.context() as m, injected(m, injector):
            try:
                d.tick()
            except Killed:
                pass
            except Exception:  # noqa: BLE001 - an error point may end the tick like a service error
                pass
        if error is None and not injector.dead:
            failures.append((at, torn, error, "no kill"))
            continue
        if (c.root / DESTINATION).read_bytes() not in (OLD, new):
            failures.append((at, torn, error, kinds[at - 1], "half target"))
            continue
        _kill_service(c, d)
        try:
            finish(c)
        except AssertionError as exc:
            failures.append((at, torn, error, kinds[at - 1], f"restart: {exc}"))
            continue
        if picture(c.root) != expected:
            failures.append((at, torn, error, kinds[at - 1], "end state"))
        elif orphans(c.root):
            failures.append((at, torn, error, kinds[at - 1], "unreferenced part"))
    assert not failures, (len(kinds), failures)


def test_sync_during_a_job_keeps_its_raw_file_kb2(world, monkeypatch):
    """Plan known-bugs: a sync that starts while the service holds `ffmpeg`'s output for the takeover removes only the
    unreferenced raw file; the job's raw file is in use and referenced, stays, and the takeover succeeds."""
    c = world("in-use")
    prepare(c)
    (raw,) = c.part_files()
    leftover = c.root / "state" / "parts" / "0123456789abcdef.part"
    leftover.write_bytes(b"rest")
    original = encoding_service.Service._take_over
    seen = []

    def take_over(self, k, job, stream):
        seen.append((remove_unreferenced_parts(c.storage), c.part_files()))
        return original(self, k, job, stream)

    monkeypatch.setattr(encoding_service.Service, "_take_over", take_over)
    d = c.service()
    assert d.tick() == 0
    assert seen == [(1, [raw])]
    assert not load(c.storage).encoding_jobs and c.part_files() == []
    assert (c.root / DESTINATION).read_bytes() == c.fake.output.read_bytes()


def test_job_input_without_part_entry_keeps_its_raw_file_kb2(world):
    """A raw file named only as the input of an open job counts as referenced."""
    c = world("job-input")
    prepare(c)
    (raw,) = c.part_files()
    s = load(c.storage)
    s.parts.clear()
    save(c.storage, s)
    assert remove_unreferenced_parts(c.storage) == 0
    assert c.part_files() == [raw]


_CHILD = r'''
import sys, time
from pathlib import Path
import upb_sync_encode_videos.encoding_service as service
from upb_sync_core.storage import storage as storage_module

phase, marker = sys.argv[1], Path(sys.argv[2])

def pause():
    marker.write_text("paused")
    time.sleep(60)

real_os = storage_module.os

class Os:
    def __getattr__(self, name):
        return getattr(real_os, name)

    def replace(self, src, dst):
        result = real_os.replace(src, dst)
        if phase == "after_replace" and "/data/" in str(dst):
            pause()
        return result

if phase == "copy":
    original = storage_module.Storage.write_stream

    def write_stream(self, path, chunks, **kw):
        if "/data/" in str(path):
            def slow():
                for n, chunk in enumerate(chunks):
                    yield chunk
                    if n == 0:
                        pause()
            return original(self, path, slow(), **kw)
        return original(self, path, chunks, **kw)

    storage_module.Storage.write_stream = write_stream
storage_module.os = Os()
service.TICK = 0.2
sys.exit(service.main([]))
'''


@pytest.mark.parametrize("phase", ["ffmpeg", "copy", "after_replace"])
def test_real_sigkill_per_phase_then_restart_ud18(world, tmp_path, monkeypatch, phase):
    """The model against a killed process: SIGKILL while ffmpeg writes (half an output, then it hangs), while the
    takeover copies into `.tmp-<8 hex>`, and right after `os.replace` before the state commit."""
    expected, _ = _reference(world, monkeypatch)
    c = world(f"sigkill-{phase}")
    prepare(c)
    if phase == "ffmpeg":
        c.fake.configure(mode="halb")
    marker = tmp_path / f"marker-{phase}"
    script = tmp_path / "child.py"
    script.write_text(_CHILD, encoding="utf-8")
    env = {**os.environ, "SYNC_ROOT": str(c.root), "PATH": f"{c.fake.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}"}
    child = subprocess.Popen([sys.executable, str(script), phase, str(marker), str(Path(__file__).parent)], env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 60
        while not (marker.exists() or (phase == "ffmpeg" and (c.fake.base / "halb").exists())):
            assert child.poll() is None, child.stderr.read().decode(errors="replace")[-3000:]
            assert time.monotonic() < deadline
            time.sleep(0.02)
        if phase == "ffmpeg":
            work = work_files(c.root)
            assert len(work) == 1 and (c.root / "state" / "encoding-work" / work[0]).stat().st_size > 0
        child.send_signal(signal.SIGKILL)
        assert child.wait(10) == -signal.SIGKILL
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        child.stderr.close()
    for pid in c.fake.running():
        os.kill(pid, signal.SIGKILL)  # the orphaned fake ffmpeg of the killed service
    assert (c.root / DESTINATION).read_bytes() in (OLD, expected[0][DESTINATION])
    if phase == "copy":
        assert [p for p in (c.root / DESTINATION).parent.iterdir() if _tmp(p)]
    c.fake.configure()
    finish(c)
    assert picture(c.root) == expected
