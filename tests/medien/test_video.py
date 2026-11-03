import json
import subprocess
import pytest
from panda_sync.medien.video import kodiere_strom
from panda_sync.ablage.ablage import Ablage
from panda_sync.medien.mp4info import untersuche


def kodiere(quelle, ziel, ablage, register, log, **optionen):
    """Kodierdienst-Weg: geprüfter memfd, danach erst der Schreibweg der Ablage (Plan Medien-zweistufig §6.1)."""
    with kodiere_strom(quelle, ablage.wurzel, register, log, **optionen) as strom:
        ablage.schreibe_strom(ziel, strom)


@pytest.mark.parametrize("audio", ["aac", "mp3", "still"])
def test_video_echte_kodierung(netz, tmp_path, clips, audio):
    a = Ablage(tmp_path, netz.register, netz.log)
    ziel = tmp_path / "data/aus.mp4"
    # Quelle unter erlaubter Wurzel.
    quelle = tmp_path / "state/teile/ein.teil"
    a.schreibe(quelle, clips[audio].read_bytes())
    kodiere(quelle, ziel, a, netz.register, netz.log)
    i = untersuche(ziel)
    assert i.video and i.faststart and abs(i.dauer - 3) < 0.1
    assert i.aac == (audio != "still")
    data = ziel.read_bytes()
    for merkmal in (b"crf=27.0", b"subme=10", b"me=umh", b"ref=16"):
        assert merkmal in data


@pytest.mark.parametrize(
    "breite,hoehe,erwartet",
    [(1920, 1080, (1280, 720)), (320, 200, (320, 200)), (800, 1200, (480, 720)), (1600, 600, (1280, 480))],
)
def test_zielgrenze_720p_ohne_upscale(netz, tmp_path, breite, hoehe, erwartet):
    a = Ablage(tmp_path, netz.register, netz.log)
    quelle = tmp_path / "state/teile/ein.teil"
    quelle.parent.mkdir(parents=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={breite}x{hoehe}:rate=5",
            "-t",
            "0.2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-f",
            "mp4",
            "-y",
            str(quelle),
        ],
        check=True,
        capture_output=True,
    )
    ziel = tmp_path / "data/aus.mp4"
    kodiere(quelle, ziel, a, netz.register, netz.log)
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(ziel)]))
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == erwartet
    assert video["width"] % 2 == video["height"] % 2 == 0


def test_aac_bitgleich_kopiert(netz, tmp_path, clips):
    a = Ablage(tmp_path, netz.register, netz.log)
    q = tmp_path / "state/teile/ein.teil"
    a.schreibe(q, clips["aac"].read_bytes())
    ziel = tmp_path / "data/aus.mp4"
    kodiere(q, ziel, a, netz.register, netz.log)

    def md5(p):
        return subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"]
        )

    assert md5(q) == md5(ziel)


def test_getrennte_spuren(netz, tmp_path, clips):
    a = Ablage(tmp_path, netz.register, netz.log)
    v = tmp_path / "state/teile/v.teil"
    ton = tmp_path / "state/teile/a.teil"
    v.parent.mkdir(parents=True)
    for map_, pfad in (("0:v:0", v), ("0:a:0", ton)):
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(clips["aac"]),
                "-map",
                map_,
                "-c",
                "copy",
                "-f",
                "mp4",
                "-y",
                str(pfad),
            ],
            check=True,
            capture_output=True,
        )
    ziel = tmp_path / "data/aus.mp4"
    kodiere(v, ziel, a, netz.register, netz.log, audio_eingabe=ton, audio="copy")
    i = untersuche(ziel)
    assert i.video and i.aac and i.faststart


def test_abnahme_120s_dauer_keyframes_sync_sprung(netz, tmp_path):
    import re

    a = Ablage(tmp_path, netz.register, netz.log)
    q = tmp_path / "state/teile/ein.teil"
    q.parent.mkdir(parents=True)
    draw = "drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf:text='%{pts\\:hms}':x=10:y=10:fontsize=18:fontcolor=white"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x200:rate=25",
            "-f",
            "lavfi",
            "-i",
            "aevalsrc=sin(2*PI*800*t)*lt(mod(t\\,10)\\,0.15):s=48000",
            "-vf",
            draw,
            "-t",
            "120",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-f",
            "mp4",
            "-y",
            str(q),
        ],
        check=True,
        capture_output=True,
    )
    ziel = tmp_path / "data/aus.mp4"
    kodiere(q, ziel, a, netz.register, netz.log)
    assert untersuche(ziel).faststart
    info = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(ziel)])
    )
    assert abs(float(info["format"]["duration"]) - 120) < 0.5
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    t = next(s for s in info["streams"] if s["codec_type"] == "audio")
    assert v["codec_name"] == "h264" and t["codec_name"] == "aac"
    assert abs(float(v["start_time"]) - float(t["start_time"])) < 0.1
    assert abs(float(v["duration"]) - float(t["duration"])) < 0.1
    frames = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-skip_frame",
                "nokey",
                "-show_frames",
                "-show_entries",
                "frame=best_effort_timestamp_time",
                "-of",
                "json",
                str(ziel),
            ]
        )
    )["frames"]
    zeiten = [float(f["best_effort_timestamp_time"]) for f in frames]
    assert zeiten[0] == 0 and max(b - a for a, b in zip(zeiten, zeiten[1:])) <= 10
    p = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-ss",
            "60",
            "-copyts",
            "-i",
            str(ziel),
            "-map",
            "0:v:0",
            "-vf",
            "showinfo",
            "-frames:v",
            "1",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    sprung = float(re.search(rb"pts_time:([0-9.]+)", p.stderr)[1])
    assert abs(sprung - 60) <= 1


@pytest.mark.parametrize("fehler", [OSError, KeyboardInterrupt])
def test_schreibabbruch_raeumt_kind_und_memfd_auf(netz, tmp_path, clips, monkeypatch, fehler):
    import os
    from pathlib import Path

    a = Ablage(tmp_path, netz.register, netz.log)
    q = tmp_path / "state/teile/ein.teil"
    a.schreibe(q, clips["aac"].read_bytes())
    ziel = tmp_path / "data/alt.mp4"
    a.schreibe(ziel, b"alt")
    original = subprocess.Popen
    kinder = []

    def merke(*args, **kwargs):
        p = original(*args, **kwargs)
        kinder.append(p)
        return p

    monkeypatch.setattr(subprocess, "Popen", merke)

    def abbruch(*args, **kwargs):
        raise fehler

    monkeypatch.setattr(a, "schreibe_strom", abbruch)
    with pytest.raises(fehler):
        kodiere(q, ziel, a, netz.register, netz.log)
    assert ziel.read_bytes() == b"alt" and q.exists()
    for p in kinder:
        with pytest.raises(ProcessLookupError):
            os.kill(p.pid, 0)
    assert not any("memfd:panda-ffmpeg" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())


def test_anzeigeverhaeltnis_auch_bei_nicht_quadratischen_pixeln(netz, tmp_path):
    a = Ablage(tmp_path, netz.register, netz.log)
    q = tmp_path / "state/teile/ein.teil"
    q.parent.mkdir(parents=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=720x576:rate=5",
            "-vf",
            "setsar=16/15",
            "-t",
            "0.2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-f",
            "mp4",
            "-y",
            str(q),
        ],
        check=True,
        capture_output=True,
    )
    ziel = tmp_path / "data/aus.mp4"
    kodiere(q, ziel, a, netz.register, netz.log)
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(ziel)]))
    v = info["streams"][0]
    assert (v["width"], v["height"]) == (720, 540)
    assert v["sample_aspect_ratio"] == "1:1" and v["display_aspect_ratio"] == "4:3"


# kodiere_strom (Plan Medien-zweistufig §6.1, M24)

def _baum(wurzel):
    return {str(p.relative_to(wurzel)): p.read_bytes() for p in sorted(wurzel.rglob("*")) if p.is_file()}


def test_kodiere_strom_liefert_geprueften_memfd_und_schreibt_nichts(netz, tmp_path, clips):
    import os
    from pathlib import Path
    from panda_sync.netz.unterprozess import FfmpegStrom

    a = Ablage(tmp_path, netz.register, netz.log)
    q = tmp_path / "state/teile/ein.teil"
    a.schreibe(q, clips["aac"].read_bytes())
    vorher = _baum(tmp_path / "state")
    with kodiere_strom(q, tmp_path, netz.register, netz.log) as strom:
        assert isinstance(strom, FfmpegStrom)
        info = untersuche(strom)
        assert info.video and info.aac and info.faststart
        assert any("memfd:panda-ffmpeg" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())
        assert _baum(tmp_path / "state") == vorher and not (tmp_path / "data").exists()
        daten = b"".join(strom)
        assert b"".join(strom) == daten  # mehrfach lesbar, z. B. für erneute Übernahmeversuche
    assert not any("memfd:panda-ffmpeg" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())
    assert b"crf=27.0" in daten and b"subme=10" in daten


def test_fortschritt_je_poll_eines_lebenden_prozesses(netz, tmp_path, fake_ffmpeg):
    a = Ablage(tmp_path, netz.register, netz.log)
    q = tmp_path / "state/teile/ein.teil"
    a.schreibe(q, fake_ffmpeg.ausgabe.read_bytes())
    fake_ffmpeg.konfiguriere(schlaf=1.3)
    polls = []
    with kodiere_strom(q, tmp_path, netz.register, netz.log, fortschritt=lambda: polls.append(1)) as strom:
        assert untersuche(strom).faststart
    assert 2 <= len(polls) <= 4
    fake_ffmpeg.konfiguriere()
    polls.clear()
    with kodiere_strom(q, tmp_path, netz.register, netz.log, fortschritt=lambda: polls.append(1)):
        pass
    assert len(fake_ffmpeg.starts()) == 2


def test_ungueltige_ausgabe_ist_ffmpeg_fehler_ohne_schreiben(netz, tmp_path, fake_ffmpeg):
    import os
    from pathlib import Path
    from panda_sync.ausgabe.fehler import Fehler
    from panda_sync.netz.unterprozess import FfmpegFehler

    a = Ablage(tmp_path, netz.register, netz.log)
    q = tmp_path / "state/teile/ein.teil"
    a.schreibe(q, fake_ffmpeg.ausgabe.read_bytes())
    fake_ffmpeg.konfiguriere(modus="muell")
    vorher = _baum(tmp_path / "state")
    with pytest.raises(FfmpegFehler) as fehler:
        with kodiere_strom(q, tmp_path, netz.register, netz.log):
            raise AssertionError("ungeprüfte Ausgabe freigegeben")
    assert fehler.value.fehler == Fehler.FFMPEG_FEHLER
    assert _baum(tmp_path / "state") == vorher and not (tmp_path / "data").exists()
    assert not any("memfd:panda-ffmpeg" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists())
