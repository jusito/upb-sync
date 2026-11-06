"""Fixed ffmpeg contract with the work file of the caller (D159), also for direct or subsequently modified calls."""

import io
import pytest
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.net import subprocesses as u


@pytest.fixture
def environment(tmp_path):
    r = SecretRegister()
    log = Log.open_in(tmp_path / "logs", r, strict=True, stderr=io.StringIO())
    yield r, log, tmp_path
    log.close()


@pytest.fixture
def work_fd(tmp_path):
    import os
    fd = os.open(tmp_path / "work.mp4", os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
    yield fd
    os.close(fd)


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


def _today(p, fd):
    """Argument list before plan ops-diagnostics, fixed: both defaults must reproduce it exactly (OD2)."""
    return ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file",
            "-i", f"{p}/video", "-protocol_whitelist", "file", "-i", f"{p}/audio",
            "-map", "0:v:0", "-map", "1:a:0", "-vf", u.SCALING, "-c:v", "libx264", "-crf", "27",
            "-preset", "veryslow", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "-f", "mp4", "-y",
            f"/dev/fd/{fd}"]


def test_defaults_keep_the_argument_list_of_today(environment):
    r, log, p = environment
    implicit = u.call("ffmpeg", str(p / "video"), r, (p,), audio="aac", audio_input=str(p / "audio"))
    explicit = u.call("ffmpeg", str(p / "video"), r, (p,), audio="aac", audio_input=str(p / "audio"),
                      preset="veryslow", threads="auto")
    assert u.command(implicit, 7) == u.command(explicit, 7) == _today(p, 7)


def test_medium_preset(environment):
    r, log, p = environment
    args = u.command(u.call("ffmpeg", str(p / "video"), r, (p,), preset="medium"), 7)
    assert args[args.index("-preset") + 1] == "medium" and "-threads" not in args and "-filter_threads" not in args


@pytest.mark.parametrize("audio_input", [False, True])
def test_one_thread_for_filters_decoders_and_encoder(environment, audio_input):
    r, log, p = environment
    a = u.call("ffmpeg", str(p / "video"), r, (p,), threads="1",
               audio_input=str(p / "audio") if audio_input else None)
    args = u.command(a, 7)
    assert args[args.index("-filter_threads"):args.index("-filter_threads") + 2] == ["-filter_threads", "1"]
    assert args.index("-filter_threads") < args.index("-i")
    inputs = [i for i, v in enumerate(args) if v == "-i"]
    assert len(inputs) == (2 if audio_input else 1)
    for i in inputs:
        before = args[:i]
        last = max(j for j, v in enumerate(before) if v == "-threads")
        assert args[last + 1] == "1" and not any(v == "-i" for v in args[last:i])
    encoder = args.index("libx264")
    assert args[encoder + 1:encoder + 3] == ["-threads", "1"]
    assert args.count("-threads") == len(inputs) + 1
    assert args[args.index("-preset") + 1] == "veryslow"


@pytest.mark.parametrize("field,val", [("preset", "slow"), ("preset", "Medium"), ("threads", "2"),
                                       ("threads", "0"), ("threads", 1), ("preset", None)])
def test_other_preset_or_threads_rejected_without_process(environment, work_fd, monkeypatch, field, val):
    r, log, p = environment
    with pytest.raises(u.SubprocessRejected):
        u.call("ffmpeg", str(p / "ein"), r, (p,), **{field: val})
    a = u.call("ffmpeg", str(p / "ein"), r, (p,))
    object.__setattr__(a, field, val)

    def forbidden(*a, **kw):
        raise AssertionError("Prozess gestartet")

    monkeypatch.setattr(u.subprocess, "Popen", forbidden)
    with pytest.raises(u.SubprocessRejected):
        with u.ffmpeg_stream(a, log, r, (p,), work_fd=work_fd):
            pass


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
def test_recheck_immediately_before_start(environment, work_fd, monkeypatch, field, val):
    r, log, p = environment
    a = u.call("ffmpeg", str(p / "ein"), r, (p,))
    object.__setattr__(a, field, val)

    def forbidden(*a, **kw):
        raise AssertionError("Prozess gestartet")

    monkeypatch.setattr(u.subprocess, "Popen", forbidden)
    with pytest.raises(u.SubprocessRejected):
        with u.ffmpeg_stream(a, log, r, (p,), work_fd=work_fd):
            pass


def test_same_inputs_secret_symlink_and_subclass(environment, work_fd):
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
        with u.ffmpeg_stream(Different(str(p / "ein")), log, r, (p,), work_fd=work_fd):
            pass


@pytest.mark.parametrize("output", ["/tmp/aus.mp4", "pipe:1", "/dev/fd/2"])
def test_no_free_output_in_the_interface(environment, output):
    r, log, p = environment
    with pytest.raises(TypeError):
        u.FfmpegCall(input=str(p / "ein"), output=output)


def test_ffmpeg_gets_only_path_never_credentials_cs17(environment, work_fd, monkeypatch):
    """Plan calendar-sync CS17 (D114): credentials stand in the environment; ffmpeg must not inherit them."""
    r, log, p = environment
    for name in ("IMT_USER", "IMT_PASS", "DAV_PASSWORD", "SYNC_SOURCE"):
        monkeypatch.setenv(name, "synthetic-inherited-value")
    seen = []

    class Stop(Exception):
        pass

    def spy(*a, **kw):
        seen.append(kw["env"])
        raise Stop

    monkeypatch.setattr(u.subprocess, "Popen", spy)
    a = u.call("ffmpeg", str(p / "ein"), r, (p,))
    with pytest.raises(Stop):
        with u.ffmpeg_stream(a, log, r, (p,), work_fd=work_fd):
            pass
    assert seen == [{"PATH": u.os.environ["PATH"]}]
