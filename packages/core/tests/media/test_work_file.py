"""ffmpeg writes into a work file below state/encoding-work/ instead of a memfd (plan user-decisions §6b, D159;
UD18, UD20, UD22)."""

import io
import os
import re
import subprocess
from pathlib import Path

import pytest

from upb_sync_core.net.subprocesses import FfmpegError, call, ffmpeg_stream
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage.storage import PathInvalid, Storage

GiB = 1 << 30
WORK = re.compile(r"ffmpeg-[0-9a-f]{16}\.mp4")


@pytest.fixture
def storage(tmp_path):
    for name in ("data", "state", "logs"):
        (tmp_path / name).mkdir()
    register = SecretRegister()
    log = Log.open_in(tmp_path / "logs", register, strict=True, stderr=io.StringIO())
    yield Storage(tmp_path, register, log)
    log.close()


def _lines(root):
    (file,) = (root / "logs").glob("*.log")
    import json
    return [json.loads(z) for z in file.read_text().splitlines()]


def test_open_work_file_below_state_exclusive_0600(storage):
    path, fd = storage.open_work_file()
    try:
        assert path.parent == storage.root / "state" / "encoding-work" and WORK.fullmatch(path.name)
        assert os.stat(path).st_mode & 0o777 == 0o600 and os.fstat(fd).st_size == 0
        os.write(fd, b"x")
        assert path.read_bytes() == b"x"
        second, fd2 = storage.open_work_file()
        os.close(fd2)
        assert second != path
    finally:
        os.close(fd)
    storage.remove_work_file(path)
    assert not path.exists() and second.exists()


def test_work_folder_symlink_is_rejected(storage, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (storage.root / "state" / "encoding-work").symlink_to(elsewhere)
    with pytest.raises(PathInvalid):
        storage.open_work_file()
    assert list(elsewhere.iterdir()) == []


def test_remove_work_file_only_that_name(storage):
    folder = storage.root / "state" / "encoding-work"
    folder.mkdir()
    for name in ("fremd.mp4", "ffmpeg-0123.mp4"):
        (folder / name).write_bytes(b"x")
        with pytest.raises(PathInvalid):
            storage.remove_work_file(folder / name)
    with pytest.raises(PathInvalid):
        storage.remove_work_file(storage.root / "data" / "ffmpeg-0123456789abcdef.mp4")
    assert sorted(p.name for p in folder.iterdir()) == ["ffmpeg-0123.mp4", "fremd.mp4"]


def test_leftovers_go_foreign_entries_stay_and_are_counted(storage, tmp_path):
    """UD20: regular `ffmpeg-<16 hex>.mp4` go; a foreign file, a symlink (target untouched) and a subfolder stay and
    are counted (`encoding_work_foreign`)."""
    folder = storage.root / "state" / "encoding-work"
    folder.mkdir()
    (folder / "ffmpeg-0123456789abcdef.mp4").write_bytes(b"halb")
    (folder / "ffmpeg-fedcba9876543210.mp4").write_bytes(b"")
    (folder / "fremd.txt").write_bytes(b"Nutzer")
    (folder / "ffmpeg-0123456789ABCDEF.mp4").write_bytes(b"gross")
    target = tmp_path / "ziel.mp4"
    target.write_bytes(b"Ziel")
    (folder / "ffmpeg-1111111111111111.mp4").symlink_to(target)
    (folder / "ffmpeg-2222222222222222.mp4").mkdir()
    assert storage.remove_work_leftovers() == 2
    assert sorted(p.name for p in folder.iterdir()) == [
        "ffmpeg-0123456789ABCDEF.mp4", "ffmpeg-1111111111111111.mp4", "ffmpeg-2222222222222222.mp4", "fremd.txt"]
    assert target.read_bytes() == b"Ziel"
    storage._log.close()
    (line,) = [z for z in _lines(storage.root) if z.get("step") == "encoding_work_foreign"]
    assert line["count"] == 4


def test_leftovers_without_folder_are_nothing(storage):
    assert storage.remove_work_leftovers() == 0
    assert not (storage.root / "state" / "encoding-work").exists()


def _fake(monkeypatch, code, children):
    original = subprocess.Popen

    def fake(args, **kw):
        fd = kw["pass_fds"][0]
        p = original(["/usr/bin/python3", "-c", code.replace("FD", str(fd))], **kw)
        children.append((p, args, fd))
        return p

    monkeypatch.setattr(subprocess, "Popen", fake)


@pytest.mark.parametrize("mode,expected", [("still", ErrorCode.FFMPEG_TIMEOUT), ("error", ErrorCode.FFMPEG_ERROR)])
def test_timeout_and_error_end_the_process(storage, monkeypatch, mode, expected):
    children = []
    code = {"still": "import time;time.sleep(5)",
            "error": 'import os;os.write(FD,b"Teilausgabe");raise SystemExit(1)'}[mode]
    _fake(monkeypatch, code, children)
    r = storage._register
    a = call("ffmpeg", str(storage.root / "data" / "ein.mp4"), r, (storage.root,))
    path, fd = storage.open_work_file()
    try:
        with pytest.raises(FfmpegError) as e:
            with ffmpeg_stream(a, storage._log, r, (storage.root,), work_fd=fd, timeout=0.3) as stream:
                list(stream)
    finally:
        os.close(fd)
    assert e.value.error == expected
    for p, _, _ in children:
        with pytest.raises(ProcessLookupError):
            os.kill(p.pid, 0)


def test_no_size_limit_and_truncated_before_the_start(storage, monkeypatch):
    """UD22: an output above 2 GiB (sparse) ends normally; old bytes in the work file are cut away first."""
    children = []
    _fake(monkeypatch, f"import os;os.lseek(FD,{2 * GiB + 5},0);os.write(FD,b'ende')", children)
    r = storage._register
    a = call("ffmpeg", str(storage.root / "data" / "ein.mp4"), r, (storage.root,))
    path, fd = storage.open_work_file()
    os.write(fd, b"alter Inhalt" * 100)
    try:
        with ffmpeg_stream(a, storage._log, r, (storage.root,), work_fd=fd) as stream:
            assert os.fstat(fd).st_size == 2 * GiB + 9
            stream.seek(0)
            assert stream.read(12) == b"\0" * 12  # no old byte left
            stream.seek(2 * GiB + 5)
            assert stream.read() == b"ende"
    finally:
        os.close(fd)
        storage.remove_work_file(path)
    (_, args, child_fd) = children[0]
    assert args[-1] == f"/dev/fd/{child_fd}" and child_fd == fd


def test_no_memfd_and_no_size_parameter():
    import inspect
    import upb_sync_core.net.subprocesses as module
    assert "max_bytes" not in inspect.signature(ffmpeg_stream).parameters
    assert "work_fd" in inspect.signature(ffmpeg_stream).parameters
    assert "memfd_create" not in Path(module.__file__).read_text()
    assert not hasattr(ErrorCode, "VIDEO_TOO_LARGE")
