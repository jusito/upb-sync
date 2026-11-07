"""Encoding service `encode-videos` in-process (plan Medien-zweistufig §4.3, §5, §6; M7–M9, M11, M13–M15).

Jobs are created directly in the state (plan §12 step 4). `ffmpeg` is the fake from `helpers.fake_ffmpeg`;
clock and waiting are patched so that ticks, spacing and heartbeat can be checked without real waiting.
"""

import errno
import hashlib
import io
import json
import os
import re
import sys
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from upb_sync_core.storage import lock
from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import FileEntry, load, load_service_state, save
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_encode_videos import encoding_service
from upb_sync_core.media.encoding import source_content
from upb_sync_core.net.subprocesses import FfmpegError, SubprocessRejected

DESTINATION = "data/WS2026-27/kurs__980011/01_Abschnitt__s1/01_Video__m106/video.mp4"
TIME = "2026-11-03T09:00:00.000000Z"


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


class Clock:
    def __init__(self):
        self.now = datetime(2026, 11, 3, 10, tzinfo=UTC)
        self.waited = []

    def __call__(self):
        return self.now

    def wait(self, seconds):
        self.waited.append(seconds)
        self.now += timedelta(seconds=seconds)


class Creation:
    def __init__(self, root: Path, fake, clips):
        self.root = root
        self.fake = fake
        self.clips = clips
        for name in ("data", "logs", "state"):
            (root / name).mkdir(exist_ok=True)
        self.register = SecretRegister()
        self.stderr = io.StringIO()
        self.log = Log.open_in(root / "logs", self.register, strict=True, stderr=self.stderr, prefix="encoding-")
        self.storage = Storage(root, self.register, self.log)
        self.time_of_day = Clock()
        self._services = []

    def service(self):
        d = encoding_service.Service(self.root, self.log, time_of_day=self.time_of_day, wait=self.time_of_day.wait)
        d.start(heartbeat=False)
        self._services.append(d)
        return d

    def job(self, *, destination=DESTINATION, source_path="vimp/m106", unparsed=None, course=980011, cmid=106, copies=(),
                since=TIME, entry_key=None):
        unparsed = unparsed if unparsed is not None else (self.clips["aac"].read_bytes(),)
        s = load(self.storage)
        keys, hashes = [], []
        for i, payload in enumerate(unparsed):
            k = entry_key[i] if entry_key else hashlib.sha256(f"{destination}#{i}#{since}".encode()).hexdigest()[:16]
            part = self.root / "state/parts" / f"{k}.part"
            part.parent.mkdir(exist_ok=True)
            part.write_bytes(payload)
            entry = {"source_identity": "2" * 64, "source_path": source_path, "target": destination, "length": len(payload),
                       "complete": True, "sha256": _sha(payload),
                       "version": {"etag": None, "size": len(payload), "last_modified": "Mon, 26 Oct 2026"}}
            if source_path.startswith("youtube/"):
                entry["format_id"] = ("137", "140")[i]
            else:
                entry.update(etag=None, total=len(payload))
            s.parts[k] = entry
            keys.append(k)
            hashes.append(_sha(payload))
        s.encoding_jobs[keys[0]] = {
            "inputs": keys,
            "source_content_sha256": source_content(source_path, hashes),
            "source_path": source_path,
            "version": {"etag": None, "size": len(unparsed[0]), "last_modified": "Mon, 26 Oct 2026"},
            "source_identity": "2" * 64,
            "tracks": [{"format_id": f, "size": 1, "etag": None, "last_modified": None,
                        "source_identity": "3" * 64} for f in ("137", "140")[:len(unparsed)]]
            if source_path.startswith("youtube/") else [],
            "audio": "copy" if len(unparsed) == 2 else None,
            "duration": 3.0,
            "course": course,
            "cmid": cmid,
            "copies": [dict(k) for k in copies],
            "since": since,
        }
        save(self.storage, s)
        return keys[0]

    def state(self):
        return load(self.storage)

    def state_now(self):
        return load_service_state(self.storage)

    def part_files(self):
        return sorted(p.name for p in (self.root / "state/parts").glob("*.part"))

    def log_lines(self):
        (file,) = (self.root / "logs").glob("encoding-*.log")
        return [json.loads(z) for z in file.read_text(encoding="utf-8").splitlines()]

    def steps(self, step):
        return [z for z in self.log_lines() if z.get("step") == step]

    def close(self):
        for d in self._services:
            d.terminate()
        self.log.close()


@pytest.fixture
def creation(tmp_path, fake_ffmpeg, clips):
    a = Creation(tmp_path, fake_ffmpeg, clips)
    yield a
    a.close()


def crash(creation, d):
    """Process end without cleanup: saved state lost, locks released (as after SIGKILL)."""
    creation._services.remove(d)
    d._end_heartbeat.set()
    d._service_lock.release()


def full_under_data(monkeypatch, d):
    """ENOSPC only for writes below data/; state and service state stay writable."""
    original = d.storage.write_stream

    def full(path, *a, **kw):
        if Path(path).relative_to(d.root).parts[0] == "data":
            raise OSError(errno.ENOSPC, "synthetisch")
        return original(path, *a, **kw)

    monkeypatch.setattr(d.storage, "write_stream", full)


def intervention(monkeypatch, action):
    """Intervene between finished encoding and takeover into the state."""
    original = encoding_service.encode_stream

    @contextmanager
    def with_intervention(*args, **kwargs):
        with original(*args, **kwargs) as stream:
            action()
            yield stream

    monkeypatch.setattr(encoding_service, "encode_stream", with_intervention)


def error_while_encoding(monkeypatch, exception):
    @contextmanager
    def raises(*args, **kwargs):
        raise exception
        yield

    monkeypatch.setattr(encoding_service, "encode_stream", raises)


# M8 takeover

def test_success_entry_job_and_parts_away_raw_file_after_commit(creation):
    old = FileEntry("panda/termine/1", None, 2, None, "0" * 64, "data/fremd.json")
    s = creation.state()
    s.files.append(old)
    s.courses["980011"] = {"semester": "WS2026-27"}
    save(creation.storage, s)
    k = creation.job()
    unparsed = creation.clips["aac"].read_bytes()
    d = creation.service()
    assert d.tick() == 0
    destination = creation.root / DESTINATION
    assert destination.read_bytes() == creation.fake.output.read_bytes()
    s = creation.state()
    assert s.encoding_jobs == {} and k not in s.parts and creation.part_files() == []
    assert s.courses == {"980011": {"semester": "WS2026-27"}} and old in s.files
    (e,) = [e for e in s.files if e.local_path == DESTINATION]
    assert e == FileEntry("vimp/m106", None, len(unparsed), "Mon, 26 Oct 2026", _sha(destination.read_bytes()), DESTINATION,
                             encoded=True, tracks=[], source_identity="2" * 64, source_content_sha256=_sha(unparsed))
    state_now = creation.state_now()
    assert state_now["attempt"] is None and state_now["failures"] == {} and state_now["discarded"] == []
    assert len(creation.fake.starts()) == 1
    assert [z["step"] for z in creation.log_lines() if z.get("step") in
            ("job_start", "ffmpeg", "job_taken_over")] == ["job_start", "ffmpeg", "job_taken_over"]
    assert creation.steps("job_taken_over")[0]["ids"] == [980011, 106]
    assert d.tick() == encoding_service.TICK  # empty: wait


def test_direct_video_without_source_content_in_entry(creation):
    creation.job(destination="data/kurs/Blatt 1.mp4", source_path="/pluginfile.php/55/mod_resource/content/0/Blatt 1.mp4",
                   cmid=None)
    creation.service().tick()
    (e,) = creation.state().files
    assert e.encoded and e.source_content_sha256 is None and e.local_path == "data/kurs/Blatt 1.mp4"
    assert creation.steps("job_taken_over")[0]["ids"] == [980011]


def _with_old_destination(creation):
    destination = creation.root / DESTINATION
    creation.storage.write(destination, b"alte fassung")
    s = creation.state()
    old = FileEntry("vimp/m106", None, 12, None, _sha(b"alte fassung"), DESTINATION, encoded=True)
    s.files.append(old)
    save(creation.storage, s)
    return destination, old


def _remove_job(creation, k):
    s = creation.state()
    del s.encoding_jobs[k]
    save(creation.storage, s)


def _change_job(creation, k):
    s = creation.state()
    s.encoding_jobs[k]["source_content_sha256"] = "9" * 64
    save(creation.storage, s)


@pytest.mark.parametrize("change", [_remove_job, _change_job])
def test_job_during_encoding_removed_or_changed_discarded_without_failure(creation, monkeypatch,
                                                                                     change):
    destination, old = _with_old_destination(creation)
    mtime = destination.stat().st_mtime_ns
    k = creation.job()
    d = creation.service()
    intervention(monkeypatch, lambda: change(creation, k))
    d.tick()
    assert destination.read_bytes() == b"alte fassung" and destination.stat().st_mtime_ns == mtime
    assert old in creation.state().files
    (z,) = creation.steps("job_discarded")
    assert z["comparison"] == "job_changed" and "error" not in z
    state_now = creation.state_now()
    assert state_now["failures"] == {} and state_now["discarded"] == [] and state_now["attempt"] is None
    assert not list(destination.parent.glob(".tmp-*"))


@pytest.mark.parametrize("kind", ["changed", "fehlend"])
def test_raw_file_during_encoding_changed_is_failure_destination_unchanged(creation, monkeypatch, kind):
    destination, old = _with_old_destination(creation)
    k = creation.job()
    part = creation.root / "state/parts" / f"{k}.part"
    d = creation.service()
    intervention(monkeypatch, lambda: part.write_bytes(b"anders") if kind == "changed" else part.unlink())
    d.tick()
    assert destination.read_bytes() == b"alte fassung"
    assert k in creation.state().encoding_jobs
    state_now = creation.state_now()
    assert state_now["failures"][k]["count"] == 1
    assert state_now["retries"][k]["error"] == "raw_source_changed"
    assert creation.steps("job_retry")[0]["error"] == "raw_source_changed"


def test_course_during_encoding_renamed_new_destination(creation, monkeypatch):
    k = creation.job()
    new = DESTINATION.replace("kurs__980011", "Neuer Name__980011")

    def rename():
        s = creation.state()
        s.parts[k]["target"] = new
        save(creation.storage, s)

    d = creation.service()
    intervention(monkeypatch, rename)
    d.tick()
    assert (creation.root / new).is_file() and not (creation.root / DESTINATION).exists()
    assert [e.local_path for e in creation.state().files] == [new]


def test_foreign_entry_at_destination_nothing_written(creation):
    destination = creation.root / DESTINATION
    creation.storage.write(destination, b"fremd")
    s = creation.state()
    foreign = FileEntry("/pluginfile.php/1/fremd.mp4", None, 5, None, _sha(b"fremd"), DESTINATION)
    s.files.append(foreign)
    save(creation.storage, s)
    k = creation.job()
    creation.service().tick()
    assert destination.read_bytes() == b"fremd" and creation.state().files == [foreign]
    assert creation.fake.starts() == []  # already detected before ffmpeg
    z = creation.steps("job_retry")[0]
    assert z["error"] == "path_invalid" and z["comparison"] == "destination_occupied"
    assert creation.state_now()["failures"][k]["count"] == 1


def test_error_before_replace_without_loss_and_retry_after_replace(creation, monkeypatch):
    destination, old = _with_old_destination(creation)
    k = creation.job()
    d = creation.service()
    original = status.save
    calls = []

    def state_write_error(storage, s):
        calls.append(1)
        if len(calls) == 1:
            raise OSError(errno.EIO, "synthetisch")
        return original(storage, s)

    monkeypatch.setattr(status, "save", state_write_error)
    d.tick()
    # First commit failed after the replace; a second takeover attempt with the same output succeeds.
    assert len(creation.fake.starts()) == 1 and creation.time_of_day.waited == [60]
    assert destination.read_bytes() == creation.fake.output.read_bytes()
    s = creation.state()
    assert s.encoding_jobs == {} and [e.local_path for e in s.files] == [DESTINATION] and s.files[0].encoded
    assert not list(destination.parent.glob(".tmp-*"))

    # Write error before the replace: old file stays byte-identical, no temp file.
    k2 = creation.job(destination=DESTINATION, since="2026-11-03T09:30:00.000000Z")
    before = destination.read_bytes()
    full_under_data(monkeypatch, d)
    d.tick()
    assert destination.read_bytes() == before and not list(destination.parent.glob(".tmp-*"))
    assert creation.state_now()["failures"][k2]["count"] == 1


# M9 copies

def test_youtube_in_two_courses_a_encoding_two_entries(creation):
    copy_item = "data/WS2026-27/zwei__2/youtube__AbCdEfGhIj0.mp4"
    creation.job(destination="data/WS2026-27/kurs__980011/youtube__AbCdEfGhIj0.mp4", source_path="youtube/AbCdEfGhIj0",
                   unparsed=(creation.clips["video"].read_bytes(), creation.clips["audio"].read_bytes()),
                   copies=[{"target": copy_item, "course": 2, "cmid": 7}])
    creation.service().tick()
    assert len(creation.fake.starts()) == 1
    s = creation.state()
    entries = {e.local_path: e for e in s.files}
    assert set(entries) == {"data/WS2026-27/kurs__980011/youtube__AbCdEfGhIj0.mp4", copy_item}
    hashes = [_sha(creation.clips[n].read_bytes()) for n in ("video", "audio")]
    for e in entries.values():
        assert e.encoded and len(e.tracks) == 2 and e.source_content_sha256 == source_content("youtube/AbCdEfGhIj0", hashes)
        assert (creation.root / e.local_path).read_bytes() == creation.fake.output.read_bytes()
    assert s.parts == {} and creation.part_files() == []


def test_copy_course_before_takeover_moves_copy_to_new_location(creation, monkeypatch):
    old = "data/WS2026-27/zwei__2/youtube__AbCdEfGhIj0.mp4"
    new = "data/WS2026-27/Zwei neu__2/youtube__AbCdEfGhIj0.mp4"
    k = creation.job(destination="data/WS2026-27/kurs__980011/youtube__AbCdEfGhIj0.mp4",
                       source_path="youtube/AbCdEfGhIj0", copies=[{"target": old, "course": 2, "cmid": 7}])

    def move():
        s = creation.state()
        s.encoding_jobs[k]["copies"][0]["target"] = new
        save(creation.storage, s)

    d = creation.service()
    intervention(monkeypatch, move)
    d.tick()
    assert (creation.root / new).is_file() and not (creation.root / old).exists()


def test_failed_copy_main_destination_applies(creation):
    copy_item = "data/WS2026-27/zwei__2/youtube__AbCdEfGhIj0.mp4"
    main = "data/WS2026-27/kurs__980011/youtube__AbCdEfGhIj0.mp4"
    creation.storage.write(creation.root / copy_item, b"fremd")
    s = creation.state()
    s.files.append(FileEntry("/pluginfile.php/1/x.mp4", None, 5, None, _sha(b"fremd"), copy_item))
    save(creation.storage, s)
    creation.job(destination=main, source_path="youtube/AbCdEfGhIj0", copies=[{"target": copy_item, "course": 2, "cmid": 7}])
    creation.service().tick()
    s = creation.state()
    assert s.encoding_jobs == {} and {e.local_path for e in s.files} == {main, copy_item}
    assert (creation.root / copy_item).read_bytes() == b"fremd"
    assert any(z.get("level") == "warning" and z.get("ids") == [2, 7] for z in creation.log_lines())


# M11 start, tick, heartbeat

@pytest.fixture
def root_main(tmp_path, monkeypatch):
    for name in ("data", "logs", "state"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("SYNC_ROOT", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("case", ["argument", "logs_fehlt", "state_ro",
                                  "sperre_symlink", "stand_verzeichnis", "stand_symlink"])
def test_start_error_exit_4_before_the_log(root_main, monkeypatch, capsys, case):
    argv = []
    if case == "sperre_symlink":  # MZ-R6: service lock not usable
        (root_main / "fremd").write_bytes(b"")
        (root_main / "state/.encoding-service.lock").symlink_to(root_main / "fremd")
    elif case == "stand_verzeichnis":  # MZ-R6: service state not writable
        (root_main / "state/encoding-service.json").mkdir()
    elif case == "stand_symlink":
        (root_main / "state/encoding-service.json").symlink_to(root_main / "fremd")
    elif case == "argument":
        argv = ["irgendwas"]
    elif case == "logs_fehlt":
        (root_main / "logs").rmdir()
    else:
        if os.geteuid() == 0:
            pytest.skip("root ignoriert Dateirechte")
        (root_main / "state").chmod(0o555)
    try:
        for _ in range(10):
            assert encoding_service.main(argv) == 4
    finally:
        (root_main / "state").chmod(0o755)
    logs = root_main / "logs"
    assert not logs.exists() or list(logs.glob("*.log")) == []  # no run log; the console file of OC14 may exist
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("name,value", [
    ("VIDEO_PRESET", "slow"), ("VIDEO_PRESET", "Medium"), ("VIDEO_PRESET", "veryslow "),
    ("VIDEO_THREADS", "0"), ("VIDEO_THREADS", "2"), ("VIDEO_THREADS", "AUTO"),
])
def test_invalid_encoder_setting_exit_4_before_log_and_lock(root_main, monkeypatch, capsys, name, value):
    """OD1: ten starts, no log file, no service lock; stderr names the setting, never the value."""
    monkeypatch.setenv(name, value)
    monkeypatch.setattr(encoding_service.Service, "start", lambda *a, **kw: pytest.fail("Dienst gestartet"))
    for _ in range(10):
        assert encoding_service.main([]) == 4
    assert list((root_main / "logs").glob("*.log")) == []
    assert not (root_main / "state/.encoding-service.lock").exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        f"[upb-sync][ERROR] error=invalid_call comparison={name.lower()}"] * 10


@pytest.mark.parametrize("environ", [{}, {"VIDEO_PRESET": "", "VIDEO_THREADS": ""},
                                     {"VIDEO_PRESET": "medium", "VIDEO_THREADS": "1"}])
def test_main_logs_the_encoder_settings_at_service_start(root_main, monkeypatch, environ):
    """OD1, OD5: missing and empty give the defaults; valid values reach `service_start`."""
    for name in ("VIDEO_PRESET", "VIDEO_THREADS"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environ.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(encoding_service.Service, "tick", lambda self: os.kill(os.getpid(), 15) or 0.01)
    assert encoding_service.main([]) == 0
    (log,) = (root_main / "logs").glob("*.log")
    lines = [json.loads(z) for z in log.read_text().splitlines()]
    expected = ("medium", "1") if environ.get("VIDEO_PRESET") else ("veryslow", "auto")
    assert (lines[0]["step"], lines[0]["video_preset"], lines[0]["video_threads"]) == ("service_start", *expected)
    from upb_sync_core import build_info
    assert (lines[0]["version"], lines[0]["commit"]) == (build_info.version(), "unknown")  # OD5: no image here
    assert not any(z.get("error") == "log_field_inadmissible" for z in lines)


def test_open_job_is_encoded_with_the_current_settings(creation):
    """OD1, OD4: an open job runs with the value of the running service; the service logs it at start."""
    from upb_sync_encode_videos.encoder_settings import EncoderSettings

    creation.job()
    d = encoding_service.Service(creation.root, creation.log, time_of_day=creation.time_of_day,
                                 wait=creation.time_of_day.wait, settings=EncoderSettings("medium", "1"))
    creation._services.append(d)
    d.start(heartbeat=False)
    assert d.tick() == 0
    (start,) = creation.fake.starts()
    args = start["args"]
    assert args[args.index("-preset") + 1] == "medium" and args.count("-threads") == 2
    assert "-filter_threads" in args
    (z,) = creation.steps("service_start")
    assert (z["video_preset"], z["video_threads"]) == ("medium", "1")
    assert creation.state().encoding_jobs == {}


def test_changed_settings_encode_nothing_again(creation):
    """OD4: an encoded entry stays as it is; the service with `medium` finds no job."""
    from upb_sync_encode_videos.encoder_settings import EncoderSettings

    creation.job()
    first = creation.service()
    first.tick()
    first.terminate()  # releases the service lock for the restarted service
    destination = creation.root / DESTINATION
    before = destination.read_bytes(), destination.stat().st_mtime_ns, creation.state().files
    d = encoding_service.Service(creation.root, creation.log, time_of_day=creation.time_of_day,
                                 wait=creation.time_of_day.wait, settings=EncoderSettings("medium", "auto"))
    creation._services.append(d)
    d.start(heartbeat=False)
    assert d.tick() == encoding_service.TICK
    assert (destination.read_bytes(), destination.stat().st_mtime_ns, creation.state().files) == before
    assert len(creation.fake.starts()) == 1


def test_main_loads_no_credentials_file_and_ends_on_signal(root_main, monkeypatch):
    import upb_sync_core.secret.credentials as credentials

    def forbidden(*a, **kw):
        raise AssertionError("Kodierdienst lädt Zugangsdaten")

    monkeypatch.setattr(credentials, "load", forbidden)
    monkeypatch.setattr(encoding_service.Service, "tick", lambda self: os.kill(os.getpid(), 15) or 0.01)
    assert encoding_service.main([]) == 0
    (log,) = (root_main / "logs").glob("*.log")
    assert log.name.startswith("encoding-") and log.name.endswith(".log")
    steps = [json.loads(z).get("step") for z in log.read_text().splitlines()]
    assert steps[0] == "service_start" and steps[-1] == "service_end"
    assert all("source" not in json.loads(z) for z in log.read_text().splitlines())


def test_unexpected_exception_is_service_error_with_growing_spacing(creation, monkeypatch):
    from helpers.encoding_service import raise_unexpected

    d = creation.service()
    calls = []

    def tick():
        calls.append(1)
        if len(calls) == 4:
            d.stop.set()
            raise encoding_service.Ended
        raise_unexpected()

    monkeypatch.setattr(d, "tick", tick)
    assert d.run() == 0
    error = creation.steps("service_error")
    assert len(error) == 3 and all(z["error"] == "internal_error" and "location" in z for z in error)
    assert creation.time_of_day.waited == [60, 120, 240]


def test_unreadable_state_is_service_error_without_counter(creation, monkeypatch):
    k = creation.job()
    d = creation.service()
    (creation.root / "state/state.json").write_text("{kaputt")
    with pytest.raises(ValueError):
        d.tick()
    assert creation.state_now()["failures"] == {}


def test_empty_queue_no_log_growth(creation):
    d = creation.service()
    before = len(creation.log_lines())
    for _ in range(20):
        assert d.tick() == encoding_service.TICK
    assert len(creation.log_lines()) == before


def test_heartbeat_thread_writes_last_progress(creation, monkeypatch):
    monkeypatch.setattr(encoding_service, "HEARTBEAT", 0.05)
    d = encoding_service.Service(creation.root, creation.log, time_of_day=creation.time_of_day, wait=creation.time_of_day.wait)
    d.start()
    try:
        creation.time_of_day.now += timedelta(minutes=3)
        d.progress()
        expected = status.timestamp(creation.time_of_day.now)
        for _ in range(100):
            if (creation.state_now() or {}).get("heartbeat") == expected:
                break
            threading.Event().wait(0.02)
        assert creation.state_now()["heartbeat"] == expected
        # If the main loop hangs, the thread keeps writing, but the heartbeat ages.
        creation.time_of_day.now += timedelta(minutes=20)
        threading.Event().wait(0.2)
        assert creation.state_now()["heartbeat"] == expected
    finally:
        d.terminate()


def test_heartbeat_in_each_state(creation, monkeypatch):
    d = creation.service()
    seen = []
    original = d.progress

    def remember():
        seen.append(status.timestamp(creation.time_of_day.now))
        original()

    monkeypatch.setattr(d, "progress", remember)
    d.tick()  # selection without a job
    assert len(seen) == 1
    creation.job()
    creation.fake.configure(sleep=1.2)
    d.tick()  # selection, ffmpeg polls
    assert len(seen) >= 3


def test_concurrent_write_only_over_save(creation, monkeypatch):
    original = status.save_service_state
    foreign = []

    def spy(storage, payload):
        caller = sys._getframe(1)
        if caller.f_code.co_name != "save" or not isinstance(caller.f_locals.get("self"),
                                                                   encoding_service.Snapshot):
            foreign.append(caller.f_code.co_name)
        return original(storage, payload)

    monkeypatch.setattr(status, "save_service_state", spy)
    d = creation.service()
    bound = threading.Barrier(3)
    invalid = []

    def writer():
        bound.wait()
        for _ in range(100):
            d.progress()
            d.state_now.save()

    def reader():
        bound.wait()
        for _ in range(200):
            if load_service_state(creation.storage) is None:
                invalid.append(1)

    threads = [threading.Thread(target=f) for f in (writer, writer, reader)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    creation.job()
    d.tick()
    error_while_encoding(monkeypatch, FfmpegError(ErrorCode.FFMPEG_ERROR))
    creation.job(since="2026-11-03T09:10:00.000000Z", destination=DESTINATION.replace("video", "zwei"))
    d.tick()
    assert invalid == [] and foreign == []


# M7 storage lock in the service

def test_service_writes_state_only_under_storage_lock(creation, monkeypatch):
    original = status.save
    without = []

    def spy(storage, s):
        try:
            lock.take(creation.root, wait_time=0).release()
            without.append(1)
        except lock.Blocked:
            pass
        return original(storage, s)

    creation.job()
    creation.job(since="2026-11-03T09:10:00.000000Z", destination=DESTINATION.replace("video", "zwei"))
    d = creation.service()
    monkeypatch.setattr(status, "save", spy)
    d.tick()
    error_while_encoding(monkeypatch, FfmpegError(ErrorCode.FFMPEG_ERROR))
    d.tick()
    assert without == [] and creation.state().encoding_jobs == {}


def test_sync_holds_lock_20_min_heartbeat_stays_fresh(creation, monkeypatch):
    creation.job()
    d = creation.service()
    holder = lock.take(creation.root)
    old = []
    begin = creation.time_of_day.now
    next = [begin + timedelta(seconds=encoding_service.HEARTBEAT)]

    def sleep(seconds):
        creation.time_of_day.now += timedelta(seconds=seconds)
        while creation.time_of_day.now >= next[0]:
            d.state_now.save()  # like the heartbeat thread every 60 s
            heart = status.from_timestamp(creation.state_now()["heartbeat"])
            old.append((creation.time_of_day.now - heart).total_seconds())
            next[0] += timedelta(seconds=encoding_service.HEARTBEAT)
        if creation.time_of_day.now - begin >= timedelta(minutes=20):
            holder.release()

    monkeypatch.setattr(lock, "_sleep", sleep)
    d.tick()
    assert len(old) >= 19 and max(old) <= 65
    assert creation.state().encoding_jobs == {}
    assert creation.state_now()["failures"] == {}  # waiting does not count
    # Sync's view: according to the patched clock the service counts as active.
    from types import SimpleNamespace
    from upb_sync_core.run import AreaStatus
    from upb_sync_core.media import encoding
    monkeypatch.setattr(encoding, "_now", lambda: creation.time_of_day.now)
    creation.job(since="2026-11-03T09:30:00.000000Z", destination=DESTINATION.replace("video", "open"))
    u = SimpleNamespace(storage=creation.storage, log=creation.log)
    assert encoding.encoding_state(u, {980011}).status == AreaStatus.COMPLETE
    assert creation.steps("encoding_state")[-1]["comparison"] == "service_active"


# M13 error classes and discarding (D63)

@pytest.mark.parametrize("case,code", [
    ("exit", "ffmpeg_error"), ("muell", "ffmpeg_error"), ("timeout", "ffmpeg_timeout"),
    ("abgelehnt", "subprocess_rejected"),
])
def test_encoding_error_immediately_discarded_old_version_stays(creation, monkeypatch, case, code):
    destination, old = _with_old_destination(creation)
    mtime = destination.stat().st_mtime_ns
    k = creation.job()
    if case in ("exit", "muell"):
        creation.fake.configure(mode=case)
    else:
        error_while_encoding(monkeypatch, SubprocessRejected() if case == "abgelehnt"
                             else FfmpegError(ErrorCode(code)))
    commits = []
    original = status.save
    deleted_before_commit = []

    def count(storage, s):
        deleted_before_commit.append(not (creation.root / "state/parts" / f"{k}.part").exists())
        commits.append(1)
        return original(storage, s)

    monkeypatch.setattr(status, "save", count)
    d = creation.service()
    d.tick()
    assert len(commits) == 1 and deleted_before_commit == [False]
    s = creation.state()
    assert s.encoding_jobs == {} and s.parts == {} and creation.part_files() == []
    assert destination.read_bytes() == b"alte fassung" and destination.stat().st_mtime_ns == mtime and s.files == [old]
    state_now = creation.state_now()
    (m,) = state_now["discarded"]
    assert (m["job"], m["course"], m["cmid"], m["error"]) == (k, 980011, 106, code)
    assert state_now["failures"] == {} and state_now["retries"] == {} and state_now["attempt"] is None
    (z,) = creation.steps("job_discarded")
    assert z["error"] == code and z["comparison"] == "reload" and z["ids"] == [980011, 106]
    assert len(creation.fake.starts()) <= 1


def test_foreign_signal_immediately_again_on_third_discarded(creation):
    k = creation.job()
    creation.fake.configure(mode="sigkill")
    d = creation.service()
    for count in (1, 2):
        assert d.tick() == 0
        state_now = creation.state_now()
        assert state_now["failures"][k]["count"] == count and state_now["attempt"] is None
        assert creation.steps("job_retry")[-1]["comparison"] == "signal"
    assert creation.time_of_day.waited == []  # no spacing
    d.tick()
    assert len(creation.fake.starts()) == 3
    assert creation.state().encoding_jobs == {} and creation.state_now()["discarded"][0]["error"] == "ffmpeg_error"


def test_exit_255_after_foreign_sigterm_is_interruption(creation):
    """MZ-R5: ffmpeg catches SIGTERM/SIGINT itself and exits with 255 instead of by signal."""
    k = creation.job()
    creation.fake.configure(mode="exit255")
    d = creation.service()
    assert d.tick() == 0
    state_now = creation.state_now()
    assert state_now["failures"][k]["count"] == 1 and state_now["discarded"] == []
    assert creation.steps("job_retry")[-1]["comparison"] == "signal"
    assert k in creation.state().encoding_jobs and creation.time_of_day.waited == []


def test_open_attempt_on_start_is_crash(creation):
    k = creation.job()
    qi = creation.state().encoding_jobs[k]["source_content_sha256"]
    d = creation.service()
    for round in (1, 2, 3):
        with d.state_now:
            d.state_now.payload["attempt"] = {"job": k, "source_content_sha256": qi, "started": TIME, "interrupted": None}
        d.state_now.save()
        crash(creation, d)
        d = creation.service()  # A restart reads the open attempt; the check runs at the start of the tick
        d._crash(creation.state())
        state_now = creation.state_now()
        assert state_now["attempt"] is None
        if round < 3:
            assert state_now["failures"][k]["count"] == round
            assert creation.steps("job_retry")[-1]["error"] == "encoding_crash"
    assert creation.state().encoding_jobs == {} and creation.fake.starts() == []
    assert creation.state_now()["discarded"][0]["error"] == "encoding_crash"


def test_aborted_attempt_does_not_count(creation):
    k = creation.job()
    d = creation.service()
    with d.state_now:
        d.state_now.payload["attempt"] = {"job": k, "source_content_sha256": creation.state().encoding_jobs[k][
            "source_content_sha256"], "started": TIME, "interrupted": TIME}
    d.state_now.save()
    d.tick()
    assert creation.state_now()["failures"] == {} and creation.state().encoding_jobs == {}


@pytest.mark.parametrize("kind", ["enospc", "destination_occupied"])
def test_takeover_error_three_attempts_a_ffmpeg_then_a_failure(creation, monkeypatch, kind):
    k = creation.job()
    d = creation.service()
    if kind == "enospc":
        full_under_data(monkeypatch, d)
        code = "storage_write_error"
    else:
        def prove():
            s = creation.state()
            s.files.append(FileEntry("/pluginfile.php/1/fremd.mp4", None, 1, None, "0" * 64, DESTINATION))
            save(creation.storage, s)
        intervention(monkeypatch, prove)
        code = "path_invalid"
    d.tick()
    assert len(creation.fake.starts()) == 1 and creation.time_of_day.waited == [60, 120]
    state_now = creation.state_now()
    assert state_now["failures"][k]["count"] == 1 and state_now["retries"][k]["error"] == code
    assert not any("/encoding-work/" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())
    assert _work_files(creation) == []


def test_missing_raw_file_spacing_grows_third_discarded(creation):
    k = creation.job()
    (creation.root / "state/parts" / f"{k}.part").unlink()
    d = creation.service()
    d.tick()
    assert creation.state_now()["failures"][k]["count"] == 1
    assert d.tick() == encoding_service.TICK  # not eligible within the spacing
    creation.time_of_day.now += timedelta(minutes=1)
    d.tick()
    assert creation.state_now()["failures"][k]["count"] == 2
    creation.time_of_day.now += timedelta(minutes=1)
    assert d.tick() == encoding_service.TICK
    creation.time_of_day.now += timedelta(minutes=1)
    d.tick()
    assert creation.state().encoding_jobs == {} and creation.state_now()["discarded"][0]["error"] == "raw_source_changed"
    assert creation.fake.starts() == []
    assert [encoding_service.spacing(n) for n in (1, 2, 3, 6, 7, 20)] == [60, 120, 240, 1920, 3600, 3600]


def test_counter_per_job_a_and_b(creation, monkeypatch):
    a = creation.job(since="2026-11-03T08:00:00.000000Z")
    b = creation.job(since="2026-11-03T08:30:00.000000Z", destination=DESTINATION.replace("video", "b"))
    creation.fake.configure(mode="sigkill")
    d = creation.service()
    d.tick()  # A fails (oldest)
    original = d._choose

    def only(id_):
        def choose(snapshot):
            chosen = original(snapshot)
            return (id_, snapshot.encoding_jobs[id_]) if id_ in snapshot.encoding_jobs else chosen
        return choose

    creation.fake.configure()
    monkeypatch.setattr(d, "_choose", only(b))
    d.tick()  # B taken over in between
    assert b not in creation.state().encoding_jobs
    creation.fake.configure(mode="sigkill")
    monkeypatch.setattr(d, "_choose", original)
    d.tick()
    assert creation.state_now()["failures"][a]["count"] == 2
    d.tick()
    assert a not in creation.state().encoding_jobs
    assert [m["job"] for m in creation.state_now()["discarded"]] == [a]


def test_success_and_newer_source_content_set_counter_back(creation):
    k = creation.job()
    creation.fake.configure(mode="sigkill")
    d = creation.service()
    d.tick()
    assert creation.state_now()["failures"][k]["count"] == 1
    # New source content under the same ID: counter starts at 1.
    s = creation.state()
    part = creation.root / "state/parts" / f"{k}.part"
    part.write_bytes(creation.clips["mp3"].read_bytes())
    s.parts[k]["sha256"] = _sha(part.read_bytes())
    s.parts[k]["length"] = part.stat().st_size
    s.encoding_jobs[k]["source_content_sha256"] = _sha(part.read_bytes())
    save(creation.storage, s)
    d.tick()
    assert creation.state_now()["failures"][k]["count"] == 1
    creation.fake.configure()
    d.tick()
    state_now = creation.state_now()
    assert state_now["failures"] == {} and state_now["retries"] == {} and state_now["discarded"] == []


def test_new_queued_job_same_id_new_since_inherits_no_counter(creation):
    k = creation.job()
    creation.fake.configure(mode="sigkill")
    d = creation.service()
    d.tick()
    d.tick()
    assert creation.state_now()["failures"][k]["count"] == 2
    s = creation.state()
    s.encoding_jobs[k]["since"] = "2026-11-03T09:59:00.000000Z"
    save(creation.storage, s)
    d.tick()
    assert k in creation.state().encoding_jobs and creation.state_now()["failures"][k]["count"] == 1


def test_sigterm_during_ffmpeg_does_not_count(creation):
    k = creation.job()
    creation.fake.configure(sleep=5)
    d = creation.service()
    threading.Timer(0.8, d.stop.set).start()
    with pytest.raises(encoding_service.Ended):
        d.tick()
    state_now = creation.state_now()
    assert state_now["attempt"]["job"] == k and state_now["attempt"]["interrupted"] is not None
    assert state_now["failures"] == {} and k in creation.state().encoding_jobs
    assert not any("/encoding-work/" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())
    assert _work_files(creation) == []
    pid = creation.fake.starts()[0]["pid"]
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_job_between_decision_and_commit_changed_no_message(creation, monkeypatch):
    k = creation.job()

    @contextmanager
    def error_and_change(*a, **kw):
        s = creation.state()
        s.encoding_jobs[k]["since"] = "2026-11-03T09:59:00.000000Z"  # sync has re-queued
        save(creation.storage, s)
        raise FfmpegError(ErrorCode.FFMPEG_ERROR)
        yield

    monkeypatch.setattr(encoding_service, "encode_stream", error_and_change)
    creation.service().tick()
    assert k in creation.state().encoding_jobs and creation.part_files() == [f"{k}.part"]
    assert creation.state_now()["discarded"] == []
    (z,) = creation.steps("job_discarded")
    assert z["comparison"] == "job_changed"


def test_discard_commit_message_and_delete_under_the_storage_lock(creation, monkeypatch):
    """MZ-R2: order per N-7 (commit → report → delete), all under the storage lock."""
    k = creation.job()
    d = creation.service()
    events = []

    def blocked():
        try:
            lock.take(creation.root, wait_time=0).release()
            return False
        except lock.Blocked:
            return True

    original_state, original_snapshot, original_delete = status.save, encoding_service.Snapshot.save, d.storage.delete_part

    def commit(storage, s):
        events.append(("commit", blocked()))
        return original_state(storage, s)

    def message(self):
        if self.payload["discarded"]:
            events.append(("meldung", blocked()))
        return original_snapshot(self)

    def delete(path):
        events.append(("loeschen", blocked()))
        return original_delete(path)

    monkeypatch.setattr(status, "save", commit)
    monkeypatch.setattr(encoding_service.Snapshot, "save", message)
    monkeypatch.setattr(d.storage, "delete_part", delete)
    error_while_encoding(monkeypatch, FfmpegError(ErrorCode.FFMPEG_ERROR))
    d.tick()
    assert events[:3] == [("commit", True), ("meldung", True), ("loeschen", True)]
    assert creation.state().encoding_jobs == {} and creation.part_files() == [] and len(creation.state_now()["discarded"]) == 1


def test_crash_after_step_one_the_discarding_without_message(creation, monkeypatch):
    k = creation.job()
    d = creation.service()
    error_while_encoding(monkeypatch, FfmpegError(ErrorCode.FFMPEG_ERROR))
    original = encoding_service.Snapshot.save
    counter = []

    def dies(self):
        counter.append(1)
        if len(counter) == 2:  # 1: set attempt, 2: report after the state commit
            raise SystemExit("Absturz")
        return original(self)

    monkeypatch.setattr(encoding_service.Snapshot, "save", dies)
    with pytest.raises(SystemExit):
        d.tick()
    monkeypatch.setattr(encoding_service.Snapshot, "save", original)
    crash(creation, d)
    assert creation.state().encoding_jobs == {}
    assert creation.state_now()["discarded"] == []  # no false exit-1 report
    d2 = creation.service()
    d2.tick()  # open attempt belongs to a vanished job: silently discarded
    state_now = creation.state_now()
    assert state_now["attempt"] is None and state_now["discarded"] == [] and state_now["failures"] == {}


def test_crash_after_step_two_free_raw_file(creation, monkeypatch):
    k = creation.job()
    d = creation.service()
    error_while_encoding(monkeypatch, FfmpegError(ErrorCode.FFMPEG_ERROR))

    def crash(*a, **kw):
        raise SystemExit("Absturz")

    monkeypatch.setattr(d.storage, "delete_part", crash)
    with pytest.raises(SystemExit):
        d.tick()
    assert creation.state().parts == {} and creation.part_files() == [f"{k}.part"]
    assert len(creation.state_now()["discarded"]) == 1


def test_ffmpeg_error_on_changed_input_is_raw_source_changed(creation, monkeypatch):
    k = creation.job()
    part = creation.root / "state/parts" / f"{k}.part"

    @contextmanager
    def changes_and_fails(*a, **kw):
        part.write_bytes(b"anders")
        raise FfmpegError(ErrorCode.FFMPEG_ERROR)
        yield

    monkeypatch.setattr(encoding_service, "encode_stream", changes_and_fails)
    creation.service().tick()
    assert k in creation.state().encoding_jobs and creation.state_now()["discarded"] == []
    assert creation.state_now()["retries"][k]["error"] == "raw_source_changed"


# reports without displacement (N-9) and reported marker (N-6)

def test_retries_a_entry_per_job_discard_stays(creation):
    k = creation.job()
    v = creation.job(since="2026-11-03T08:00:00.000000Z", destination=DESTINATION.replace("video", "v"), course=5, cmid=9)
    d = creation.service()
    snapshot = creation.state()
    d._discard(v, snapshot.encoding_jobs[v], ErrorCode.FFMPEG_ERROR)
    job = creation.state().encoding_jobs[k]
    save = d.state_now.save
    d.state_now.save = lambda: None  # save 5000 fsyncs; the content is written once at the end
    for i in range(5000):
        with d.state_now:
            d.state_now.payload["failures"].pop(k, None)
        d._failure(k, job, encoding_service._Failure(ErrorCode.ENCODING_CRASH, "interruption"))
    save()
    state_now = creation.state_now()
    assert list(state_now["retries"]) == [k] and state_now["retries"][k]["count"] == 5000
    assert [m["job"] for m in state_now["discarded"]] == [v]


def test_discards_covered_by_marker_drop_out(creation):
    d = creation.service()
    with d.state_now:
        epoch = d.state_now.payload["epoch"]
        d.state_now.payload["discarded"] = [
            {"number": n, "job": f"{n:016x}", "course": course, "cmid": None, "error": "ffmpeg_error", "time": TIME}
            for n, course in ((1, 1), (2, 2), (3, 1))]
        d.state_now.payload["next_number"] = 4
    d.state_now.save()
    s = creation.state()
    s.encoding_reports = {"1": {"epoch": epoch, "number": 1}, "2": {"epoch": "f" * 32, "number": 9}}
    save(creation.storage, s)
    d.tick()
    assert [m["number"] for m in creation.state_now()["discarded"]] == [2, 3]


def test_over_1000_unreported_oldest_falls_out(creation):
    d = creation.service()
    with d.state_now:
        d.state_now.payload["discarded"] = [
            {"number": n, "job": f"{n:016x}", "course": 1, "cmid": None, "error": "ffmpeg_error", "time": TIME}
            for n in range(1, 1002)]
        d.state_now.payload["next_number"] = 1002
    d.state_now.save()
    d.tick()
    assert [m["number"] for m in creation.state_now()["discarded"]] == list(range(2, 1002))
    (z,) = creation.steps("service_error")
    assert z["count"] == 1


# M14 service log

def test_service_log_only_allowlist(creation):
    creation.job()
    creation.job(since="2026-11-03T09:10:00.000000Z", destination=DESTINATION.replace("video", "zwei"))
    d = creation.service()
    d.tick()
    creation.fake.configure(mode="exit")
    d.tick()
    d.terminate()
    (file,) = (creation.root / "logs").iterdir()
    assert file.name.startswith("encoding-") and file.name.endswith("Z.log")
    lines = creation.log_lines()
    assert not any(z.get("error") == "log_field_inadmissible" for z in lines)
    assert {z.get("step") for z in lines} >= {"service_start", "job_start", "ffmpeg", "job_taken_over",
                                                  "job_discarded", "service_end"}
    assert all("source" not in z for z in lines)


def test_service_state_with_old_code_starts_new_epoch_ec11(creation):
    """Plan english-contracts EC11 (D78): a service state with an old error code counts as missing."""
    d = creation.service()
    with d.state_now:
        epoch = d.state_now.payload["epoch"]
    d.state_now.save()
    d.terminate()
    path = creation.root / "state" / "encoding-service.json"
    payload = json.loads(path.read_text())
    payload["discarded"] = [{"number": 1, "job": "a" * 16, "course": 1, "cmid": None, "error": "ffmpeg_fehler",
                             "time": TIME}]
    path.write_text(json.dumps(payload))
    assert load_service_state(creation.storage) is None
    creation.job()
    d = creation.service()
    assert d.tick() == 0
    assert creation.state_now()["epoch"] != epoch
    assert creation.state().encoding_jobs == {}


def test_old_mount_path_stops_before_the_log(root_main, monkeypatch, capsys, tmp_path):
    """Plan repo-layout §9.3 (RL13): exit 4 old_mount_path before lock and log; a missing path starts normally."""
    from upb_sync_core import run

    old = tmp_path / "old-mount"
    monkeypatch.setattr(run, "OLD_MOUNT_PATH", old)
    old.mkdir()
    assert encoding_service.main([]) == 4
    err = capsys.readouterr().err
    assert "error=old_mount_path" in err and str(old) not in err
    assert not list((root_main / "logs").glob("*.log")) and not (root_main / "state/.encoding-service.lock").exists()
    old.rmdir()
    monkeypatch.setattr(encoding_service.Service, "start", lambda self: None)
    monkeypatch.setattr(encoding_service.Service, "run", lambda self: 0)
    monkeypatch.setattr(encoding_service.Service, "terminate", lambda self: None)
    assert encoding_service.main([]) == 0


# Plan readability §8.4 (RD9): the service migrates its own state and waits for a pending storage migration

OLD = {"version": 1, "epoche": "e" * 32, "naechste_nr": 5, "herzschlag": TIME, "versuch": None, "fehlschlaege": {
    "a" * 16: {"quellinhalt_sha256": "1" * 64, "seit": TIME, "anzahl": 2}},
    "verworfen": [{"nr": 4, "auftrag": "b" * 16, "kurs": 980011, "cmid": None, "fehler": "ffmpeg_error", "zeit": TIME}],
    "wiederholungen": {"c" * 16: {"nr": 3, "kurs": 980011, "cmid": 106, "fehler": "encoding_crash", "anzahl": 1,
                                   "zuletzt": TIME}}}


def test_old_service_state_migrated_at_start(creation):
    old = creation.root / "state/kodierdienst.json"
    old.write_text(json.dumps(OLD))
    (creation.root / "state/.kodierdienst.sperre").write_text("")
    creation.service()
    new = creation.state_now()
    assert new["version"] == 2 and new["epoch"] == "e" * 32 and new["next_number"] == 5
    assert new["discarded"] == [{"number": 4, "job": "b" * 16, "course": 980011, "cmid": None, "error": "ffmpeg_error",
                                 "time": TIME}]
    assert new["failures"] == {"a" * 16: {"source_content_sha256": "1" * 64, "since": TIME, "count": 2}}
    assert new["retries"]["c" * 16]["last"] == TIME
    assert not old.exists() and not (creation.root / "state/.kodierdienst.sperre").exists()
    assert len(creation.steps("service_state_migrated")) == 1


def test_invalid_old_service_state_starts_a_new_epoch(creation):
    (creation.root / "state/kodierdienst.json").write_text(json.dumps({**OLD, "epoche": "x"}))
    creation.service()
    assert creation.state_now()["epoch"] != "e" * 32 and not creation.steps("service_state_migrated")
    assert not (creation.root / "state/kodierdienst.json").exists()  # review F8: no stale old file stays


@pytest.mark.parametrize("pending", ["journal", "state_v1"])
def test_pending_storage_migration_no_takeover_no_error_count(creation, pending):
    k = creation.job()
    if pending == "journal":
        (creation.root / "state/migration.json").write_text("{}")
    else:
        raw = json.loads((creation.root / "state/state.json").read_text())
        (creation.root / "state/state.json").write_text(json.dumps({**raw, "version": 1}))
    d = creation.service()
    assert d.tick() == encoding_service.TICK and d.tick() == encoding_service.TICK
    assert len(creation.steps("migration_pending")) == 1
    assert all(z["level"] == "info" and "error" not in z for z in creation.steps("migration_pending"))
    assert not creation.steps("service_error") and creation.part_files() == [f"{k}.part"]


def test_pending_placement_no_takeover_until_the_sync_recovered(creation):
    """Review round 6, N6: after a hard kill during a placement the job targets in state.json can be stale; the
    service waits like for a pending migration until the next sync recovered and removed the journal."""
    k = creation.job()
    journal = creation.root / "state/placement.json"
    journal.write_text("{}")
    d = creation.service()
    assert d.tick() == encoding_service.TICK and d.tick() == encoding_service.TICK
    assert len(creation.steps("placement_pending")) == 1
    assert all(z["level"] == "info" and "error" not in z for z in creation.steps("placement_pending"))
    assert not creation.steps("service_error") and creation.part_files() == [f"{k}.part"]
    assert k in creation.state().encoding_jobs
    journal.unlink()
    assert d.tick() == 0 and creation.state().encoding_jobs == {}


# Work file below state/encoding-work/ (plan user-decisions §6b, D159; UD18–UD22)

WORK = "state/encoding-work"


def _work_files(creation):
    folder = creation.root / WORK
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


class Free:
    """`os.statvfs` of the service with a chosen free space per call (bytes); records whether the work file existed."""

    def __init__(self, creation, monkeypatch, *values):
        self.creation, self.values, self.calls = creation, list(values), []
        real = os.statvfs

        def statvfs(path):
            self.calls.append((str(path), _work_files(creation)))
            free = self.values.pop(0) if len(self.values) > 1 else self.values[0]
            result = real(path)
            return os.statvfs_result((result.f_bsize, 1, result.f_blocks, free, free, *tuple(result)[5:]))

        monkeypatch.setattr(encoding_service.os, "statvfs", statvfs)


MiB = 1 << 20


def test_start_removes_work_leftovers_and_counts_foreign_ud20(creation):
    folder = creation.root / WORK
    folder.mkdir()
    (folder / "ffmpeg-0123456789abcdef.mp4").write_bytes(b"halb")
    (folder / "fremd.txt").write_bytes(b"Nutzer")
    creation.service()
    assert _work_files(creation) == ["fremd.txt"]
    assert creation.steps("encoding_work_foreign")[0]["count"] == 1


def test_work_file_only_below_state_never_renamed_into_data_ud19(creation, monkeypatch):
    from upb_sync_core.storage import storage as storage_module
    renames = []
    original = storage_module.rename_noreplace
    monkeypatch.setattr(storage_module, "rename_noreplace", lambda a, b: renames.append((a, b)) or original(a, b))
    replace = storage_module.os.replace
    monkeypatch.setattr(storage_module.os, "replace", lambda a, b: renames.append((a, b)) or replace(a, b))
    k = creation.job()
    d = creation.service()
    assert d.tick() == 0
    (start,) = creation.fake.starts()
    work = [f for f in start["fds"] if f"/{WORK}/" in f]
    assert len(work) == 1 and re.fullmatch(r".*/ffmpeg-[0-9a-f]{16}\.mp4", work[0])
    assert not any(f"{creation.root}/data" in f for f in start["fds"])
    assert start["args"][-1].startswith("/dev/fd/")
    assert all(Path(b).relative_to(creation.root).parts[0] == Path(a).relative_to(creation.root).parts[0]
               for a, b in renames)  # never a rename between state/ and data/
    assert any(Path(a).name.startswith(".tmp-") and Path(b) == creation.root / DESTINATION for a, b in renames)
    assert _work_files(creation) == [] and k not in creation.state().encoding_jobs


@pytest.mark.parametrize("case", ["exit", "muell", "signal"])
def test_work_file_gone_after_error_or_signal_ud18(creation, case):
    creation.job()
    d = creation.service()
    if case == "signal":
        creation.fake.configure(sleep=0.5)
        threading.Timer(0.2, d.stop.set).start()
        with pytest.raises(encoding_service.Ended):
            d.tick()
    else:
        creation.fake.configure(mode=case)
        d.tick()
    assert _work_files(creation) == []


def test_state_full_before_the_start_waits_and_never_discards_ud21(creation, monkeypatch):
    """F5: too little room below state/ → no ffmpeg, `storage_write_error`/`state_full` with spacing 1, 2, 4 … 60
    min, logged once per level; ten times in a row → never discarded, no D63 count, raw files stay."""
    k = creation.job()
    Free(creation, monkeypatch, 10 * MiB)
    d = creation.service()
    waits = []
    for _ in range(10):
        d.tick()
        assert creation.fake.starts() == []
        until = d._not_before[k][1]
        waits.append(int((until - creation.time_of_day.now).total_seconds()))
        assert d.tick() == encoding_service.TICK  # still waiting
        creation.time_of_day.now = until
    assert waits == [60, 120, 240, 480, 960, 1920, 3600, 3600, 3600, 3600]
    lines = [z for z in creation.log_lines() if z.get("comparison") == "state_full"]
    assert len(lines) == 7 and all(z["level"] == "warning" and z["error"] == "storage_write_error" for z in lines)
    assert k in creation.state().encoding_jobs and creation.part_files() and not creation.steps("job_discarded")
    assert creation.state_now()["failures"] == {} and creation.state_now()["discarded"] == []


def test_ffmpeg_error_with_low_space_is_state_full_measured_before_the_cleanup_ud21(creation, monkeypatch):
    k = creation.job()
    creation.fake.configure(mode="exit")
    free = Free(creation, monkeypatch, 10 << 30, 100 * MiB)
    d = creation.service()
    d.tick()
    assert len(creation.fake.starts()) == 1
    assert free.calls[1][1] and free.calls[1][1][0].startswith("ffmpeg-")  # measured while the work file exists
    assert _work_files(creation) == []
    assert [z["comparison"] for z in creation.log_lines() if z.get("error") == "storage_write_error"] == ["state_full"]
    assert k in creation.state().encoding_jobs and not creation.steps("job_discarded")
    assert creation.state_now()["failures"] == {}


def test_ffmpeg_error_with_enough_space_is_ffmpeg_error_ud21(creation, monkeypatch):
    k = creation.job()
    creation.fake.configure(mode="exit")
    Free(creation, monkeypatch, 10 << 30)
    d = creation.service()
    d.tick()
    assert k not in creation.state().encoding_jobs
    assert creation.steps("job_discarded")[-1]["error"] == "ffmpeg_error"


def test_enospc_at_the_takeover_keeps_the_old_version_without_temp_ud21(creation, monkeypatch):
    destination, old = _with_old_destination(creation)
    creation.job()
    d = creation.service()
    full_under_data(monkeypatch, d)
    d.tick()
    assert destination.read_bytes() == b"alte fassung"
    assert not [p for p in (creation.root / "data").rglob(".tmp-*")] and _work_files(creation) == []
    assert any(z.get("error") == "storage_write_error" and z.get("comparison") != "state_full"
               for z in creation.log_lines())


def test_video_max_mib_has_no_effect_ud22(root_main, monkeypatch):
    monkeypatch.setenv("VIDEO_MAX_MIB", "viel")
    started = []
    monkeypatch.setattr(encoding_service.Service, "start", lambda self: None)
    monkeypatch.setattr(encoding_service.Service, "run", lambda self: started.append(1) or 0)
    monkeypatch.setattr(encoding_service.Service, "terminate", lambda self: None)
    assert encoding_service.main([]) == 0 and started == [1]


def test_service_state_with_video_too_large_starts_a_new_epoch_ud22(creation):
    """D78: a reported discard `video_too_large` makes the old service state invalid; open jobs stay."""
    state_now = status.newer_service_state()
    epoch = state_now["epoch"]
    state_now["discarded"] = [{"number": 1, "job": "a" * 16, "course": 980011, "cmid": 106, "error": "video_too_large",
                               "time": TIME}]
    state_now["next_number"] = 2
    (creation.root / "state" / status.SERVICE_FILE).write_text(json.dumps(state_now))
    k = creation.job()
    creation.service()
    assert creation.state_now()["epoch"] != epoch and creation.state_now()["discarded"] == []
    assert k in creation.state().encoding_jobs


@pytest.mark.parametrize("error", [errno.ENOSPC, errno.EACCES])
def test_work_file_open_failure_never_counts_toward_d63_ud_r3(creation, monkeypatch, error):
    """Code review round 1, UD-R3 (Codex repro): opening the work file fails three times in a row. That is no crash
    and no D63 failure: no attempt marker stays open, the job is not discarded, the next start succeeds."""
    k = creation.job()
    d = creation.service()
    calls, fail = [], [True]
    real = d.storage.open_work_file

    def failing():
        calls.append(1)
        if fail[0]:
            raise OSError(error, os.strerror(error))
        return real()

    monkeypatch.setattr(d.storage, "open_work_file", failing)
    for _ in range(3):
        d.tick()
        assert creation.state_now()["attempt"] is None
        creation.time_of_day.now += timedelta(hours=1)
    crash(creation, d)
    d2 = creation.service()  # a restart reads the saved state: no open attempt → no encoding_crash
    monkeypatch.setattr(d2.storage, "open_work_file", failing)
    d2.tick()
    assert len(calls) == 4 and creation.fake.starts() == []
    assert k in creation.state().encoding_jobs and not creation.steps("job_discarded")
    assert creation.state_now()["failures"] == {} and not any(
        z.get("error") == "encoding_crash" for z in creation.log_lines())
    comparison = "state_full" if error == errno.ENOSPC else "work_file"
    assert [z["comparison"] for z in creation.log_lines() if z.get("error") == "storage_write_error"][:1] == [comparison]
    fail[0] = False
    creation.time_of_day.now += timedelta(hours=1)
    assert d2.tick() == 0 and k not in creation.state().encoding_jobs


def test_marker_save_failure_after_the_open_leaks_no_work_file_ud_r4(creation, monkeypatch):
    """Code review round 2, UD-R4: ENOSPC while saving the attempt marker right after the work file opened: the work
    file goes and its descriptor is closed (the error itself ends the tick as a service error)."""
    creation.job()
    d = creation.service()
    save = d.state_now.save

    def failing():
        with d.state_now as payload:
            marked = payload["attempt"] is not None
        if marked:
            raise OSError(errno.ENOSPC, "synthetisch")
        return save()

    monkeypatch.setattr(d.state_now, "save", failing)
    with pytest.raises(OSError):
        d.tick()
    assert _work_files(creation) == [] and creation.fake.starts() == []
    assert not any("/encoding-work/" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())


# DEL3 (plan deletion §3.6, DS-R7): recipients of a job that the deletion phase of the sync removes, against the
# takeover of this service

from upb_sync import deletion as deletion_phase  # noqa: E402
from upb_sync.deletion import CourseReading, Readings  # noqa: E402
from upb_sync_core.run import Area, AreaStatus  # noqa: E402
from helpers.kills import Injector, Killed, injected  # noqa: E402

MAIN = "data/WS2026-27/kurs__980011/youtube__AbCdEfGhIj0.mp4"
COPY = "data/WS2026-27/zwei__2/youtube__AbCdEfGhIj0.mp4"
COURSE_PATHS = {980011: "data/WS2026-27/kurs__980011", 2: "data/WS2026-27/zwei__2"}


def _two_recipients(creation):
    s = creation.state()
    for course, path in COURSE_PATHS.items():
        s.manifest["courses"][str(course)] = {"path": path, "semester": "WS2026-27", "shortname": "k",
                                              "fullname": "k", "url": "u"}
        for metric in ("files", "sections", "activities"):
            s.health[f"panda:course:{course}:{metric}"] = 0
    save(creation.storage, s)
    return creation.job(destination=MAIN, source_path="youtube/AbCdEfGhIj0",
                        unparsed=(creation.clips["video"].read_bytes(), creation.clips["audio"].read_bytes()),
                        copies=[{"target": COPY, "course": 2, "cmid": 7}])


def _vanish(creation, *courses):
    """The deletion phase of a full run in which the video is gone from `courses` (and seen in the others)."""
    readings = {c: CourseReading(c, True, frozenset(), frozenset(),
                                 frozenset() if c in courses else frozenset({MAIN if c == 980011 else COPY}),
                                 frozenset(), frozenset(), {"files": 0, "sections": 0, "activities": 0})
                for c in COURSE_PATHS}
    areas = [Area(f"panda:course:{c}", AreaStatus.COMPLETE) for c in COURSE_PATHS]
    deletion_phase.run(creation.storage, creation.log, areas, Readings(courses=readings), "full")


def test_vanished_copy_leaves_the_job_and_the_takeover_writes_only_the_main_target_del3(creation):
    k = _two_recipients(creation)
    raw = creation.part_files()
    _vanish(creation, 2)
    s = creation.state()
    assert s.encoding_jobs[k]["copies"] == [] and set(s.encoding_jobs[k]["inputs"]) <= set(s.parts)
    assert creation.part_files() == raw
    creation.service().tick()
    assert (creation.root / MAIN).is_file() and not (creation.root / COPY).exists()
    assert {e.local_path for e in creation.state().files} == {MAIN}


def test_vanished_main_target_promotes_the_copy_del3(creation):
    k = _two_recipients(creation)
    raw = creation.part_files()
    _vanish(creation, 980011)
    s = creation.state()
    job = s.encoding_jobs[k]
    assert [s.parts[i]["target"] for i in job["inputs"]] == [COPY, COPY]  # also the audio input
    assert job["copies"] == [] and (job["course"], job["cmid"]) == (2, 7) and creation.part_files() == raw
    creation.service().tick()
    assert (creation.root / COPY).is_file() and not (creation.root / MAIN).exists()
    assert {e.local_path for e in creation.state().files} == {COPY} and not creation.steps("job_discarded")


def test_all_recipients_vanished_drop_job_parts_and_raw_files_del3(creation):
    _two_recipients(creation)
    _vanish(creation, 980011, 2)
    s = creation.state()
    assert s.encoding_jobs == {} and s.parts == {} and creation.part_files() == []
    assert creation.service().tick() == encoding_service.TICK  # nothing to take over


@pytest.mark.parametrize("gone, written, discarded", [((2,), {MAIN}, False), ((980011,), {COPY}, False),
                                                      ((980011, 2), set(), True)])
def test_running_encoding_takes_over_to_the_remaining_recipients_del3(creation, monkeypatch, gone, written,
                                                                       discarded):
    _two_recipients(creation)
    d = creation.service()
    intervention(monkeypatch, lambda: _vanish(creation, *gone))  # the sync runs while ffmpeg encodes
    d.tick()
    assert {p for p in (MAIN, COPY) if (creation.root / p).exists()} == written
    assert {e.local_path for e in creation.state().files} == written
    lines = creation.steps("job_discarded")
    assert bool(lines) is discarded and all(z["comparison"] == "job_changed" for z in lines)


def test_kill_of_the_sync_before_its_save_then_takeover_then_the_next_run_deletes_again_del3(creation, monkeypatch):
    _two_recipients(creation)
    with injected(monkeypatch, Injector(at=1, only={"create"})):  # the state save never happens
        with pytest.raises(Killed):
            _vanish(creation, 980011)
    creation.service().tick()  # takes over to the old main target, too
    assert (creation.root / MAIN).is_file()
    _vanish(creation, 980011)
    assert not (creation.root / MAIN).exists() and (creation.root / COPY).is_file()
    assert {e.local_path for e in creation.state().files} == {COPY}
