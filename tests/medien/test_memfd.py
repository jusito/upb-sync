import io
import os
import subprocess
import pytest
from panda_sync.netz.unterprozess import aufruf, ffmpeg_strom, FfmpegFehler
from panda_sync.geheim.register import SecretRegister
from panda_sync.ausgabe.log import Log
from panda_sync.ausgabe.fehler import Fehler


@pytest.mark.parametrize(
    "modus,erwartet",
    [
        ("schnell", Fehler.VIDEO_ZU_GROSS),
        ("langsam", Fehler.VIDEO_ZU_GROSS),
        ("still", Fehler.FFMPEG_TIMEOUT),
        ("fehler", Fehler.FFMPEG_FEHLER),
    ],
)
def test_memfd_grenzen_und_cleanup(tmp_path, monkeypatch, modus, erwartet):
    r = SecretRegister()
    log = Log.oeffne(tmp_path / "logs", r, streng=True, stderr=io.StringIO())
    original = subprocess.Popen
    kinder = []

    def fake(args, **kw):
        fd = kw["pass_fds"][0]
        code = {
            "schnell": f"import os;os.write({fd},b'x'*200000)",
            "langsam": f"import os,time;os.write({fd},b'x'*200000);time.sleep(5)",
            "still": "import time;time.sleep(5)",
            "fehler": f'import os;os.write({fd},b"Teilausgabe");raise SystemExit(1)',
        }[modus]
        p = original(["/usr/bin/python3", "-c", code], **kw)
        kinder.append(p)
        return p

    monkeypatch.setattr(subprocess, "Popen", fake)
    a = aufruf("ffmpeg", str(tmp_path / "ein.mp4"), r, (tmp_path,))
    with pytest.raises(FfmpegFehler) as e:
        with ffmpeg_strom(a, log, r, (tmp_path,), timeout=0.1, max_bytes=100000) as stuecke:
            list(stuecke)
    assert e.value.fehler == erwartet
    for p in kinder:
        with pytest.raises(ProcessLookupError):
            os.kill(p.pid, 0)
    assert not any(
        "memfd:panda-ffmpeg" in os.readlink(p)
        for p in __import__("pathlib").Path("/proc/self/fd").iterdir()
        if p.exists()
    )
    log.schliessen()


def test_erneute_pruefung_nach_memfd_erzeugung(tmp_path, monkeypatch):
    from panda_sync.netz.unterprozess import UnterprozessAbgelehnt

    r = SecretRegister()
    log = Log.oeffne(tmp_path / "logs", r, streng=True, stderr=io.StringIO())
    a = aufruf("ffmpeg", str(tmp_path / "ein"), r, (tmp_path,), audio_eingabe=str(tmp_path / "audio"))
    original = os.memfd_create
    fds = []

    def veraendert(*args):
        fd = original(*args)
        fds.append(fd)
        object.__setattr__(a, "audio_eingabe", "https://example.org/audio")
        return fd

    monkeypatch.setattr(os, "memfd_create", veraendert)

    def verboten(*args, **kw):
        raise AssertionError("Prozess gestartet")

    monkeypatch.setattr(subprocess, "Popen", verboten)
    with pytest.raises(UnterprozessAbgelehnt):
        with ffmpeg_strom(a, log, r, (tmp_path,)):
            pass
    for fd in fds:
        with pytest.raises(OSError):
            os.fstat(fd)
    log.schliessen()
