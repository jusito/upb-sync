"""Counter-checks from the independent initial AP-E review (73e06cb6), 2026-10-27."""

from dataclasses import replace
from urllib.parse import urlsplit
import pytest
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import State, load
from upb_sync_core.media.download import Loader
from upb_sync.media import Kind, MediaLink, process
from upb_sync_core.net.response import NetError
from upb_sync_core.net.context import Origin
from upb_sync.sources.base import Environment
from helpers.encoding_service import encode_jobs
from helpers.media_routes import range_route
from helpers.policy_cases import P
from helpers.hash_oracle import hash_oracle  # noqa: F401  (DP2: digests written equal a fresh read)

pytestmark = pytest.mark.usefixtures("hash_oracle")


def bind(net, url, data, **kwargs):
    net.context.remember_link(url, Origin("P5", 1))
    u = urlsplit(url)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(data, **kwargs)


@pytest.mark.parametrize("kind", [Kind.FILE, Kind.VIDEO])
def test_distinct_video_filenames_survive(net, tmp_path, clips, kind):
    a = Storage(tmp_path, net.register, net.log)
    env = Environment(net.client, net.context, a, net.log, net.register)
    urls = [P + "/pluginfile.php/55/mod_folder/content/0/lecture." + ext for ext in ("avi", "mov")]
    for url, clip in zip(urls, ("aac", "still")):
        bind(net, url, clips[clip].read_bytes(), **{"Content-Type": "video/mp4"})
    result = process([MediaLink(kind, url, 1, tmp_path / "data/kurs") for url in urls], env)
    assert result.complete, result.error
    encoded = encode_jobs(a)
    persisted = load(a)
    print(
        "COLLISION",
        kind,
        "discarded=",
        encoded.discarded,
        "files=",
        len(encoded.files),
        "state_sources=",
        [e.source_path for e in persisted.files],
    )
    assert encoded.discarded == [] and len(encoded.files) == 2


def test_resume_is_bound_to_source(net, tmp_path):
    a = Storage(tmp_path, net.register, net.log)
    loader = Loader(net.client, a, State())
    target = tmp_path / "data/kurs/file.pdf"
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.pdf"
    new = P + "/pluginfile.php/66/mod_resource/content/0/file.pdf"
    bind(net, old, b"a" * 200000, abort_after=100000)
    with pytest.raises(NetError):
        loader.load(old, 1, target)
    bind(net, new, b"b" * 200000)
    loader = Loader(net.client, a, load(a))
    r = loader.load(new, 1, target)
    loader.confirm(r, target)
    data = target.read_bytes()
    print(
        "RESUME",
        "prefix_old=",
        data.startswith(b"a" * 65536),
        "suffix_new=",
        data.endswith(b"b" * 134464),
        "range=",
        net.server.requests[-1].header.get("Range"),
    )
    assert data == b"b" * 200000


def test_complete_source_reuse_is_bound_to_source(net, tmp_path):
    a = Storage(tmp_path, net.register, net.log)
    loader = Loader(net.client, a, State())
    target = tmp_path / "data/kurs/file.mp4"
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.mp4"
    new = P + "/pluginfile.php/66/mod_resource/content/0/file.mp4"
    bind(net, old, b"a" * 200000)
    loader.load(old, 1, target)
    bind(net, new, b"b" * 200000)
    loader = Loader(net.client, a, load(a))
    r = loader.load(new, 1, target)
    print(
        "COMPLETE_CACHE",
        "source_changed=",
        r.source_path == urlsplit(new).path,
        "reused_old_bytes=",
        r.part.read_bytes() == b"a" * 200000,
    )
    assert r.part.read_bytes() == b"b" * 200000


def test_source_switch_through_public_api(net, tmp_path):
    a = Storage(tmp_path, net.register, net.log)
    env = Environment(net.client, net.context, a, net.log, net.register)
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.pdf"
    new = P + "/pluginfile.php/66/mod_resource/content/0/file.pdf"
    bind(net, old, b"a" * 200000, abort_after=100000)
    assert not process([MediaLink(Kind.FILE, old, 1, tmp_path / "data/kurs")], env).complete
    bind(net, new, b"b" * 200000)
    result = process([MediaLink(Kind.FILE, new, 1, tmp_path / "data/kurs")], replace(env))
    assert result.complete
    data = next(iter(result.files)).read_bytes()
    print(
        "PUBLIC_API_MIX",
        "complete=",
        result.complete,
        "old_byte_count=",
        data.count(b"a"),
        "new_byte_count=",
        data.count(b"b"),
    )
    assert data == b"b" * 200000


def test_all_output_audio_tracks_are_aac(net, tmp_path, clips):
    import subprocess, json
    from test_video import encode_video  # service path: encode_stream, then storage

    a = Storage(tmp_path, net.register, net.log)
    source = tmp_path / "state/parts/mixed.part"
    source.parent.mkdir(parents=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(clips["aac"]),
            "-i",
            str(clips["mp3"]),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-map",
            "1:a:0",
            "-c",
            "copy",
            "-f",
            "mp4",
            "-y",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    target = tmp_path / "data/out.mp4"
    encode_video(source, target, a, net.register, net.log)
    streams = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(target)])
    )["streams"]
    audio = [s["codec_name"] for s in streams if s["codec_type"] == "audio"]
    print("OUTPUT_AUDIO_CODECS", audio)
    assert audio and all(codec == "aac" for codec in audio)


def test_download_preserves_adapter_metadata_namespace(net, tmp_path):
    from upb_sync_core.storage.state import FileEntry, save
    from upb_sync_core.media.download import sha256

    a = Storage(tmp_path, net.register, net.log)
    target = tmp_path / "data/kurs/aktivitaet.json"
    a.write(target, b'{"cmid":101}')
    save(
        a,
        State(
            files=[
                FileEntry("panda/aktivitaet/101", None, None, None, sha256(target), "data/kurs/aktivitaet.json")
            ]
        ),
    )
    env = Environment(net.client, net.context, a, net.log, net.register)
    url = P + "/pluginfile.php/55/mod_resource/content/0/aktivitaet.json"
    bind(net, url, b"attachment-content")
    result = process([MediaLink(Kind.FILE, url, 1, target.parent)], env)
    print(
        "ADAPTER_NAME",
        "complete=",
        result.complete,
        "original_preserved=",
        target.read_bytes() == b'{"cmid":101}',
        "source_entry_count=",
        len(load(a).files),
    )
    assert result.complete and target.read_bytes() == b'{"cmid":101}'


@pytest.mark.parametrize("complete", [False, True])
@pytest.mark.parametrize("change", [False, True])
def test_source_binding_over_persisted_loader_runs(net, tmp_path, complete, change):
    a = Storage(tmp_path, net.register, net.log)
    target = tmp_path / "data/kurs/file.mp4"
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.mp4"
    new = P + f"/pluginfile.php/{66 if change else 55}/mod_resource/content/0/file.mp4"
    bind(net, old, b"a" * 200000, abort_after=None if complete else 100000)
    loader = Loader(net.client, a, State())
    if complete:
        loader.load(old, 1, target)
    else:
        with pytest.raises(NetError):
            loader.load(old, 1, target)
    persisted = load(a)
    key = loader.entry_key(target)
    assert persisted.parts[key].get("source_identity")
    bind(net, new, (b"b" if change else b"a") * 200000)
    loader = Loader(net.client, a, load(a))
    r = loader.load(new, 1, target)
    assert r.part.read_bytes() == (b"b" if change else b"a") * 200000
    assert net.server.requests[-1].header["Range"] == (
        "bytes=65536-" if not complete and not change else "bytes=0-"
    )


@pytest.mark.parametrize("complete", [False, True])
@pytest.mark.parametrize("change", [False, True])
def test_source_binding_over_persisted_media_runs(net, tmp_path, complete, change):
    a = Storage(tmp_path, net.register, net.log)
    env = Environment(net.client, net.context, a, net.log, net.register)
    old = P + "/pluginfile.php/55/mod_resource/content/0/file.pdf"
    new = P + f"/pluginfile.php/{66 if change else 55}/mod_resource/content/0/file.pdf"
    bind(net, old, b"a" * 200000, abort_after=None if complete else 100000)
    if complete:
        # Complete source after an aborted make-visible step: no file entry reserves the name.
        Loader(net.client, a, State()).load(old, 1, tmp_path / "data/kurs/file.pdf")
    else:
        assert not process([MediaLink(Kind.FILE, old, 1, tmp_path / "data/kurs")], env).complete
    bind(net, new, (b"b" if change else b"a") * 200000)
    result = process([MediaLink(Kind.FILE, new, 1, tmp_path / "data/kurs")], replace(env))
    assert result.complete
    assert next(iter(result.files)).read_bytes() == (b"b" if change else b"a") * 200000


def test_query_values_stay_only_in_digest(net, tmp_path):
    import secrets

    secret = secrets.token_hex(16)
    net.register.remember(secret)
    a = Storage(tmp_path, net.register, net.log)
    url = "https://videos.uni-paderborn.de/getMedium/" + secrets.token_hex(16) + ".mp4?token=" + secret
    net.context.remember_link(url, Origin("V1", 1))
    u = urlsplit(url)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"video")
    loader = Loader(net.client, a, State())
    loader.load(url, 1, tmp_path / "data/video.mp4", source_path="vimp/m106")
    payload = (tmp_path / "state/state.json").read_text()
    assert secret not in payload and "token" not in payload and "/getMedium/" not in payload
    assert "source_identity" in payload


@pytest.mark.parametrize("kind", [Kind.FILE, Kind.VIDEO])
def test_mp4_collisions_stay_in_follow_up_run_and_reversed_order_stable(
    net, tmp_path, clips, kind, monkeypatch
):
    from upb_sync_encode_videos.mp4info import inspect

    a = Storage(tmp_path, net.register, net.log)
    env = Environment(net.client, net.context, a, net.log, net.register)
    urls = [P + "/pluginfile.php/55/mod_folder/content/0/lecture." + ext for ext in ("avi", "mov")]
    links = []
    for url, clip in zip(urls, ("aac", "still")):
        bind(net, url, clips[clip].read_bytes(), **{"Content-Type": "video/mp4"})
        links.append(MediaLink(kind, url, 1, tmp_path / "data/kurs"))
    assert process(links, env).complete
    parts = load(a).parts
    assert len(parts) == 2 and len({t["target"] for t in parts.values()}) == 2
    for key, part in parts.items():
        assert key == env._media_run.loader.entry_key(tmp_path / part["target"])
        assert (tmp_path / "state/parts" / f"{key}.part").exists()
    first = encode_jobs(a)
    assert first.discarded == [] and len(first.files) == 2
    before = {p: p.read_bytes() for p in first.files}
    state = load(a)
    assert {e.local_path for e in state.files} == {str(p.relative_to(tmp_path)) for p in first.files}
    for e in state.files:
        assert inspect(tmp_path / e.local_path).audio == e.source_path.endswith("lecture.avi")

    def forbidden(*args, **kwargs):
        raise AssertionError("Unveränderte Videos erneut geladen")

    monkeypatch.setattr(a, "write_part", forbidden)
    second = process(reversed(links), replace(env))
    assert second.complete and second.files == first.files
    assert load(a).encoding_jobs == {}
    assert {p: p.read_bytes() for p in second.files} == before


@pytest.mark.parametrize(
    "name",
    [
        "instructions.md",
        "Instructions.md",
        "events.json",
        "events.md",
        "grades.md",
        "timetable.json",
        "feedback.md",
        "review-123.md",
        "Review-2.md",
    ],
)
@pytest.mark.parametrize("present", [False, True])
def test_adapter_namespace_is_reserved_before_download(net, tmp_path, name, present):
    from dataclasses import asdict
    from upb_sync_core.storage.state import FileEntry, save
    from upb_sync_core.media.download import sha256

    a = Storage(tmp_path, net.register, net.log)
    destination = tmp_path / "data/kurs" / name
    before = None
    if present:
        a.write(destination, b"adapter-metadaten")
        before = FileEntry("panda/adapter/101", None, 17, None, sha256(destination), str(destination.relative_to(tmp_path)))
        save(a, State(files=[before]))
    env = Environment(net.client, net.context, a, net.log, net.register)
    url = P + "/pluginfile.php/55/mod_resource/content/0/" + name
    bind(net, url, b"download")
    r = process([MediaLink(Kind.FILE, url, 1, destination.parent)], env)
    assert r.complete and len(r.files) == 1
    download = next(iter(r.files))
    assert download != destination and download.read_bytes() == b"download"
    assert "~" in download.name and download.suffix == destination.suffix
    if present:
        assert destination.read_bytes() == b"adapter-metadaten"
        afterwards = next(e for e in load(a).files if e.local_path == before.local_path)
        assert asdict(afterwards) == asdict(before)
    else:
        assert not destination.exists()


def test_normal_filename_in_adapter_dir_stays_unchanged(net, tmp_path):
    a = Storage(tmp_path, net.register, net.log)
    env = Environment(net.client, net.context, a, net.log, net.register)
    url = P + "/pluginfile.php/55/mod_resource/content/0/notizen.json"
    bind(net, url, b"download")
    destination = tmp_path / "data/kurs/notizen.json"
    r = process([MediaLink(Kind.FILE, url, 1, destination.parent)], env)
    assert r.complete and r.files == {destination} and destination.read_bytes() == b"download"


@pytest.mark.parametrize("codecs", [("aac", "mp3"), ("mp3", "aac"), ("aac", "aac")])
def test_all_mapped_audio_tracks_are_provably_aac(net, tmp_path, clips, codecs):
    import json, subprocess
    from upb_sync_encode_videos.mp4info import inspect
    from test_video import encode_video  # service path: encode_stream, then storage

    a = Storage(tmp_path, net.register, net.log)
    source = tmp_path / "state/parts/multi.part"
    source.parent.mkdir(parents=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(clips[codecs[0]]),
            "-i",
            str(clips[codecs[1]]),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-map",
            "1:a:0",
            "-c",
            "copy",
            "-f",
            "mp4",
            "-y",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    info = inspect(source)
    assert info.audio and info.aac == all(c == "aac" for c in codecs)
    target = tmp_path / "data/multi.mp4"
    encode_video(source, target, a, net.register, net.log, audio="copy")
    streams = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(target)])
    )["streams"]
    assert [s["codec_name"] for s in streams if s["codec_type"] == "audio"] == ["aac", "aac"]
    if codecs == ("aac", "aac"):
        for nr in (0, 1):

            def md5(p):
                return subprocess.check_output(
                    ["ffmpeg", "-v", "error", "-i", str(p), "-map", f"0:a:{nr}", "-c", "copy", "-f", "md5", "-"]
                )

            assert md5(source) == md5(target)


@pytest.mark.parametrize("change", [False, True])
@pytest.mark.parametrize("confirmed", [False, True])
def test_youtube_generic_path_binds_query_resource_and_full_cache(net, tmp_path, change, confirmed, monkeypatch):
    from upb_sync_core.net.response import Reply
    from upb_sync_core.media.download import sha256
    from helpers.policy_cases import YT_LINK

    a = Storage(tmp_path, net.register, net.log)
    destination = tmp_path / "data/youtube.mp4"
    old = (
        "https://rr1---sn-test.googlevideo.com/videoplayback?itag=137&id=representation-one&sig=synthetic-signature-one"
    )
    new = (
        old.replace("representation-one", "representation-two").replace("signature-one", "signature-two")
        if change
        else old
    )
    call = net.context.start_ytdlp(YT_LINK, 1)
    net.context.remember_link(old, Origin("Y2", call=call.id, video=call.video))

    def media(req):
        return range_route((b"b" if "representation-two" in req.path else b"a") * 10000)(req)

    net.server.routes[("GET", "rr1---sn-test.googlevideo.com", "/videoplayback")] = media
    loader = Loader(net.client, a, State())
    ds, versions, _ = loader.load_youtube(
        [{"url": old, "format_id": "137", "filesize": 10000}], 1, destination, "youtube/" + call.video
    )
    if confirmed:
        a.write(destination, b"kodiert")
        loader.enter(ds[0], destination, sha256=sha256(destination), encoded=True, tracks=versions)
    net.context.stop_ytdlp(call)
    call = net.context.start_ytdlp(YT_LINK, 1)
    net.context.remember_link(new, Origin("Y2", call=call.id, video=call.video))
    if not change:
        stream = Reply.stream

        def forbidden(self, *args, **kwargs):
            if self.head.get("content-range", "").startswith("bytes 0-0/"):  # head round (plan Medien-zweistufig §10)
                return stream(self, *args, **kwargs)
            raise AssertionError("Gleiche Ressource erneut geladen")

        monkeypatch.setattr(Reply, "stream", forbidden)
    loader = Loader(net.client, a, load(a))
    ds, versions, equal = loader.load_youtube(
        [{"url": new, "format_id": "137", "filesize": 10000}], 1, destination, "youtube/" + call.video
    )
    assert equal == (confirmed and not change)
    if not equal:
        assert ds[0].part.read_bytes() == (b"b" if change else b"a") * 10000
    unparsed = (tmp_path / "state/state.json").read_text()
    for forbidden in ("representation-one", "representation-two", "synthetic-signature", "videoplayback?"):
        assert forbidden not in unparsed
    net.context.stop_ytdlp(call)


def test_existing_adapter_state_protects_also_not_fixed_names(net, tmp_path):
    from dataclasses import asdict
    from upb_sync_core.storage.state import FileEntry, save
    from upb_sync_core.media.download import sha256

    a = Storage(tmp_path, net.register, net.log)
    destination = tmp_path / "data/kurs/adapter-export.txt"
    a.write(destination, b"metadaten")
    old = FileEntry("panda/adapter/101", None, 9, None, sha256(destination), str(destination.relative_to(tmp_path)))
    save(a, State(files=[old]))
    env = Environment(net.client, net.context, a, net.log, net.register)
    url = P + "/pluginfile.php/55/mod_resource/content/0/adapter-export.txt"
    bind(net, url, b"download")
    r = process([MediaLink(Kind.FILE, url, 1, destination.parent)], env)
    assert r.complete and destination not in r.files and destination.read_bytes() == b"metadaten"
    assert asdict(next(e for e in load(a).files if e.local_path == old.local_path)) == asdict(old)


@pytest.mark.parametrize("classification", ["kind", "mime"])
@pytest.mark.parametrize("failed_attempt", [False, True])
def test_unchanged_raw_mp4_is_on_video_classification_encoded(
    net, tmp_path, clips, monkeypatch, classification, failed_attempt
):
    from contextlib import contextmanager
    from upb_sync_core.net.response import Reply
    from upb_sync_encode_videos.mp4info import inspect
    from upb_sync_encode_videos import encoding_service

    a = Storage(tmp_path, net.register, net.log)
    env = Environment(net.client, net.context, a, net.log, net.register)
    url = P + "/pluginfile.php/55/mod_resource/content/0/lecture.mp4"
    original = clips["aac"].read_bytes()
    bind(net, url, original)
    link = MediaLink(Kind.FILE, url, 1, tmp_path / "data/kurs")
    first = process([link], env)
    target = tmp_path / "data/kurs/lecture.mp4"
    assert first.complete and first.files == {target} and target.read_bytes() == original
    assert not load(a).files[0].encoded and not inspect(target).faststart
    if classification == "kind":
        link = replace(link, kind=Kind.VIDEO)
    else:
        bind(net, url, original, **{"Content-Type": "video/mp4"})
    stream = Reply.stream
    bodies = []

    def count(self, *args, **kwargs):
        for chunk in stream(self, *args, **kwargs):
            bodies.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Reply, "stream", count)
    second_env = replace(env)
    second = process([link], second_env)
    assert second.complete and not second.files and second.pending == {target}
    assert target.read_bytes() == original and not load(a).files[0].encoded and bodies == []
    # A second run before the takeover confirms the open job without body and without copy.
    (job,) = load(a).encoding_jobs
    repeated = process([link], replace(env))
    assert repeated.pending == {target} and bodies == [] and list(load(a).encoding_jobs) == [job]
    if failed_attempt:
        # D63: encoding error → job and raw copy discarded; the raw inventory stays, the next run re-queues.
        from upb_sync_core.output.errors import ErrorCode
        from upb_sync_core.net.subprocesses import FfmpegError

        @contextmanager
        def fails(*args, **kwargs):
            raise FfmpegError(ErrorCode.FFMPEG_ERROR)
            yield

        with monkeypatch.context() as m:
            m.setattr(encoding_service, "encode_stream", fails)
            assert encode_jobs(a).discarded == ["ffmpeg_error"]
        assert target.read_bytes() == original and not load(a).files[0].encoded
        assert not load(a).parts and not load(a).encoding_jobs
        repeated = process([link], replace(env))
        assert repeated.complete and repeated.pending == {target} and bodies == []
    encoded = encode_jobs(a)
    assert encoded.discarded == [] and encoded.files == {target}
    assert load(a).files[0].encoded
    assert inspect(target).faststart and b"crf=27.0" in target.read_bytes()
    assert b"subme=10" in target.read_bytes() and b"me=umh" in target.read_bytes()
    # Already correctly encoded: in the next run neither a source copy nor a job.
    afterwards = target.read_bytes()

    def forbidden(*args, **kwargs):
        raise AssertionError("Bereits kodiertes unverändertes Video erneut verarbeitet")

    monkeypatch.setattr(a, "write_part", forbidden)
    third = process([link], replace(env))
    assert third.complete and third.files == {target} and not third.pending
    assert load(a).encoding_jobs == {} and target.read_bytes() == afterwards
