import io
import os
import subprocess
import pytest
from upb_sync_core.net.subprocesses import call, ffmpeg_stream, FfmpegError
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.output.log import Log
from upb_sync_core.output.errors import ErrorCode


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("schnell", ErrorCode.VIDEO_TOO_LARGE),
        ("langsam", ErrorCode.VIDEO_TOO_LARGE),
        ("still", ErrorCode.FFMPEG_TIMEOUT),
        ("fehler", ErrorCode.FFMPEG_ERROR),
    ],
)
def test_memfd_boundaries_and_cleanup(tmp_path, monkeypatch, mode, expected):
    r = SecretRegister()
    log = Log.open_in(tmp_path / "logs", r, strict=True, stderr=io.StringIO())
    original = subprocess.Popen
    children = []

    def fake(args, **kw):
        fd = kw["pass_fds"][0]
        code = {
            "schnell": f"import os;os.write({fd},b'x'*200000)",
            "langsam": f"import os,time;os.write({fd},b'x'*200000);time.sleep(5)",
            "still": "import time;time.sleep(5)",
            "fehler": f'import os;os.write({fd},b"Teilausgabe");raise SystemExit(1)',
        }[mode]
        p = original(["/usr/bin/python3", "-c", code], **kw)
        children.append(p)
        return p

    monkeypatch.setattr(subprocess, "Popen", fake)
    a = call("ffmpeg", str(tmp_path / "ein.mp4"), r, (tmp_path,))
    with pytest.raises(FfmpegError) as e:
        with ffmpeg_stream(a, log, r, (tmp_path,), timeout=0.1, max_bytes=100000) as pieces:
            list(pieces)
    assert e.value.error == expected
    for p in children:
        with pytest.raises(ProcessLookupError):
            os.kill(p.pid, 0)
    assert not any(
        "memfd:upb-sync-ffmpeg" in os.readlink(p)
        for p in __import__("pathlib").Path("/proc/self/fd").iterdir()
        if p.exists()
    )
    log.close()


def test_recheck_after_memfd_creation(tmp_path, monkeypatch):
    from upb_sync_core.net.subprocesses import SubprocessRejected

    r = SecretRegister()
    log = Log.open_in(tmp_path / "logs", r, strict=True, stderr=io.StringIO())
    a = call("ffmpeg", str(tmp_path / "ein"), r, (tmp_path,), audio_input=str(tmp_path / "audio"))
    original = os.memfd_create
    fds = []

    def changed(*args):
        fd = original(*args)
        fds.append(fd)
        object.__setattr__(a, "audio_input", "https://example.org/audio")
        return fd

    monkeypatch.setattr(os, "memfd_create", changed)

    def forbidden(*args, **kw):
        raise AssertionError("Prozess gestartet")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    with pytest.raises(SubprocessRejected):
        with ffmpeg_stream(a, log, r, (tmp_path,)):
            pass
    for fd in fds:
        with pytest.raises(OSError):
            os.fstat(fd)
    log.close()
