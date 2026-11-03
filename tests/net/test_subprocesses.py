"""Fester memfd-Vertrag, auch bei direkten oder nachträglich veränderten Aufrufen."""

import io
import pytest
from panda_sync.output.log import Log
from panda_sync.secret.register import SecretRegister
from panda_sync.net import subprocesses as u


@pytest.fixture
def environment(tmp_path):
    r = SecretRegister()
    log = Log.open_in(tmp_path / "logs", r, strict=True, stderr=io.StringIO())
    yield r, log, tmp_path
    log.close()


def test_fixed_arguments_and_second_input(environment):
    r, log, p = environment
    a = u.call("ffmpeg", str(p / "video"), r, (p,), audio="aac", audio_input=str(p / "audio"))
    args = u.command(a, 999)
    assert args[-1] == "/dev/fd/999"
    assert args.count("-i") == 2
    for i, v in enumerate(args):
        if v == "-i":
            assert args[i - 2 : i] == ["-protocol_whitelist", "file"]
    assert args[args.index("-c:v") : args.index("-c:v") + 6] == ["-c:v", "libx264", "-crf", "27", "-preset", "veryslow"]
    assert "+faststart" in args and "128k" in args
    assert "1280" in args[args.index("-vf") + 1] and "720" in args[args.index("-vf") + 1]


@pytest.mark.parametrize("program", ["curl", "wget", "yt-dlp", "sh", "/usr/bin/ffmpeg", "ffprobe"])
def test_other_programs_rejected(environment, program):
    r, log, p = environment
    with pytest.raises(u.SubprocessRejected):
        u.call(program, str(p / "ein"), r, (p,))


@pytest.mark.parametrize(
    "path",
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
@pytest.mark.parametrize("second", [False, True])
def test_inputs_only_local_without_protocols_or_pattern(environment, path, second):
    r, log, p = environment
    with pytest.raises(u.SubprocessRejected):
        u.call("ffmpeg", str(p / "ein") if second else path, r, (p,), audio_input=path if second else None)


@pytest.mark.parametrize(
    "field,val", [("input", "https://example.org/x"), ("audio_input", "/etc/passwd"), ("audio", "-f")]
)
def test_recheck_immediately_before_start(environment, monkeypatch, field, val):
    r, log, p = environment
    a = u.call("ffmpeg", str(p / "ein"), r, (p,))
    object.__setattr__(a, field, val)

    def forbidden(*a, **kw):
        raise AssertionError("Prozess gestartet")

    monkeypatch.setattr(u.subprocess, "Popen", forbidden)
    with pytest.raises(u.SubprocessRejected):
        with u.ffmpeg_stream(a, log, r, (p,)):
            pass


def test_same_inputs_secret_symlink_and_subclass(environment):
    r, log, p = environment
    r.remember("syntheticsecret")
    (p / "link").symlink_to("/etc/passwd")
    for kwargs in (
        {"audio_input": str(p / "ein")},
        {"audio_input": str(p / "syntheticsecret")},
        {"audio_input": str(p / "link")},
    ):
        with pytest.raises(u.SubprocessRejected):
            u.call("ffmpeg", str(p / "ein"), r, (p,), **kwargs)

    class Different(u.FfmpegCall):
        pass

    with pytest.raises(u.SubprocessRejected):
        with u.ffmpeg_stream(Different(str(p / "ein")), log, r, (p,)):
            pass


@pytest.mark.parametrize("output", ["/tmp/aus.mp4", "pipe:1", "/dev/fd/2"])
def test_no_free_output_in_the_interface(environment, output):
    r, log, p = environment
    with pytest.raises(TypeError):
        u.FfmpegCall(input=str(p / "ein"), output=output)
