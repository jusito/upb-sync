"""RD7 (plan readability §5.2, §5.4): videos are `<owner>.mp4`; a changed wish name renames, never reloads."""

from helpers.encoding_service import encode_jobs
from helpers.media_routes import youtube_replay
from helpers.policy_cases import V1_URL, YT_LINK
from upb_sync_core.storage.state import load
from upb_sync.media import Kind, MediaLink, process
from upb_sync.media.sync import _video_names
from upb_sync_core.net.context import Origin, Role
from upb_sync_core.net.response import Reply
from media.test_two_stage import environment, vimp_page  # noqa: F401 (fixture)


def test_owner_names_and_counter_by_video_id(tmp_path):
    dir = tmp_path / "data/k"
    b = MediaLink(Kind.YOUTUBE, "https://www.youtube.com/watch?v=BBBBBBBBBBB", 1, dir, 7, "Vorlesung: Teil 1")
    a = MediaLink(Kind.YOUTUBE, "https://www.youtube.com/watch?v=AAAAAAAAAAA", 1, dir, 7, "Vorlesung: Teil 1")
    v = MediaLink(Kind.VIMP, V1_URL, 1, dir / "06 Video", 106, "Video 1")
    for links in ([b, a, v], [v, a, b]):
        names = _video_names(links)
        assert names[(dir, "youtube/AAAAAAAAAAA")] == "Vorlesung - Teil 1.mp4"
        assert names[(dir, "youtube/BBBBBBBBBBB")] == "Vorlesung - Teil 1 (2).mp4"
        assert names[(dir / "06 Video", "vimp/m106")] == "Video 1.mp4"


def test_vimp_renamed_activity_renames_file_without_download(net, environment, clips, monkeypatch):  # noqa: F811
    root = environment.storage.root
    vimp_page(net, clips["aac"].read_bytes())
    old = MediaLink(Kind.VIMP, V1_URL, 1, root / "data/k/01 Video", 106, "Video")
    assert process([old], environment).complete
    encode_jobs(environment.storage)
    (entry,) = load(environment.storage).files
    assert entry.local_path == "data/k/01 Video/Video.mp4"
    inode = (root / entry.local_path).stat().st_ino
    bodies = []
    original = Reply.stream
    monkeypatch.setattr(Reply, "stream", lambda reply, *a, **kw: (bodies.append(reply.url), (yield from original(reply, *a, **kw))))
    new = MediaLink(Kind.VIMP, V1_URL, 1, root / "data/k/01 Video", 106, "Video neu")
    result = process([new], environment)
    assert result.complete and result.files == {root / "data/k/01 Video/Video neu.mp4"}
    state = load(environment.storage)
    (entry,) = state.files
    assert entry.local_path == "data/k/01 Video/Video neu.mp4" and not state.encoding_jobs
    assert (root / entry.local_path).stat().st_ino == inode and not (root / "data/k/01 Video/Video.mp4").exists()
    assert not [b for b in bodies if "getMedium" in b]  # no download: only the version check of the source


def test_open_youtube_job_follows_main_target_and_copy(net, environment, clips):  # noqa: F811
    """The open job keeps its key; main target (parts) and copy follow the new name; the service encodes there."""
    root = environment.storage.root
    net.context.set_role(5, Role.STUDENT)
    net.context.remember_link(YT_LINK, Origin("P4", 5))
    youtube_replay(net, clips)
    one = MediaLink(Kind.YOUTUBE, YT_LINK, 1, root / "data/eins", 11, "Alt")
    five = MediaLink(Kind.YOUTUBE, YT_LINK, 5, root / "data/fuenf", 55, "Alt")
    assert process([one], environment).complete and process([five], environment).complete
    (key,) = load(environment.storage).encoding_jobs
    media = sum(a.host.endswith("googlevideo.com") for a in net.server.requests)
    r1 = process([MediaLink(Kind.YOUTUBE, YT_LINK, 1, root / "data/eins", 11, "Neu")], environment)
    r5 = process([MediaLink(Kind.YOUTUBE, YT_LINK, 5, root / "data/fuenf", 55, "Neu")], environment)
    assert r1.pending == {root / "data/eins/Neu.mp4"} and r5.pending == {root / "data/fuenf/Neu.mp4"}
    state = load(environment.storage)
    assert list(state.encoding_jobs) == [key]
    assert state.parts[state.encoding_jobs[key]["inputs"][0]]["target"] == "data/eins/Neu.mp4"
    assert [c["target"] for c in state.encoding_jobs[key]["copies"]] == ["data/fuenf/Neu.mp4"]
    assert sum(a.host.endswith("googlevideo.com") for a in net.server.requests) == media
    result = encode_jobs(environment.storage)
    assert result.files == {root / "data/eins/Neu.mp4", root / "data/fuenf/Neu.mp4"}
    assert not (root / "data/eins/Alt.mp4").exists() and not (root / "data/fuenf/Alt.mp4").exists()
