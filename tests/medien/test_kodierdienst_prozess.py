"""Kodierdienst als Prozess (Plan Medien-zweistufig §5, §6.2; M10, M12): Sperren, SIGTERM, SIGKILL."""

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from panda_sync.ablage import sperre
from panda_sync.ablage.state import State, lade, lade_dienststand, speichere
from panda_sync.medien.kodierung import quellinhalt

ZEIT = "2026-11-03T09:00:00.000000Z"
START = ("import sys; import panda_sync.medien.kodierdienst as k; k.TAKT = 0.2; k.HERZSCHLAG = 0.2; "
         "sys.exit(k.main(sys.argv[1:]))")


class _Ablage:
    def __init__(self, wurzel):
        import io
        from panda_sync.ablage.ablage import Ablage
        from panda_sync.ausgabe.log import Log
        from panda_sync.geheim.register import SecretRegister

        r = SecretRegister()
        self.ablage = Ablage(wurzel, r, Log.nur_stderr(r, streng=True, stderr=io.StringIO()))


@pytest.fixture
def wurzel(tmp_path):
    for name in ("data", "logs", "state"):
        (tmp_path / name).mkdir()
    return tmp_path


def auftrag(wurzel, roh: bytes, ziel: str, seit=ZEIT) -> str:
    a = _Ablage(wurzel).ablage
    s = lade(a)
    k = hashlib.sha256(f"{ziel}{seit}".encode()).hexdigest()[:16]
    (wurzel / "state/teile").mkdir(exist_ok=True)
    (wurzel / "state/teile" / f"{k}.teil").write_bytes(roh)
    sha = hashlib.sha256(roh).hexdigest()
    s.teile[k] = {"quellidentitaet": "2" * 64, "quellpfad": "vimp/m106", "ziel": ziel, "etag": None,
                  "gesamt": len(roh), "laenge": len(roh), "vollstaendig": True, "sha256": sha,
                  "version": {"etag": None, "groesse": len(roh), "last_modified": None}}
    s.kodierung[k] = {"eingaben": [k], "quellinhalt_sha256": quellinhalt("vimp/m106", [sha]),
                      "quellpfad": "vimp/m106", "version": {"etag": None, "groesse": len(roh), "last_modified": None},
                      "quellidentitaet": "2" * 64, "spuren": [], "audio": None, "dauer": 3.0, "kurs": 980011,
                      "cmid": 106, "kopien": [], "seit": seit}
    speichere(a, s)
    return k


def starte(wurzel, fake, *argumente):
    env = {**os.environ, "PANDA_ROOT": str(wurzel), "PATH": f"{fake.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}"}
    return subprocess.Popen([sys.executable, "-c", START, *argumente], env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def warte_bis(bedingung, sekunden=30):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.05)
    raise AssertionError("Bedingung nicht erreicht")


def ende(prozess, sig=signal.SIGTERM, sekunden=20):
    if prozess.poll() is None:
        prozess.send_signal(sig)
    try:
        return prozess.wait(sekunden)
    finally:
        if prozess.poll() is None:
            prozess.kill()
            prozess.wait()


def toete_reste(fake):
    for start in fake.starts():
        try:
            os.kill(start["pid"], signal.SIGKILL)
        except ProcessLookupError:
            pass


def ist_frei(wurzel, name):
    try:
        sperre.nimm(wurzel, name, wartezeit=0).freigeben()
        return True
    except sperre.Gesperrt:
        return False


def test_zwei_dienste_streng_seriell_zweiter_wartet(wurzel, fake_ffmpeg, clips):
    roh = clips["aac"].read_bytes()
    for i in range(3):
        auftrag(wurzel, roh, f"data/kurs/v{i}.mp4", seit=f"2026-11-03T09:0{i}:00.000000Z")
    fake_ffmpeg.konfiguriere(schlaf=0.4)
    erster = starte(wurzel, fake_ffmpeg)
    try:
        warte_bis(lambda: fake_ffmpeg.starts())
        zweiter = starte(wurzel, fake_ffmpeg)
        try:
            warte_bis(lambda: lade(_Ablage(wurzel).ablage).kodierung == {})
            warte_bis(lambda: any('"dienst_wartet"' in p.read_text() for p in (wurzel / "logs").iterdir()))
            assert ende(erster) == 0
            time.sleep(0.5)  # der zweite übernimmt die Dienstsperre und findet nichts mehr
        finally:
            assert ende(zweiter) == 0
    finally:
        ende(erster)
        toete_reste(fake_ffmpeg)
    starts = fake_ffmpeg.starts()
    assert len(starts) == 3 and max(s["gleichzeitig"] for s in starts) == 1
    assert all(not any(".sperre" in fd for fd in s["fds"]) for s in starts)
    assert sorted(p.name for p in (wurzel / "data/kurs").iterdir()) == ["v0.mp4", "v1.mp4", "v2.mp4"]
    logs = sorted((wurzel / "logs").iterdir())
    assert len(logs) == 2 and all(p.name.startswith("kodierung-") for p in logs)
    wartet = sorted(sum(json.loads(z).get("schritt") == "dienst_wartet" for z in p.read_text().splitlines())
                    for p in logs)
    assert wartet == [0, 1]  # nur der zweite Dienst wartet, und meldet es einmal


def test_sigkill_waehrend_ffmpeg_gibt_sperren_frei(wurzel, fake_ffmpeg, clips):
    k = auftrag(wurzel, clips["aac"].read_bytes(), "data/kurs/v.mp4")
    fake_ffmpeg.konfiguriere(schlaf=30)
    dienst = starte(wurzel, fake_ffmpeg)
    try:
        warte_bis(lambda: fake_ffmpeg.starts())
        assert not ist_frei(wurzel, sperre.DIENST)
        ende(dienst, signal.SIGKILL)
        # Das verwaiste Fake-ffmpeg läuft weiter, hält aber keinen Sperr-Deskriptor.
        os.kill(fake_ffmpeg.starts()[0]["pid"], 0)
        assert ist_frei(wurzel, sperre.ABLAGE) and ist_frei(wurzel, sperre.DIENST)
        assert not any(".sperre" in fd for fd in fake_ffmpeg.starts()[0]["fds"])
        stand = lade_dienststand(_Ablage(wurzel).ablage)
        assert stand["versuch"]["auftrag"] == k and stand["versuch"]["abbruch"] is None
    finally:
        toete_reste(fake_ffmpeg)


def _keine_temp(wurzel):
    return not list((wurzel / "data").rglob(".tmp-*")) and not list((wurzel / "state").glob(".tmp-*"))


def test_sigterm_waehrend_ffmpeg(wurzel, fake_ffmpeg, clips):
    k = auftrag(wurzel, clips["aac"].read_bytes(), "data/kurs/v.mp4")
    vorher = (wurzel / "state/state.json").read_bytes()
    fake_ffmpeg.konfiguriere(schlaf=30)
    dienst = starte(wurzel, fake_ffmpeg)
    try:
        warte_bis(lambda: fake_ffmpeg.starts())
        assert ende(dienst) == 0
        kind = fake_ffmpeg.starts()[0]["pid"]
        with pytest.raises(ProcessLookupError):
            os.kill(kind, 0)
    finally:
        toete_reste(fake_ffmpeg)
    assert (wurzel / "state/state.json").read_bytes() == vorher
    assert _keine_temp(wurzel) and not (wurzel / "data/kurs/v.mp4").exists()
    stand = lade_dienststand(_Ablage(wurzel).ablage)
    assert stand["versuch"]["auftrag"] == k and stand["versuch"]["abbruch"] is not None
    assert stand["fehlschlaege"] == {} and stand["wiederholungen"] == {}


def test_sigterm_beim_warten_auf_ablagesperre(wurzel, fake_ffmpeg, clips):
    k = auftrag(wurzel, clips["aac"].read_bytes(), "data/kurs/v.mp4")
    vorher = (wurzel / "state/state.json").read_bytes()
    halter = sperre.nimm(wurzel)
    dienst = starte(wurzel, fake_ffmpeg)
    try:
        warte_bis(lambda: fake_ffmpeg.starts())
        time.sleep(1.0)  # fertige Ausgabe wartet auf die Sperre
        assert ende(dienst) == 0
    finally:
        halter.freigeben()
        toete_reste(fake_ffmpeg)
    assert (wurzel / "state/state.json").read_bytes() == vorher
    assert _keine_temp(wurzel) and not (wurzel / "data/kurs/v.mp4").exists()
    stand = lade_dienststand(_Ablage(wurzel).ablage)
    assert stand["versuch"]["auftrag"] == k and stand["versuch"]["abbruch"] is not None
    assert stand["fehlschlaege"] == {}


def test_argument_exit_4_ohne_logdatei(wurzel, fake_ffmpeg):
    p = starte(wurzel, fake_ffmpeg, "irgendwas")
    assert p.wait(30) == 4
    assert list((wurzel / "logs").iterdir()) == []
