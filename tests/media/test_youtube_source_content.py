"""YouTube source content (plan Medien-zweistufig §4.2, §7.1, §10; M22): do not re-encode byte-identical sources."""

import hashlib
import json
from dataclasses import replace

import pytest

from helpers.encoding_service import encode_jobs
from helpers.media_routes import youtube_replay
from helpers.policy_cases import YT_LINK
from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import FileEntry, load
from upb_sync.media import Kind, MediaLink, process
from upb_sync_core.media.encoding import source_content
from upb_sync_core.net.response import Reply
from upb_sync.sources.base import Environment
from helpers.hash_oracle import hash_oracle  # noqa: F401  (DP2: digests written equal a fresh read)

pytestmark = pytest.mark.usefixtures("hash_oracle")

VID = YT_LINK.rsplit("=", 1)[1]


@pytest.fixture
def environment(net, tmp_path):
    return Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)


def signed(net, clips, nr, **kw):
    """New signed track URIs per run (`sig`), as YouTube hands them out for every yt-dlp call."""
    def change(player):
        for s in player["streamingData"]["adaptiveFormats"]:
            s["url"] += f"&sig=synthetic{nr}"
    youtube_replay(net, clips, change=change, **kw)


def media_bytes(monkeypatch):
    was_read = []
    stream = Reply.stream

    def count(self, *a, **kw):
        for chunk in stream(self, *a, **kw):
            if self.rule == "Y3":
                was_read.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Reply, "stream", count)
    return was_read


@pytest.fixture
def encoded(net, environment, clips, fake_ffmpeg):
    signed(net, clips, 1)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    destination = environment.storage.root / "data/kurs/video.mp4"
    assert encode_jobs(environment.storage).files == {destination}
    (e,) = load(environment.storage).files
    hashes = [hashlib.sha256(clips[n].read_bytes()).hexdigest() for n in ("video", "audio")]
    assert e.source_content_sha256 == source_content(f"youtube/{VID}", hashes)
    return link, destination, e


def test_new_signed_uri_same_bytes_no_job(net, environment, clips, encoded, monkeypatch):
    link, destination, old = encoded
    before = destination.read_bytes(), destination.stat().st_mtime_ns
    signed(net, clips, 2)
    was_read = media_bytes(monkeypatch)
    r = process([link], replace(environment))
    assert r.complete and r.files == {destination} and not r.pending
    assert sum(was_read) == 2 + clips["video"].stat().st_size + clips["audio"].stat().st_size  # bodies loaded
    s = load(environment.storage)
    assert s.encoding_jobs == {} and s.parts == {} and not list((environment.storage.root / "state/parts").iterdir())
    assert (destination.read_bytes(), destination.stat().st_mtime_ns) == before
    (new,) = s.files
    assert new.source_content_sha256 == old.source_content_sha256 and new.sha256 == old.sha256
    assert [x["source_identity"] for x in new.tracks] != [x["source_identity"] for x in old.tracks]


def test_changed_bytes_yield_job(net, environment, clips, encoded, tmp_path):
    link, destination, old = encoded
    different = tmp_path / "anders"
    different.mkdir()
    for n in ("video", "audio"):
        (different / f"{n}.mp4").write_bytes(clips[n].read_bytes() + b"\0")
    signed(net, {**clips, "video": different / "video.mp4", "audio": different / "audio.mp4"}, 2)
    r = process([link], replace(environment))
    assert r.complete and r.pending == {destination} and not r.files
    (job,) = load(environment.storage).encoding_jobs.values()
    assert job["source_content_sha256"] != old.source_content_sha256


def test_open_job_same_content_stays(net, environment, clips):
    signed(net, clips, 1)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    before = load(environment.storage).encoding_jobs
    parts = sorted((environment.storage.root / "state/parts").iterdir())
    signed(net, clips, 2)
    r = process([link], replace(environment))
    assert r.complete and len(r.pending) == 1
    assert load(environment.storage).encoding_jobs == before
    assert sorted((environment.storage.root / "state/parts").iterdir()) == parts


@pytest.mark.parametrize("source_path,allowed", [(f"youtube/{VID}", True), ("vimp/m106", True),
                                               ("/pluginfile.php/55/mod_resource/content/0/Blatt 1.mp4", False)])
def test_source_content_allowed_for_youtube_rejected_for_direct_videos(environment, source_path, allowed):
    e = FileEntry(source_path, None, 3, None, "0" * 64, "data/v.mp4", encoded=True)
    e.source_content_sha256 = "1" * 64
    if allowed:
        status.save(environment.storage, status.State(files=[e]))
        assert load(environment.storage).files == [e]
    else:
        with pytest.raises(ValueError):
            status.save(environment.storage, status.State(files=[e]))
