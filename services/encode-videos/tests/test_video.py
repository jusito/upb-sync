import json
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

import pytest
from upb_sync_encode_videos.video import encode_stream
from upb_sync_core.storage.storage import Storage
from upb_sync_encode_videos.mp4info import inspect


@contextmanager
def work_file(storage):
    """The work file below state/encoding-work/ as the encoding service opens and removes it (D159)."""
    path, fd = storage.open_work_file()
    try:
        yield fd
    finally:
        os.close(fd)
        storage.remove_work_file(path)


def no_work_file(root):
    """No descriptor of this process on a work file, and none left (plan user-decisions §6b)."""
    folder = root / "state" / "encoding-work"
    return not any("/encoding-work/" in os.readlink(p) for p in Path("/proc/self/fd").iterdir() if p.exists()) and (
        not folder.exists() or not list(folder.iterdir()))


def encode_video(source, destination, storage, register, log, **options):
    """Encoding service path: checked work file, only then the storage write path (plan Medien-zweistufig §6.1)."""
    with work_file(storage) as fd, encode_stream(source, storage.root, register, log, work_fd=fd, **options) as stream:
        storage.write_stream(destination, stream)


@pytest.mark.parametrize("audio", ["aac", "mp3", "still"])
def test_video_real_encoding(net, tmp_path, clips, audio):
    a = Storage(tmp_path, net.register, net.log)
    destination = tmp_path / "data/aus.mp4"
    # source under an allowed root.
    source = tmp_path / "state/parts/ein.part"
    a.write(source, clips[audio].read_bytes())
    encode_video(source, destination, a, net.register, net.log)
    i = inspect(destination)
    assert i.video and i.faststart and abs(i.duration - 3) < 0.1
    assert i.aac == (audio != "still")
    data = destination.read_bytes()
    for feature in (b"crf=27.0", b"subme=10", b"me=umh", b"ref=16"):
        assert feature in data


def test_medium_and_one_thread_show_in_the_x264_header(net, tmp_path, clips):
    """OD3: the x264 options header of the output carries the chosen preset and thread count."""
    a = Storage(tmp_path, net.register, net.log)
    destination = tmp_path / "data/aus.mp4"
    source = tmp_path / "state/parts/ein.part"
    a.write(source, clips["aac"].read_bytes())
    encode_video(source, destination, a, net.register, net.log, preset="medium", threads="1")
    data = destination.read_bytes()
    for feature in (b"crf=27.0", b"subme=7", b"me=hex", b" threads=1 ", b"lookahead_threads=1"):
        assert feature in data
    assert b"me=umh" not in data and b"subme=10" not in data


@pytest.mark.parametrize(
    "width,height,expected",
    [(1920, 1080, (1280, 720)), (320, 200, (320, 200)), (800, 1200, (480, 720)), (1600, 600, (1280, 480))],
)
def test_destination_limit_720p_without_upscale(net, tmp_path, width, height, expected):
    a = Storage(tmp_path, net.register, net.log)
    source = tmp_path / "state/parts/ein.part"
    source.parent.mkdir(parents=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={width}x{height}:rate=5",
            "-t",
            "0.2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-f",
            "mp4",
            "-y",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    destination = tmp_path / "data/aus.mp4"
    encode_video(source, destination, a, net.register, net.log)
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(destination)]))
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == expected
    assert video["width"] % 2 == video["height"] % 2 == 0


def test_aac_bit_identical_copied(net, tmp_path, clips):
    a = Storage(tmp_path, net.register, net.log)
    q = tmp_path / "state/parts/ein.part"
    a.write(q, clips["aac"].read_bytes())
    destination = tmp_path / "data/aus.mp4"
    encode_video(q, destination, a, net.register, net.log)

    def md5(p):
        return subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"]
        )

    assert md5(q) == md5(destination)


def test_separate_tracks(net, tmp_path, clips):
    a = Storage(tmp_path, net.register, net.log)
    v = tmp_path / "state/parts/v.part"
    sound = tmp_path / "state/parts/a.part"
    v.parent.mkdir(parents=True)
    for map_, path in (("0:v:0", v), ("0:a:0", sound)):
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
                str(path),
            ],
            check=True,
            capture_output=True,
        )
    destination = tmp_path / "data/aus.mp4"
    encode_video(v, destination, a, net.register, net.log, audio_input=sound, audio="copy")
    i = inspect(destination)
    assert i.video and i.aac and i.faststart


def test_acceptance_120s_duration_keyframes_sync_hop(net, tmp_path):
    import re

    a = Storage(tmp_path, net.register, net.log)
    q = tmp_path / "state/parts/ein.part"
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
    destination = tmp_path / "data/aus.mp4"
    encode_video(q, destination, a, net.register, net.log)
    assert inspect(destination).faststart
    info = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(destination)])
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
                str(destination),
            ]
        )
    )["frames"]
    times = [float(f["best_effort_timestamp_time"]) for f in frames]
    assert times[0] == 0 and max(b - a for a, b in zip(times, times[1:])) <= 10
    p = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-ss",
            "60",
            "-copyts",
            "-i",
            str(destination),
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
    hop = float(re.search(rb"pts_time:([0-9.]+)", p.stderr)[1])
    assert abs(hop - 60) <= 1


@pytest.mark.parametrize("error", [OSError, KeyboardInterrupt])
def test_write_abort_cleans_up_child_and_work_file(net, tmp_path, clips, monkeypatch, error):
    a = Storage(tmp_path, net.register, net.log)
    q = tmp_path / "state/parts/ein.part"
    a.write(q, clips["aac"].read_bytes())
    destination = tmp_path / "data/alt.mp4"
    a.write(destination, b"alt")
    original = subprocess.Popen
    children = []

    def remember(*args, **kwargs):
        p = original(*args, **kwargs)
        children.append(p)
        return p

    monkeypatch.setattr(subprocess, "Popen", remember)

    def abort(*args, **kwargs):
        raise error

    monkeypatch.setattr(a, "write_stream", abort)
    with pytest.raises(error):
        encode_video(q, destination, a, net.register, net.log)
    assert destination.read_bytes() == b"alt" and q.exists()
    for p in children:
        with pytest.raises(ProcessLookupError):
            os.kill(p.pid, 0)
    assert no_work_file(tmp_path)


def test_aspect_ratio_also_on_not_square_pixels(net, tmp_path):
    a = Storage(tmp_path, net.register, net.log)
    q = tmp_path / "state/parts/ein.part"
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
    destination = tmp_path / "data/aus.mp4"
    encode_video(q, destination, a, net.register, net.log)
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(destination)]))
    v = info["streams"][0]
    assert (v["width"], v["height"]) == (720, 540)
    assert v["sample_aspect_ratio"] == "1:1" and v["display_aspect_ratio"] == "4:3"


# encode_stream (plan Medien-zweistufig §6.1, M24)

def _tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_encode_stream_delivers_checked_work_file_and_writes_nothing_else(net, tmp_path, clips):
    from upb_sync_core.net.subprocesses import FfmpegStream

    a = Storage(tmp_path, net.register, net.log)
    q = tmp_path / "state/parts/ein.part"
    a.write(q, clips["aac"].read_bytes())
    before = _tree(tmp_path / "state")
    with work_file(a) as fd, encode_stream(q, tmp_path, net.register, net.log, work_fd=fd) as stream:
        assert isinstance(stream, FfmpegStream)
        info = inspect(stream)
        assert info.video and info.aac and info.faststart
        (work,) = (tmp_path / "state" / "encoding-work").iterdir()
        assert work.stat().st_size > 0
        assert {k: v for k, v in _tree(tmp_path / "state").items() if not k.startswith("encoding-work")} == before
        assert not (tmp_path / "data").exists()
        payload = b"".join(stream)
        assert b"".join(stream) == payload  # readable multiple times, e.g. for repeated takeover attempts
    assert no_work_file(tmp_path)
    assert b"crf=27.0" in payload and b"subme=10" in payload


def test_progress_per_poll_one_living_process(net, tmp_path, fake_ffmpeg):
    a = Storage(tmp_path, net.register, net.log)
    q = tmp_path / "state/parts/ein.part"
    a.write(q, fake_ffmpeg.output.read_bytes())
    fake_ffmpeg.configure(sleep=1.3)
    polls = []
    with work_file(a) as fd, encode_stream(q, tmp_path, net.register, net.log, work_fd=fd,
                                           progress=lambda: polls.append(1)) as stream:
        assert inspect(stream).faststart
    assert 2 <= len(polls) <= 4
    fake_ffmpeg.configure()
    polls.clear()
    with work_file(a) as fd, encode_stream(q, tmp_path, net.register, net.log, work_fd=fd,
                                           progress=lambda: polls.append(1)):
        pass
    assert len(fake_ffmpeg.starts()) == 2


def test_invalid_output_is_ffmpeg_error_without_write(net, tmp_path, fake_ffmpeg):
    from upb_sync_core.output.errors import ErrorCode
    from upb_sync_core.net.subprocesses import FfmpegError

    a = Storage(tmp_path, net.register, net.log)
    q = tmp_path / "state/parts/ein.part"
    a.write(q, fake_ffmpeg.output.read_bytes())
    fake_ffmpeg.configure(mode="muell")
    before = _tree(tmp_path / "state")
    with pytest.raises(FfmpegError) as error:
        with work_file(a) as fd, encode_stream(q, tmp_path, net.register, net.log, work_fd=fd):
            raise AssertionError("ungeprüfte Ausgabe freigegeben")
    assert error.value.error == ErrorCode.FFMPEG_ERROR
    assert {k: v for k, v in _tree(tmp_path / "state").items() if not k.startswith("encoding-work")} == before
    assert not (tmp_path / "data").exists() and no_work_file(tmp_path)
