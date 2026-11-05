"""Two-stage media in the sync (plan Medien-zweistufig §7; M1–M3, M5, M9, M13, M17, M18)."""

import hashlib
import json
import secrets
import subprocess
import threading
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from helpers.encoding_service import encode_jobs
from helpers.media_routes import range_route, youtube_replay
from helpers.policy_cases import P, P7_URL, V, V1_URL, YT_LINK
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import load
from upb_sync.media import Kind, MediaLink, process
from upb_sync_core.net.response import Reply
from upb_sync_core.net.context import Origin, Role
from upb_sync.sources.base import Environment

MP4_URL = P + "/pluginfile.php/55/mod_resource/content/0/clip.mp4"


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


@pytest.fixture
def environment(net, tmp_path):
    return Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register,
                    False)


def route(net, url, payload, **kw):
    net.context.remember_link(url, Origin("P5", 1))
    u = urlsplit(url)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(payload, **kw)


def vimp_page(net, f):
    """ViMP embed with synthetic key/token; both count as secrets of the run."""
    template = (Path(__file__).parents[1] / "fixtures/vimp/embed.html").read_text()
    key, token = secrets.token_hex(16), secrets.token_hex(16)
    for s in (key, token):
        net.register.remember(s)
    url = f"{V}/getMedium/{key}.mp4?format=mp4&token={token}"
    text = template.replace("__SOURCES__", json.dumps([{"src": url, "label": "720p"}]))
    text = text.replace("__PLAYERCOMM__", "/media/playercomm?action=mediaview&context=embeded&id=4711&token=" + token)
    net.server.route("GET", "videos.uni-paderborn.de", "/media/embed", body=text.encode())
    net.context.remember_link(url, Origin("V1", 1))
    u = urlsplit(url)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(f, etag=None, **{"Content-Type": "video/mp4"})
    return key, token


def new(u):
    return replace(u)


def test_sync_starts_never_ffmpeg(net, environment, clips, fake_ffmpeg, monkeypatch):
    """M1: ViMP, direct video, YouTube and classification change are only loaded and queued."""
    starts = []
    original = subprocess.Popen

    def spy(*a, **kw):
        starts.append(a)
        return original(*a, **kw)

    monkeypatch.setattr(subprocess, "Popen", spy)
    dir = environment.storage.root / "data/kurs"
    route(net, MP4_URL, b"rohe bytes", **{"Content-Type": "application/octet-stream"})
    assert process([MediaLink(Kind.FILE, MP4_URL, 1, dir)], environment).complete
    unparsed = (dir / "clip.mp4").read_bytes()
    route(net, P7_URL, clips["aac"].read_bytes())
    route(net, MP4_URL, b"rohe bytes", **{"Content-Type": "video/mp4"})
    vimp_page(net, clips["aac"].read_bytes())
    youtube_replay(net, clips)
    links = [MediaLink(Kind.VIDEO, P7_URL, 1, dir), MediaLink(Kind.FILE, MP4_URL, 1, dir),
             MediaLink(Kind.VIMP, V1_URL, 1, dir / "vimp", 106), MediaLink(Kind.YOUTUBE, YT_LINK, 1, dir)]
    r = process(links, new(environment))
    assert r.complete, r.error
    assert starts == [] and fake_ffmpeg.starts() == []
    s = load(environment.storage)
    assert len(s.encoding_jobs) == 4
    assert {s.parts[k]["target"] for k in s.encoding_jobs} == {
        "data/kurs/Blatt 1.mp4", "data/kurs/clip.mp4", "data/kurs/vimp/video.mp4",
        f"data/kurs/youtube__{YT_LINK.rsplit('=', 1)[1]}.mp4"}
    assert r.files == frozenset() and len(r.pending) == 4
    # Classification change: the raw file stays until the takeover.
    assert (dir / "clip.mp4").read_bytes() == unparsed
    assert not (dir / "Blatt 1.mp4").exists() and not (dir / "vimp").exists()


def test_data_gets_no_raw_version_old_stays_until_takeover(net, environment, clips, fake_ffmpeg):
    """M2: observer on data/ during the sync."""
    dir = environment.storage.root / "data/kurs"
    route(net, P7_URL, clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, dir)
    assert process([link], environment).complete
    destination = dir / "Blatt 1.mp4"
    assert encode_jobs(environment.storage).files == {destination}
    old = destination.read_bytes(), destination.stat().st_mtime_ns
    new_raw = clips["mp3"].read_bytes()
    route(net, P7_URL, new_raw, etag='"v2"')
    seen, finish = set(), threading.Event()

    def observe():
        while not finish.is_set():
            for p in (environment.storage.root / "data").rglob("*"):
                try:
                    if p.is_file():
                        seen.add(_sha(p.read_bytes()))
                except OSError:
                    pass

    t = threading.Thread(target=observe)
    t.start()
    try:
        r = process([link], new(environment))
    finally:
        finish.set()
        t.join()
    assert r.complete and r.pending == {destination} and not r.files
    assert _sha(new_raw) not in seen
    assert (destination.read_bytes(), destination.stat().st_mtime_ns) == old
    assert sorted(p.name for p in dir.iterdir()) == ["Blatt 1.mp4"]
    assert encode_jobs(environment.storage).files == {destination}
    (e,) = load(environment.storage).files
    assert e.etag == '"v2"' and e.encoded and destination.stat().st_mtime_ns != old[1]


def test_changed_encoder_settings_reencode_nothing(net, environment, clips, fake_ffmpeg, monkeypatch):
    """OD4 (D64): byte-identical ViMP, YouTube and direct sources after a settings change → 0 jobs."""
    from upb_sync_encode_videos.encoder_settings import EncoderSettings

    dir = environment.storage.root / "data/kurs"
    route(net, P7_URL, clips["aac"].read_bytes())
    vimp_page(net, clips["aac"].read_bytes())
    youtube_replay(net, clips)
    links = [MediaLink(Kind.VIDEO, P7_URL, 1, dir), MediaLink(Kind.VIMP, V1_URL, 1, dir / "vimp", 106),
             MediaLink(Kind.YOUTUBE, YT_LINK, 1, dir)]
    assert process(links, environment).complete
    assert len(encode_jobs(environment.storage).files) == 3
    before = {p: p.read_bytes() for p in dir.rglob("*") if p.is_file()}
    monkeypatch.setenv("VIDEO_PRESET", "medium")
    monkeypatch.setenv("VIDEO_THREADS", "1")
    vimp_page(net, clips["aac"].read_bytes())  # new synthetic token, the same content
    r = process(links, new(environment))
    assert r.complete and r.pending == frozenset() and len(r.files) == 3
    assert load(environment.storage).encoding_jobs == {}
    assert encode_jobs(environment.storage, EncoderSettings("medium", "1")).files == set()
    assert {p: p.read_bytes() for p in dir.rglob("*") if p.is_file()} == before
    assert len(fake_ffmpeg.starts()) == 3


def test_abort_in_download_no_job(net, environment, clips):
    """M3: a job only after complete, checked inputs."""
    route(net, P7_URL, clips["aac"].read_bytes(), abort_after=1000)
    r = process([MediaLink(Kind.VIDEO, P7_URL, 1, environment.storage.root / "data/kurs")], environment)
    assert not r.complete and not r.pending
    assert load(environment.storage).encoding_jobs == {}


def test_synthetic_secrets_the_urls_never_in_state(net, environment, clips):
    """M3: ViMP key and token appear neither in the job nor anywhere else in state/."""
    from helpers.secret_scan import _hit, _variants

    key, token = vimp_page(net, clips["aac"].read_bytes())
    r = process([MediaLink(Kind.VIMP, V1_URL, 1, environment.storage.root / "data/kurs", 106)], environment)
    assert r.complete and len(load(environment.storage).encoding_jobs) == 1
    for p in (environment.storage.root / "state").rglob("*.json"):
        for s in (key, token):
            assert not _hit(p.read_bytes(), _variants(s)), p.name


def test_pending_contains_destination_and_copies(net, environment, clips):
    """M5, M9: YouTube in two courses yields one job with a copy; pending per course."""
    net.context.set_role(5, Role.STUDENT)
    net.context.remember_link(YT_LINK, Origin("P4", 5))
    youtube_replay(net, clips)
    one = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/eins", 11)
    five = MediaLink(Kind.YOUTUBE, YT_LINK, 5, environment.storage.root / "data/fuenf", 55)
    r1 = process([one], environment)
    media = sum(a.host.endswith("googlevideo.com") for a in net.server.requests)
    r5 = process([five], environment)
    vid = YT_LINK.rsplit("=", 1)[1]
    assert r1.complete and r5.complete
    assert r1.pending == {one.dir / f"youtube__{vid}.mp4"} and not r1.files
    assert r5.pending == {five.dir / f"youtube__{vid}.mp4"} and not r5.files
    (job,) = load(environment.storage).encoding_jobs.values()
    assert job["copies"] == [{"target": f"data/fuenf/youtube__{vid}.mp4", "course": 5, "cmid": 55}]
    assert sum(a.host.endswith("googlevideo.com") for a in net.server.requests) == media  # loaded only once
    # A second link to the same source creates no duplicate copy.
    process([five], environment)
    (job,) = load(environment.storage).encoding_jobs.values()
    assert len(job["copies"]) == 1
    result = encode_jobs(environment.storage)
    assert result.files == {one.dir / f"youtube__{vid}.mp4", five.dir / f"youtube__{vid}.mp4"}


def test_new_file_same_named_beside_open_destination_keeps_suffix(net, environment, clips):
    """M9: occupied names include destinations and copies of open jobs."""
    dir = environment.storage.root / "data/kurs"
    route(net, P7_URL, clips["aac"].read_bytes())
    assert process([MediaLink(Kind.VIDEO, P7_URL, 1, dir)], environment).complete
    other = P + "/pluginfile.php/55/mod_resource/content/1/Blatt%201.mp4"
    route(net, other, b"andere datei", **{"Content-Type": "application/pdf"})
    r = process([MediaLink(Kind.FILE, other, 1, dir)], new(environment))
    (file,) = r.files
    assert file.name.startswith("Blatt 1~") and len(file.stem.split("~")[1]) == 8
    assert not (dir / "Blatt 1.mp4").exists()
    # Copy destinations of open jobs are occupied as well.
    s = load(environment.storage)
    (k,) = s.encoding_jobs
    s.encoding_jobs[k]["copies"] = [{"target": "data/kopie/belegt.mp4", "course": 1, "cmid": None}]
    from upb_sync_core.storage.state import save
    save(environment.storage, s)
    u2 = new(environment)
    process([], u2)
    assert u2._media_run.occupied[environment.storage.root / "data/kopie/belegt.mp4"] == urlsplit(P7_URL).path


def test_after_encoding_error_next_sync_reloads_and_queues(net, environment, clips, fake_ffmpeg, monkeypatch):
    """M13: discarded → original missing → exactly one new download per sync."""
    was_read = []
    stream = Reply.stream

    def count(self, *a, **kw):
        for chunk in stream(self, *a, **kw):
            if self.rule == "P7":
                was_read.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Reply, "stream", count)
    dir = environment.storage.root / "data/kurs"
    route(net, P7_URL, clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, dir)
    assert process([link], environment).complete
    fake_ffmpeg.configure(mode="exit")
    assert encode_jobs(environment.storage).discarded == ["ffmpeg_error"]
    assert load(environment.storage).encoding_jobs == {} and not list((environment.storage.root / "state/parts").iterdir())
    was_read.clear()
    r = process([link], new(environment))
    assert r.complete and r.pending == {dir / "Blatt 1.mp4"}
    assert sum(was_read) == len(clips["aac"].read_bytes())
    assert len(load(environment.storage).encoding_jobs) == 1
    fake_ffmpeg.configure()
    assert encode_jobs(environment.storage).files == {dir / "Blatt 1.mp4"}


def test_dry_run_no_raw_file_no_job_state_byte_identical(net, environment, clips):
    """M17: planned download/encode, nothing else."""
    (environment.storage.root / "state").mkdir()
    (environment.storage.root / "state/.storage.lock").write_bytes(b"")
    route(net, P7_URL, clips["aac"].read_bytes())
    vimp_page(net, clips["aac"].read_bytes())
    youtube_replay(net, clips)
    environment.dry_run = environment.storage.dry_run = True
    dir = environment.storage.root / "data/kurs"
    before = {p.name: p.read_bytes() for p in (environment.storage.root / "state").iterdir()}
    r = process([MediaLink(Kind.VIDEO, P7_URL, 1, dir), MediaLink(Kind.VIMP, V1_URL, 1, dir / "v", 106),
                    MediaLink(Kind.YOUTUBE, YT_LINK, 1, dir)], environment)
    assert r.complete
    assert {p.name: p.read_bytes() for p in (environment.storage.root / "state").iterdir()} == before
    assert not (environment.storage.root / "data").exists()
    kinds = [a for a, _ in environment.storage.planned]
    assert kinds.count("download") == 3 and kinds.count("encode") == 3


def test_integrity_is_over_job_and_service_restored(net, environment, clips, fake_ffmpeg):
    """M18: local deviation of a video → job; the deviating file stays until the takeover."""
    dir = environment.storage.root / "data/kurs"
    route(net, P7_URL, clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, dir)
    process([link], environment)
    destination = dir / "Blatt 1.mp4"
    encode_jobs(environment.storage)
    destination.write_bytes(b"kaputt")
    r = process([link], new(environment))
    assert r.complete and r.pending == {destination} and destination.read_bytes() == b"kaputt"
    assert encode_jobs(environment.storage).files == {destination}
    assert destination.read_bytes() == fake_ffmpeg.output.read_bytes()
    assert load(environment.storage).files[0].sha256 == _sha(destination.read_bytes())


@pytest.mark.parametrize("different", [False, True])
def test_youtube_reversed_order_a_job(net, environment, clips, fake_ffmpeg, tmp_path, different):
    """MZ-R1: run 1 with [a, b], run 2 with [b, a] yields exactly one job for the same source."""
    youtube_replay(net, clips)
    vid = YT_LINK.rsplit("=", 1)[1]
    a = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/a", 11)
    b = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/b", 22)
    destination_a, destination_b = a.dir / f"youtube__{vid}.mp4", b.dir / f"youtube__{vid}.mp4"
    assert process([a, b], environment).pending == {destination_a, destination_b}
    ((k, before),) = load(environment.storage).encoding_jobs.items()
    if different:
        new_clips = tmp_path / "neu"
        new_clips.mkdir()
        for n in ("video", "audio"):
            (new_clips / f"{n}.mp4").write_bytes(clips[n].read_bytes() + b"\0")
        youtube_replay(net, {**clips, "video": new_clips / "video.mp4", "audio": new_clips / "audio.mp4"})
    r = process([b, a], new(environment))
    assert r.complete and r.pending == {destination_a, destination_b}
    s = load(environment.storage)
    ((k2, job),) = s.encoding_jobs.items()
    if different:
        # Switched: new main destination b, the old main destination a is a copy; old raw files are gone.
        assert s.parts[k2]["target"] == str(destination_b.relative_to(environment.storage.root))
        assert job["copies"] == [{"target": str(destination_a.relative_to(environment.storage.root)), "course": 1, "cmid": 11}]
        assert set(s.parts) == set(job["inputs"]) and not set(before["inputs"]) & set(s.parts)
    else:
        assert (k2, job) == (k, before)
    assert sorted(p.stem for p in (environment.storage.root / "state/parts").glob("*.part")) == sorted(job["inputs"])
    assert encode_jobs(environment.storage).files == {destination_a, destination_b}
    assert len(fake_ffmpeg.starts()) == 1


def test_broken_job_without_parts_on_copy_is_switched(net, environment, clips):
    """MZ-R8: job whose input parts are missing, found via a copy destination → refetch and switch (§7.1)."""
    from upb_sync_core.storage.state import save

    youtube_replay(net, clips)
    vid = YT_LINK.rsplit("=", 1)[1]
    a = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/a", 11)
    b = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/b", 22)
    destination_a, destination_b = a.dir / f"youtube__{vid}.mp4", b.dir / f"youtube__{vid}.mp4"
    assert process([a, b], environment).complete
    s = load(environment.storage)
    ((old_k, old),) = s.encoding_jobs.items()
    for e in old["inputs"]:
        del s.parts[e]  # damaged: job without part entries
    save(environment.storage, s)
    r = process([b, a], new(environment))
    assert r.complete, r.error
    assert r.pending == {destination_a, destination_b}
    s = load(environment.storage)
    ((k, job),) = s.encoding_jobs.items()
    assert k != old_k and s.parts[k]["target"] == str(destination_b.relative_to(environment.storage.root))
    assert job["copies"] == [{"target": str(destination_a.relative_to(environment.storage.root)), "course": 1, "cmid": 11}]
    assert sorted(p.stem for p in (environment.storage.root / "state/parts").glob("*.part")) == sorted(job["inputs"])
