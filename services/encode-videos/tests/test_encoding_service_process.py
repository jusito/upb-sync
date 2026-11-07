"""Encoding service as a process (plan Medien-zweistufig §5, §6.2; M10, M12): locks, SIGTERM, SIGKILL."""

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from upb_sync_core.storage import lock
from upb_sync_core.storage.state import State, load, load_service_state, save
from upb_sync_core.media.encoding import source_content

TIME = "2026-11-03T09:00:00.000000Z"
START = ("import sys; import upb_sync_encode_videos.encoding_service as k; k.TICK = 0.2; k.HEARTBEAT = 0.2; "
         "sys.exit(k.main(sys.argv[1:]))")


class _Storage:
    def __init__(self, root):
        import io
        from upb_sync_core.storage.storage import Storage
        from upb_sync_core.output.log import Log
        from upb_sync_core.secret.register import SecretRegister

        r = SecretRegister()
        self.storage = Storage(root, r, Log.only_stderr(r, strict=True, stderr=io.StringIO()))


@pytest.fixture
def root(tmp_path):
    for name in ("data", "logs", "state"):
        (tmp_path / name).mkdir()
    return tmp_path


def job(root, unparsed: bytes, destination: str, since=TIME) -> str:
    a = _Storage(root).storage
    s = load(a)
    k = hashlib.sha256(f"{destination}{since}".encode()).hexdigest()[:16]
    (root / "state/parts").mkdir(exist_ok=True)
    (root / "state/parts" / f"{k}.part").write_bytes(unparsed)
    sha = hashlib.sha256(unparsed).hexdigest()
    s.parts[k] = {"source_identity": "2" * 64, "source_path": "vimp/m106", "target": destination, "etag": None,
                  "total": len(unparsed), "length": len(unparsed), "complete": True, "sha256": sha,
                  "version": {"etag": None, "size": len(unparsed), "last_modified": None}}
    s.encoding_jobs[k] = {"inputs": [k], "source_content_sha256": source_content("vimp/m106", [sha]),
                      "source_path": "vimp/m106", "version": {"etag": None, "size": len(unparsed), "last_modified": None},
                      "source_identity": "2" * 64, "tracks": [], "audio": None, "duration": 3.0, "course": 980011,
                      "cmid": 106, "copies": [], "since": since}
    save(a, s)
    return k


def start(root, fake, *arguments):
    env = {**os.environ, "SYNC_ROOT": str(root), "PATH": f"{fake.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}"}
    return subprocess.Popen([sys.executable, "-c", START, *arguments], env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def wait_until(condition, seconds=30):
    finish = time.monotonic() + seconds
    while time.monotonic() < finish:
        if condition():
            return True
        time.sleep(0.05)
    raise AssertionError("Bedingung nicht erreicht")


def finish(process, sig=signal.SIGTERM, seconds=20):
    if process.poll() is None:
        process.send_signal(sig)
    try:
        return process.wait(seconds)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def kill_leftovers(fake):
    for start in fake.starts():
        try:
            os.kill(start["pid"], signal.SIGKILL)
        except ProcessLookupError:
            pass


def is_free(root, name):
    try:
        lock.take(root, name, wait_time=0).release()
        return True
    except lock.Blocked:
        return False


def test_two_services_strict_serial_second_waits(root, fake_ffmpeg, clips):
    unparsed = clips["aac"].read_bytes()
    for i in range(3):
        job(root, unparsed, f"data/kurs/v{i}.mp4", since=f"2026-11-03T09:0{i}:00.000000Z")
    fake_ffmpeg.configure(sleep=0.4)
    first = start(root, fake_ffmpeg)
    try:
        wait_until(lambda: fake_ffmpeg.starts())
        second = start(root, fake_ffmpeg)
        try:
            wait_until(lambda: load(_Storage(root).storage).encoding_jobs == {})
            wait_until(lambda: any('"service_waiting"' in p.read_text() for p in (root / "logs").glob("*.log")))
            assert finish(first) == 0
            time.sleep(0.5)  # the second one takes over the service lock and finds nothing left
        finally:
            assert finish(second) == 0
    finally:
        finish(first)
        kill_leftovers(fake_ffmpeg)
    starts = fake_ffmpeg.starts()
    assert len(starts) == 3 and max(s["gleichzeitig"] for s in starts) == 1
    assert all(not any(".storage.lock" in fd for fd in s["fds"]) for s in starts)
    assert sorted(p.name for p in (root / "data/kurs").iterdir()) == ["v0.mp4", "v1.mp4", "v2.mp4"]
    logs = sorted((root / "logs").glob("*.log"))
    assert len(logs) == 2 and all(p.name.startswith("encoding-") for p in logs)
    waits = sorted(sum(json.loads(z).get("step") == "service_waiting" for z in p.read_text().splitlines())
                    for p in logs)
    assert waits == [0, 1]  # only the second service waits, and reports it once


def test_sigkill_during_ffmpeg_releases_locks(root, fake_ffmpeg, clips):
    k = job(root, clips["aac"].read_bytes(), "data/kurs/v.mp4")
    fake_ffmpeg.configure(sleep=30)
    service = start(root, fake_ffmpeg)
    try:
        wait_until(lambda: fake_ffmpeg.starts())
        assert not is_free(root, lock.SERVICE)
        finish(service, signal.SIGKILL)
        # The orphaned fake ffmpeg keeps running but holds no lock descriptor.
        os.kill(fake_ffmpeg.starts()[0]["pid"], 0)
        assert is_free(root, lock.STORAGE) and is_free(root, lock.SERVICE)
        assert not any(".storage.lock" in fd for fd in fake_ffmpeg.starts()[0]["fds"])
        state_now = load_service_state(_Storage(root).storage)
        assert state_now["attempt"]["job"] == k and state_now["attempt"]["interrupted"] is None
    finally:
        kill_leftovers(fake_ffmpeg)


def _no_temp(root):
    return not list((root / "data").rglob(".tmp-*")) and not list((root / "state").glob(".tmp-*"))


def test_sigterm_during_ffmpeg(root, fake_ffmpeg, clips):
    k = job(root, clips["aac"].read_bytes(), "data/kurs/v.mp4")
    before = (root / "state/state.json").read_bytes()
    fake_ffmpeg.configure(sleep=30)
    service = start(root, fake_ffmpeg)
    try:
        wait_until(lambda: fake_ffmpeg.starts())
        assert finish(service) == 0
        kind = fake_ffmpeg.starts()[0]["pid"]
        with pytest.raises(ProcessLookupError):
            os.kill(kind, 0)
    finally:
        kill_leftovers(fake_ffmpeg)
    assert (root / "state/state.json").read_bytes() == before
    assert _no_temp(root) and not (root / "data/kurs/v.mp4").exists()
    state_now = load_service_state(_Storage(root).storage)
    assert state_now["attempt"]["job"] == k and state_now["attempt"]["interrupted"] is not None
    assert state_now["failures"] == {} and state_now["retries"] == {}


def test_sigterm_on_wait_on_storage_lock(root, fake_ffmpeg, clips):
    k = job(root, clips["aac"].read_bytes(), "data/kurs/v.mp4")
    before = (root / "state/state.json").read_bytes()
    holder = lock.take(root)
    service = start(root, fake_ffmpeg)
    try:
        wait_until(lambda: fake_ffmpeg.starts())
        time.sleep(1.0)  # finished output waits for the lock
        assert finish(service) == 0
    finally:
        holder.release()
        kill_leftovers(fake_ffmpeg)
    assert (root / "state/state.json").read_bytes() == before
    assert _no_temp(root) and not (root / "data/kurs/v.mp4").exists()
    state_now = load_service_state(_Storage(root).storage)
    assert state_now["attempt"]["job"] == k and state_now["attempt"]["interrupted"] is not None
    assert state_now["failures"] == {}


def test_argument_exit_4_without_log_file(root, fake_ffmpeg):
    p = start(root, fake_ffmpeg, "irgendwas")
    assert p.wait(30) == 4
    assert list((root / "logs").glob("*.log")) == []


def test_console_file_equals_stderr_of_a_start_error_oc14(root):
    """OC14 (plan operator-config §6.2): every start line of the encoding service is in logs/encode-videos/."""
    from helpers.console_lines import console_lines
    result = subprocess.run([sys.executable, "-c", START], capture_output=True, text=True, timeout=60,
                            env={**os.environ, "SYNC_ROOT": str(root), "VIDEO_PRESET": "synthetic-invalid"})
    assert result.returncode == 4 and "error=invalid_call" in result.stderr
    assert console_lines(root, "encode-videos") == result.stderr.splitlines()
