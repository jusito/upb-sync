"""Unterprozesse (Policy §1.9, Garantie 2): nur ffmpeg ohne Netz; Startsperre für alles andere."""

import secrets

import pytest

from panda_sync.geheim.register import SecretRegister
from panda_sync.netz.unterprozess import FfmpegAufruf, UnterprozessAbgelehnt, YtDlpHandler, aufruf


@pytest.fixture
def wurzel(tmp_path):
    (tmp_path / "ein.mp4").write_bytes(b"")
    return tmp_path


@pytest.fixture
def register():
    return SecretRegister()


def _gut(wurzel):
    return ["-nostdin", "-protocol_whitelist", "file", "-i", str(wurzel / "ein.mp4"),
            "-c:v", "libx264", "-crf", "27", "-preset", "veryslow", str(wurzel / "aus.mp4")]


def test_gueltiger_ffmpeg_aufruf(wurzel, register):
    a = aufruf("ffmpeg", _gut(wurzel), register, (wurzel,))
    assert isinstance(a, FfmpegAufruf)
    assert a.befehl()[0] == "ffmpeg"


@pytest.mark.parametrize("programm", ["curl", "wget", "yt-dlp", "sh", "/usr/bin/ffmpeg", "ffprobe"])
def test_andere_programme_abgelehnt(wurzel, register, programm):
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf(programm, _gut(wurzel), register, (wurzel,))


def test_ffmpeg_ohne_protocol_whitelist(wurzel, register):
    argumente = [a for a in _gut(wurzel) if a not in ("-protocol_whitelist", "file")]
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", argumente, register, (wurzel,))


@pytest.mark.parametrize("whitelist", ["file,http", "file,https,tcp,tls", "http"])
def test_ffmpeg_mit_netzprotokoll_in_whitelist(wurzel, register, whitelist):
    argumente = _gut(wurzel)
    argumente[argumente.index("file")] = whitelist
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", argumente, register, (wurzel,))


@pytest.mark.parametrize(
    "eingabe",
    ["https://example.org/v.mp4", "http://127.0.0.1/v.mp4", "file:/etc/passwd", "tcp://1.2.3.4:5", "relativ.mp4", "/etc/passwd"],
)
def test_ffmpeg_mit_url_oder_fremdem_pfad(wurzel, register, eingabe):
    argumente = _gut(wurzel)
    argumente[argumente.index("-i") + 1] = eingabe
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", argumente, register, (wurzel,))


def test_ffmpeg_zweite_eingabe_ohne_whitelist(wurzel, register):
    argumente = _gut(wurzel)
    argumente[-1:-1] = ["-i", str(wurzel / "ein.mp4")]
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", argumente, register, (wurzel,))


def test_ffmpeg_ausgabe_ausserhalb_der_wurzel(wurzel, register):
    argumente = _gut(wurzel)
    argumente[-1] = "/tmp/../etc/aus.mp4"
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", argumente, register, (wurzel,))


def test_secret_als_argument_abgelehnt(wurzel, register):
    geheim = secrets.token_hex(8)
    register.merke(geheim)
    argumente = _gut(wurzel)
    argumente[-1:-1] = ["-metadata", f"title={geheim}"]
    with pytest.raises(UnterprozessAbgelehnt):
        aufruf("ffmpeg", argumente, register, (wurzel,))


def test_ausnahme_ohne_text(wurzel, register):
    with pytest.raises(UnterprozessAbgelehnt) as info:
        aufruf("curl", ["https://example.org/geheim"], register, (wurzel,))
    assert "example.org" not in str(info.value) + repr(info.value.args)


def test_ytdlp_handler_ist_protokoll():
    assert hasattr(YtDlpHandler, "sende")
