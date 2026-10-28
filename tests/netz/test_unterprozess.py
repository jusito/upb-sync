"""Fester memfd-Vertrag, auch bei direkten oder nachträglich veränderten Aufrufen."""

import io
import pytest
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister
from panda_sync.netz import unterprozess as u


@pytest.fixture
def umgebung(tmp_path):
    r = SecretRegister()
    log = Log.oeffne(tmp_path / "logs", r, streng=True, stderr=io.StringIO())
    yield r, log, tmp_path
    log.schliessen()


def test_feste_argumente_und_zweite_eingabe(umgebung):
    r, log, p = umgebung
    a = u.aufruf("ffmpeg", str(p / "video"), r, (p,), audio="aac", audio_eingabe=str(p / "audio"))
    args = u.befehl(a, 999)
    assert args[-1] == "/dev/fd/999"
    assert args.count("-i") == 2
    for i, v in enumerate(args):
        if v == "-i":
            assert args[i - 2 : i] == ["-protocol_whitelist", "file"]
    assert args[args.index("-c:v") : args.index("-c:v") + 6] == ["-c:v", "libx264", "-crf", "27", "-preset", "veryslow"]
    assert "+faststart" in args and "128k" in args
    assert "1280" in args[args.index("-vf") + 1] and "720" in args[args.index("-vf") + 1]


@pytest.mark.parametrize("programm", ["curl", "wget", "yt-dlp", "sh", "/usr/bin/ffmpeg", "ffprobe"])
def test_andere_programme_abgelehnt(umgebung, programm):
    r, log, p = umgebung
    with pytest.raises(u.UnterprozessAbgelehnt):
        u.aufruf(programm, str(p / "ein"), r, (p,))


@pytest.mark.parametrize(
    "pfad",
    [
        "https://example.org/x",
        "file:/etc/passwd",
        "tcp://1.2.3.4:5",
        "relativ",
        "/etc/passwd",
        "-",
        "pipe:0",
        "/tmp/../x",
        "/a//x",
        "/a/%03d",
        "/a/steuer\nzeichen",
    ],
)
@pytest.mark.parametrize("zweite", [False, True])
def test_eingaben_nur_lokal_ohne_protokolle_oder_muster(umgebung, pfad, zweite):
    r, log, p = umgebung
    with pytest.raises(u.UnterprozessAbgelehnt):
        u.aufruf("ffmpeg", str(p / "ein") if zweite else pfad, r, (p,), audio_eingabe=pfad if zweite else None)


@pytest.mark.parametrize(
    "feld,wert", [("eingabe", "https://example.org/x"), ("audio_eingabe", "/etc/passwd"), ("audio", "-f")]
)
def test_erneute_pruefung_unmittelbar_vor_start(umgebung, monkeypatch, feld, wert):
    r, log, p = umgebung
    a = u.aufruf("ffmpeg", str(p / "ein"), r, (p,))
    object.__setattr__(a, feld, wert)

    def verboten(*a, **kw):
        raise AssertionError("Prozess gestartet")

    monkeypatch.setattr(u.subprocess, "Popen", verboten)
    with pytest.raises(u.UnterprozessAbgelehnt):
        with u.ffmpeg_strom(a, log, r, (p,)):
            pass


def test_gleiche_eingaben_secret_symlink_und_unterklasse(umgebung):
    r, log, p = umgebung
    r.merke("syntheticsecret")
    (p / "link").symlink_to("/etc/passwd")
    for kwargs in (
        {"audio_eingabe": str(p / "ein")},
        {"audio_eingabe": str(p / "syntheticsecret")},
        {"audio_eingabe": str(p / "link")},
    ):
        with pytest.raises(u.UnterprozessAbgelehnt):
            u.aufruf("ffmpeg", str(p / "ein"), r, (p,), **kwargs)

    class Anders(u.FfmpegAufruf):
        pass

    with pytest.raises(u.UnterprozessAbgelehnt):
        with u.ffmpeg_strom(Anders(str(p / "ein")), log, r, (p,)):
            pass


@pytest.mark.parametrize("ausgabe", ["/tmp/aus.mp4", "pipe:1", "/dev/fd/2"])
def test_keine_freie_ausgabe_in_der_schnittstelle(umgebung, ausgabe):
    r, log, p = umgebung
    with pytest.raises(TypeError):
        u.FfmpegAufruf(eingabe=str(p / "ein"), ausgabe=ausgabe)
