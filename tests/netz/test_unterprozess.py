"""Unterprozesse (Policy §1.9, Garantie 2): nur ffmpeg ohne Netz; Startsperre für alles andere.

Die Schnittstelle ist fachlich eng: eine Eingabe, eine Ausgabe, Audio kopieren oder
AAC. Die Argumente baut das Modul selbst; jede Ausführung prüft erneut.
"""

import io
import secrets
import subprocess

import pytest

from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister
from panda_sync.netz import unterprozess
from panda_sync.netz.unterprozess import FfmpegAufruf, UnterprozessAbgelehnt, YtDlpHandler, aufruf, fuehre_aus


@pytest.fixture
def wurzel(tmp_path):
    (tmp_path / "ein.mp4").write_bytes(b"")
    return tmp_path


@pytest.fixture
def register():
    return SecretRegister()


@pytest.fixture
def log(tmp_path, register):
    log = Log.oeffne(tmp_path / "logs", register, streng=True, stderr=io.StringIO())
    yield log
    log.schliessen()


@pytest.fixture
def kein_start(monkeypatch):
    def verboten(*a, **kw):
        raise AssertionError("Prozess gestartet")

    monkeypatch.setattr(subprocess, "run", verboten)
    monkeypatch.setattr(subprocess, "Popen", verboten)


def test_gueltiger_aufruf_hat_feste_argumente(wurzel, register):
    a = aufruf("ffmpeg", str(wurzel / "ein.mp4"), str(wurzel / "aus.mp4"), register, (wurzel,))
    befehl = unterprozess.befehl(a)
    assert befehl[0] == "ffmpeg"
    assert befehl[befehl.index("-i") - 2:befehl.index("-i")] == ["-protocol_whitelist", "file"]
    assert befehl.count("-i") == 1
    assert befehl[-1] == str(wurzel / "aus.mp4")
    assert ["-c:v", "libx264", "-crf", "27", "-preset", "veryslow"] == befehl[befehl.index("-c:v"):befehl.index("-c:v") + 6]
    assert befehl[befehl.index("-c:a") + 1] == "copy"
    aac = unterprozess.befehl(aufruf("ffmpeg", str(wurzel / "ein.mp4"), str(wurzel / "aus.mp4"), register, (wurzel,), audio="aac"))
    assert aac[aac.index("-c:a") + 1:aac.index("-c:a") + 4] == ["aac", "-b:a", "128k"]


@pytest.mark.parametrize("programm", ["curl", "wget", "yt-dlp", "sh", "/usr/bin/ffmpeg", "ffprobe"])
def test_andere_programme_abgelehnt(wurzel, register, programm):
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf(programm, str(wurzel / "ein.mp4"), str(wurzel / "aus.mp4"), register, (wurzel,))


@pytest.mark.parametrize(
    "eingabe",
    ["https://example.org/v.mp4", "http://127.0.0.1/v.mp4", "file:/etc/passwd", "tcp://1.2.3.4:5",
     "concat:/a.mp4|/b.mp4", "relativ.mp4", "/etc/passwd", "-", "pipe:0"],
)
def test_eingabe_nur_lokal_unter_wurzel(wurzel, register, eingabe):
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", eingabe, str(wurzel / "aus.mp4"), register, (wurzel,))


@pytest.mark.parametrize(
    "ausgabe",
    ["udp:127.0.0.1:9", "rtp://127.0.0.1:9", "tee:a|b", "/tmp/../etc/aus.mp4", "aus.mp4", "-", "pipe:1"],
)
def test_ausgabe_nur_lokal_unter_wurzel(wurzel, register, ausgabe):
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", str(wurzel / "ein.mp4"), ausgabe, register, (wurzel,))


@pytest.mark.parametrize(
    "teil",
    ["Übung__7", "Vorlesung 1 – Einführung__m42", "Kurs: Analysis__7", "Grüße & Co (2)__s3", "日本語__s1", "a|b__m1"],
)
def test_unicode_und_harmlose_zeichen_erlaubt(wurzel, register, teil):
    ordner = wurzel / teil
    ordner.mkdir()
    a = aufruf("ffmpeg", str(ordner / "ein.mp4"), str(ordner / "aus.mp4"), register, (wurzel,))
    assert unterprozess.befehl(a)[-1] == str(ordner / "aus.mp4")


@pytest.mark.parametrize("schlecht", ["a\nb", "a\x00b", "a\x1bb", "a​b", "..", "."])
def test_steuerzeichen_und_punktsegmente_abgelehnt(wurzel, register, schlecht):
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", str(wurzel / "ein.mp4"), f"{wurzel}/{schlecht}/aus.mp4", register, (wurzel,))


def test_bildfolgenmuster_und_gleiche_datei_abgelehnt(wurzel, register):
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", str(wurzel / "bild%03d.png"), str(wurzel / "aus.mp4"), register, (wurzel,))
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", str(wurzel / "ein.mp4"), str(wurzel / "ein.mp4"), register, (wurzel,))


def test_unbekannter_audiomodus(wurzel, register):
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", str(wurzel / "ein.mp4"), str(wurzel / "aus.mp4"), register, (wurzel,), audio="-f")


def test_secret_im_pfad_abgelehnt(wurzel, register):
    geheim = secrets.token_hex(8)
    register.merke(geheim)
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", str(wurzel / "ein.mp4"), str(wurzel / f"{geheim}.mp4"), register, (wurzel,))


def test_direkt_gebauter_aufruf_mit_https_startet_nicht(wurzel, register, log, kein_start):
    umgangen = FfmpegAufruf(eingabe="https://example.org/v.mp4", ausgabe=str(wurzel / "aus.mp4"))
    with pytest.raises(UnterprozessAbgelehnt):
        fuehre_aus(umgangen, log, register, (wurzel,))


def test_direkt_gebauter_aufruf_mit_udp_ausgabe_startet_nicht(wurzel, register, log, kein_start):
    umgangen = FfmpegAufruf(eingabe=str(wurzel / "ein.mp4"), ausgabe="udp:127.0.0.1:9")
    with pytest.raises(UnterprozessAbgelehnt):
        fuehre_aus(umgangen, log, register, (wurzel,))


def test_nachtraeglich_veraenderter_aufruf_startet_nicht(wurzel, register, log, kein_start):
    a = aufruf("ffmpeg", str(wurzel / "ein.mp4"), str(wurzel / "aus.mp4"), register, (wurzel,))
    object.__setattr__(a, "ausgabe", "udp:127.0.0.1:9")
    with pytest.raises(UnterprozessAbgelehnt):
        fuehre_aus(a, log, register, (wurzel,))


def test_unterklasse_startet_nicht(wurzel, register, log, kein_start):
    class Anders(FfmpegAufruf):
        pass

    with pytest.raises(UnterprozessAbgelehnt):
        fuehre_aus(Anders(str(wurzel / "ein.mp4"), str(wurzel / "aus.mp4")), log, register, (wurzel,))


def test_ausnahme_ohne_text(wurzel, register):
    with pytest.raises(UnterprozessAbgelehnt) as info:
        aufruf("ffmpeg", "https://example.org/geheim", str(wurzel / "aus.mp4"), register, (wurzel,))
    assert "example.org" not in str(info.value) + repr(info.value.args)


def test_ytdlp_handler_ist_protokoll():
    assert hasattr(YtDlpHandler, "sende")
