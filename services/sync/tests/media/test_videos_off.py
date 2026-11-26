"""EO-F (plan env-options §F; D590): `SYNC_VIDEOS=off` loads no video, the other files as before; what was loaded
before is kept and reported as seen, so that no deletion phase counts it as vanished."""

from dataclasses import replace

import pytest

from helpers.media_routes import range_route, youtube_replay
from helpers.policy_cases import P, P7_URL, V1_URL, YT_LINK
from upb_sync.media import Kind, MediaLink, process
from upb_sync.media.job import is_video
from upb_sync.sources.base import Environment
from upb_sync_core.storage import state as status
from upb_sync_core.storage.state import FileEntry, load
from upb_sync_core.storage.storage import Storage

MP4_URL = f"{P}/pluginfile.php/55/mod_resource/content/0/Vorlesung%201.mp4"


@pytest.fixture
def environment(net, tmp_path):
    return Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register,
                       videos=False)


def links(root):
    folder = root / "data/kurs"
    return {"youtube": MediaLink(Kind.YOUTUBE, YT_LINK, 1, folder, 3), "vimp": MediaLink(Kind.VIMP, V1_URL, 1, folder, 4),
            "video": MediaLink(Kind.VIDEO, P7_URL, 1, folder, 5), "mp4": MediaLink(Kind.FILE, MP4_URL, 1, folder, 6)}


@pytest.mark.parametrize("name", ["youtube", "vimp", "video", "mp4"])
def test_no_request_nothing_written_f1(net, environment, tmp_path, name):
    result = process([links(tmp_path)[name]], environment)
    assert result.complete and not result.files and not result.pending and result.error == ()
    assert net.server.requests == [] and not (tmp_path / "data").exists()
    state = load(environment.storage)
    assert not state.files and not state.parts and not state.encoding_jobs


def test_is_video_by_kind_and_extension_f2(tmp_path):
    found = links(tmp_path)
    assert all(is_video(found[name]) for name in found)
    assert not is_video(MediaLink(Kind.FILE, P7_URL, 1, tmp_path, 1))  # a pdf
    assert not is_video(MediaLink(Kind.FILE, MP4_URL.replace(".mp4", ".mp3"), 1, tmp_path, 1))


def test_other_files_load_as_before_f3(net, environment, tmp_path):
    net.server.routes[("GET", "panda.uni-paderborn.de", "/pluginfile.php/55/mod_resource/content/0/Blatt%201.pdf")] = \
        range_route(b"%PDF " * 50)
    result = process([MediaLink(Kind.FILE, P7_URL, 1, tmp_path / "data/kurs", 1), links(tmp_path)["youtube"]],
                     environment)
    assert result.complete and len(result.files) == 1 and not result.pending and len(net.server.requests) == 1
    assert next(iter(result.files)).read_bytes() == b"%PDF " * 50


def test_open_job_and_loaded_file_stay_seen_without_a_request_f4(net, environment, tmp_path, clips):
    from helpers.encoding_service import encode_jobs

    youtube_replay(net, clips)
    on = replace(environment, videos=True)
    link = links(tmp_path)["youtube"]
    first = process([link], on)
    assert first.complete and len(first.pending) == 1 and not first.files
    state = load(on.storage)
    sent = len(net.server.requests)
    again = process([link], replace(environment))  # the job is still open
    assert again.complete and again.pending == first.pending and not again.files
    assert load(on.storage).encoding_jobs == state.encoding_jobs and load(on.storage).parts == state.parts
    done = encode_jobs(on.storage)
    (video,) = done.files
    before = (video.read_bytes(), video.stat().st_ino)
    later = process([link], replace(environment))  # the file is confirmed
    assert later.complete and later.files == frozenset({video}) and not later.pending
    assert (video.read_bytes(), video.stat().st_ino) == before
    assert len(net.server.requests) == sent


def test_two_single_files_of_one_source_both_stay_seen_eo_r1(net, environment, tmp_path):
    """EO-R1: single-file activities of one video source in one folder are told apart by name; each link finds its
    own file, not the first one of the source."""
    import hashlib
    from urllib.parse import urlsplit

    folder = tmp_path / "data/kurs"
    folder.mkdir(parents=True)
    state = status.State()
    for name in ("A.mp4", "B.mp4"):
        body = name.encode()
        (folder / name).write_bytes(body)
        state.files.append(FileEntry(urlsplit(MP4_URL).path, None, len(body), None, hashlib.sha256(body).hexdigest(),
                                     f"data/kurs/{name}"))
    status.save(environment.storage, state)
    found = [MediaLink(Kind.FILE, MP4_URL, 1, folder, cmid, name=name) for cmid, name in ((6, "A.mp4"), (7, "B.mp4"))]
    result = process(found, environment)
    assert result.complete and result.files == {folder / "A.mp4", folder / "B.mp4"} and not result.pending
    assert net.server.requests == []
