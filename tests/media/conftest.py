import subprocess
import pytest


@pytest.fixture(scope="session")
def clips(tmp_path_factory):
    p = tmp_path_factory.mktemp("clips")
    result = {}
    for audio in ("aac", "mp3", "still"):
        destination = p / f"{audio}.mp4"
        args = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x200:rate=25"]
        if audio != "still":
            args += [
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=800:sample_rate=48000",
                "-c:a",
                "aac" if audio == "aac" else "libmp3lame",
            ]
        args += ["-t", "3", "-c:v", "libx264", "-preset", "ultrafast", "-y", str(destination)]
        subprocess.run(args, check=True, capture_output=True)
        result[audio] = destination
    for name, map_ in (("video", "0:v:0"), ("audio", "0:a:0")):
        destination = p / f"{name}.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(result["aac"]), "-map", map_, "-c", "copy", "-y", str(destination)],
            check=True,
            capture_output=True,
        )
        result[name] = destination
    return result


@pytest.fixture(scope="session")
def done_mp4(clips, tmp_path_factory):
    """Gültige, MP4-geprüfte Kodierausgabe (H.264, AAC, faststart) für den Fake-ffmpeg."""
    destination = tmp_path_factory.mktemp("fertig") / "fertig.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(clips["aac"]), "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "copy", "-movflags", "+faststart", "-y", str(destination)], check=True, capture_output=True)
    return destination


@pytest.fixture
def fake_ffmpeg(tmp_path_factory, done_mp4, monkeypatch):
    import os
    from helpers.fake_ffmpeg import FakeFfmpeg

    fake = FakeFfmpeg(tmp_path_factory.mktemp("fake_ffmpeg"), done_mp4)
    monkeypatch.setenv("PATH", f"{fake.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}")
    return fake
