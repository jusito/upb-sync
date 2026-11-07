from dataclasses import replace
import pytest
from upb_sync.media import Kind, MediaLink, process
from helpers.encoding_service import encode_jobs
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import load
from upb_sync.sources.base import Environment
from helpers.policy_cases import P7_URL
from helpers.media_routes import range_route
from urllib.parse import urlsplit
from helpers.hash_oracle import hash_oracle  # noqa: F401  (DP2: digests written equal a fresh read)

pytestmark = pytest.mark.usefixtures("hash_oracle")


@pytest.fixture
def environment(net, tmp_path):
    return Environment(
        net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)


def test_sync_file_and_error(net, environment):
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"datei")
    link = MediaLink(Kind.FILE, P7_URL, 1, environment.storage.root / "data/kurs")
    r = process([link, replace(link, url=P7_URL.replace("Blatt%201", "unknown"))], environment)
    assert not r.complete and len(r.files) == 1
    assert next(iter(r.files)).read_bytes() == b"datei"


def test_encoding_first_in_service(net, environment, clips, monkeypatch):
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, environment.storage.root / "data/kurs")
    r = process([link], environment)
    assert r.complete and not r.files and len(r.pending) == 1
    assert not list((environment.storage.root / "data").rglob("*.mp4"))
    e = encode_jobs(environment.storage)
    assert len(e.files) == 1 and e.files == r.pending
    assert next(iter(e.files)).exists()


def test_youtube_complete_replay(net, environment, clips):
    from helpers.media_routes import youtube_replay
    from helpers.policy_cases import YT_LINK

    youtube_replay(net, clips)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")
    r = process([link], environment)
    assert r.complete, r.error
    assert net.context.current_call is None
    e = encode_jobs(environment.storage)
    assert e.discarded == [] and len(e.files) == 1
    assert all(z.get("rule") in ("Y1", "Y2", "Y3", None) for z in net.log_lines())
    assert not any(z.get("method") and z.get("error") for z in net.log_lines())
    assert all("Cookie" not in a.header for a in net.server.requests)


@pytest.mark.parametrize("change", ["unveraendert", "etag", "lokal", "geloescht"])
def test_video_follow_up_run_version_and_integrity(net, environment, clips, monkeypatch, change):
    u = urlsplit(P7_URL)
    key = ("GET", u.hostname, u.path)
    net.server.routes[key] = range_route(clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    destination = next(iter(encode_jobs(environment.storage).files))
    old = destination.read_bytes()
    if change == "etag":
        net.server.routes[key] = range_route(clips["aac"].read_bytes(), etag='"v2"')
    if change == "lokal":
        destination.write_bytes(b"kaputt")
    if change == "geloescht":
        destination.unlink()
    new = replace(environment)
    if change == "unveraendert":

        def forbidden(*a, **kw):
            raise AssertionError("Body bei unveränderter Quelle")

        monkeypatch.setattr(new.storage, "write_part", forbidden)
    r = process([link], new)
    assert r.complete, r.error
    if change == "unveraendert":
        assert r.files == {destination} and not r.pending and encode_jobs(new.storage).files == set()
    else:
        assert r.pending == {destination} and encode_jobs(new.storage).files == {destination}
    assert destination.read_bytes() == old


def test_after_encoding_error_refetch_with_body(net, environment, clips, monkeypatch):
    """D63: the service discards job and raw file; the next sync reloads the original."""
    from contextlib import contextmanager
    from upb_sync_encode_videos import encoding_service
    from upb_sync_core.net.subprocesses import FfmpegError
    from upb_sync_core.output.errors import ErrorCode
    from upb_sync_core.net.response import Reply

    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, environment.storage.root / "data/kurs")

    @contextmanager
    def error(*a, **kw):
        raise FfmpegError(ErrorCode.FFMPEG_ERROR)
        yield

    assert process([link], environment).complete
    with monkeypatch.context() as m:
        m.setattr(encoding_service, "encode_stream", error)
        assert encode_jobs(environment.storage).discarded == ["ffmpeg_error"]
    assert list((environment.storage.root / "state/parts").glob("*.part")) == []
    new = replace(environment)
    was_read = []
    stream = Reply.stream

    def count(self, *a, **kw):
        for chunk in stream(self, *a, **kw):
            was_read.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Reply, "stream", count)
    assert process([link], new).complete
    assert sum(was_read) == len(clips["aac"].read_bytes())
    assert len(encode_jobs(new.storage).files) == 1


def test_youtube_in_run_only_once_load_and_local_copy(net, environment, clips, monkeypatch):
    from helpers.media_routes import youtube_replay
    from helpers.policy_cases import YT_LINK
    from upb_sync_core.net.response import Reply

    youtube_replay(net, clips)
    stream = Reply.stream
    media_bytes = []

    def count(self, *args, **kwargs):
        for chunk in stream(self, *args, **kwargs):
            if self.rule == "Y3":
                media_bytes.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Reply, "stream", count)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")
    r = process([link, replace(link, dir=link.dir / "weitere")], environment)
    assert r.complete and len(r.pending) == 2
    # per track a one-byte head round plus the complete track in pieces (plan Medien-zweistufig §10)
    assert sum(media_bytes) == 2 + clips["video"].stat().st_size + clips["audio"].stat().st_size
    (job,) = load(environment.storage).encoding_jobs.values()
    assert len(job["copies"]) == 1
    e = encode_jobs(environment.storage)
    assert len(e.files) == 2
    assert len({p.read_bytes() for p in e.files}) == 1


def test_youtube_follow_up_run_unchanged_no_bodies_or_encoding(net, environment, clips, monkeypatch):
    from helpers.media_routes import youtube_replay
    from helpers.policy_cases import YT_LINK

    youtube_replay(net, clips)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    destination = next(iter(encode_jobs(environment.storage).files))

    def forbidden(*a, **kw):
        raise AssertionError("Unverändertes Video neu geladen")

    monkeypatch.setattr(environment.storage, "write_part", forbidden)
    new = replace(environment)
    r = process([link], new)
    assert r.complete and r.files == {destination} and not r.pending
    assert encode_jobs(new.storage).files == set()


def test_remaining_files_after_status_error_further(net, environment):
    from upb_sync_core.net.context import Origin
    from helpers.policy_cases import P

    urls = [P + f"/pluginfile.php/55/mod_resource/content/0/{i}.pdf" for i in range(3)]
    for i, url in enumerate(urls):
        net.context.remember_link(url, Origin("P5", 1))
        u = urlsplit(url)
        net.server.route("GET", u.hostname, u.path, status=500 if i == 1 else 200, body=str(i).encode())
    dir = environment.storage.root / "data/kurs"
    environment.storage.write(dir / "1.pdf", b"alt")
    r = process([MediaLink(Kind.FILE, url, 1, dir) for url in urls], environment)
    assert not r.complete and len(r.files) == 2
    assert (dir / "1.pdf").read_bytes() == b"alt"
    assert (dir / "2.pdf").read_bytes() == b"2"


def test_encoding_error_per_video_rest_runs_further(net, environment, clips, monkeypatch):
    from contextlib import contextmanager
    from upb_sync_encode_videos import encoding_service
    from upb_sync_core.net.subprocesses import FfmpegError
    from upb_sync_core.output.errors import ErrorCode
    from upb_sync_core.net.context import Origin

    urls = [P7_URL, P7_URL.replace("Blatt%201", "zweites")]
    for url in urls:
        net.context.remember_link(url, Origin("P5", 1))
        u = urlsplit(url)
        net.server.routes[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    original = encoding_service.encode_stream
    nr = 0

    @contextmanager
    def once(*a, **kw):
        nonlocal nr
        nr += 1
        if nr == 1:
            raise FfmpegError(ErrorCode.FFMPEG_ERROR)
        with original(*a, **kw) as stream:
            yield stream

    monkeypatch.setattr(encoding_service, "encode_stream", once)
    assert process(
        [MediaLink(Kind.VIDEO, url, 1, environment.storage.root / "data/kurs") for url in urls], environment
    ).complete
    e = encode_jobs(environment.storage)
    assert e.discarded == ["ffmpeg_error"] and len(e.files) == 1
    assert nr == 2


def test_media_save_overwrites_no_newer_adapter_data(net, environment, clips):
    from upb_sync_core.storage.state import load, save, FileEntry
    from upb_sync_core.media.download import sha256

    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    foreign = environment.storage.root / "data/kurs/events.json"
    environment.storage.write(foreign, b"[]")
    current = load(environment.storage)
    current.courses["1"] = {"semester": "WS2026-27"}
    current.fetches["panda-month-view"] = {"fetched": "2026-10-27T00:00:00Z"}
    current.files.append(FileEntry("panda/termine/1", None, 2, None, sha256(foreign), "data/kurs/events.json"))
    save(environment.storage, current)
    assert len(encode_jobs(environment.storage).files) == 1
    afterwards = load(environment.storage)
    assert afterwards.courses == current.courses and afterwards.fetches == current.fetches
    assert {e.local_path for e in afterwards.files} == {"data/kurs/events.json", "data/kurs/Blatt 1.mp4"}


def test_collision_names_stay_on_reversed_order_stable(net, environment):
    from upb_sync_core.net.context import Origin
    from helpers.policy_cases import P

    urls = [P + f"/pluginfile.php/{i}/mod_resource/content/0/x.pdf" for i in (55, 66)]
    links = []
    for i, url in enumerate(urls):
        net.context.remember_link(url, Origin("P5", 1))
        u = urlsplit(url)
        net.server.routes[("GET", u.hostname, u.path)] = range_route(f"datei{i}".encode())
        links.append(MediaLink(Kind.FILE, url, 1, environment.storage.root / "data/kurs"))
    r = process(links, environment)
    before = {p: p.read_bytes() for p in r.files}
    assert r.complete and len(before) == 2
    r = process(reversed(links), replace(environment))
    assert r.complete and {p: p.read_bytes() for p in r.files} == before


def test_youtube_role_teaching_starts_no_request(net, environment):
    from helpers.policy_cases import YT_LINK
    from upb_sync_core.net.context import Origin

    net.context.remember_link(YT_LINK, Origin("P4", 2))
    state_now = net.state_now()
    r = process([MediaLink(Kind.YOUTUBE, YT_LINK, 2, environment.storage.root / "data/kurs")], environment)
    assert not r.complete and net.state_now() == state_now


def test_youtube_after_encoding_error_tracks_new_load(net, environment, clips, monkeypatch):
    """D63: after discarding there is no track cache left; the next sync reloads."""
    from contextlib import contextmanager
    from helpers.media_routes import youtube_replay
    from helpers.policy_cases import YT_LINK
    from upb_sync_encode_videos import encoding_service
    from upb_sync_core.net.response import Reply
    from upb_sync_core.net.subprocesses import FfmpegError
    from upb_sync_core.output.errors import ErrorCode

    youtube_replay(net, clips)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")

    @contextmanager
    def error(*a, **kw):
        raise FfmpegError(ErrorCode.FFMPEG_ERROR)
        yield

    assert process([link], environment).complete
    assert len(list((environment.storage.root / "state/parts").glob("*.part"))) == 2
    with monkeypatch.context() as m:
        m.setattr(encoding_service, "encode_stream", error)
        assert encode_jobs(environment.storage).discarded == ["ffmpeg_error"]
    assert list((environment.storage.root / "state/parts").glob("*.part")) == []
    stream = Reply.stream
    media_bytes = []

    def count(self, *args, **kwargs):
        for chunk in stream(self, *args, **kwargs):
            if self.rule == "Y3":
                media_bytes.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Reply, "stream", count)
    new = replace(environment)
    assert process([link], new).complete
    # per track a one-byte head round plus the complete track in pieces (plan Medien-zweistufig §10)
    assert sum(media_bytes) == 2 + clips["video"].stat().st_size + clips["audio"].stat().st_size
    assert len(encode_jobs(new.storage).files) == 1


# Plan ops-diagnostics OD12 (D66, D74): an OSError is `os_error` with an errno class, never `download_reply`.

@pytest.mark.parametrize("where", ["write", "read"])
@pytest.mark.parametrize("number,klass", [("ENOSPC", "enospc"), ("EACCES", "eacces"), ("EIO", "eio"),
                                          ("EXDEV", "other"), (None, "none")])
def test_os_error_with_errno_class_old_file_stays(net, environment, monkeypatch, where, number, klass):
    import errno
    from upb_sync_core.media import download
    from upb_sync_core.output.errors import ErrorCode

    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"neu", etag='"v2"')
    dir = environment.storage.root / "data/kurs"
    environment.storage.write(dir / "Blatt 1.pdf", b"alt")
    exc = OSError(getattr(errno, number), "synthetic-os-error-text") if number else OSError()

    def fails(*a, **kw):
        raise exc

    if where == "write":
        monkeypatch.setattr(Storage, "write_part", fails)
    else:
        monkeypatch.setattr(download, "read", fails)
    r = process([MediaLink(Kind.FILE, P7_URL, 1, dir, 79)], environment)
    assert not r.complete and r.error == (ErrorCode.OS_ERROR,)
    assert (dir / "Blatt 1.pdf").read_bytes() == b"alt"
    lines = net.log_lines()
    (z,) = [z for z in lines if z.get("level") == "error"]
    assert (z["error"], z["comparison"], z["file_class"], z["ids"]) == ("os_error", klass, "pdf", [1, 79])
    assert not any(y.get("error") == "download_reply" for y in lines)
    assert "synthetic-os-error-text" not in net.log._stderr.getvalue()


@pytest.mark.parametrize("number,klass", [
    ("ENOSPC", "enospc"), ("EDQUOT", "edquot"), ("EACCES", "eacces"), ("EPERM", "eperm"), ("EROFS", "erofs"),
    ("EIO", "eio"), ("ENOENT", "enoent"), ("ENAMETOOLONG", "enametoolong"), ("EMFILE", "emfile"),
    ("EBUSY", "other"),
])
def test_errno_classes(number, klass):
    import errno
    from upb_sync.media.sync import errno_class

    assert errno_class(OSError(getattr(errno, number), "x")) == klass
    assert errno_class(FileNotFoundError()) == "none"


def test_unmapped_exception_is_internal_error_never_download_reply():
    from upb_sync.media import sync
    from upb_sync_core.output.errors import ErrorCode

    assert sync._error(RuntimeError("synthetic")) == ErrorCode.INTERNAL_ERROR


def _flat_state(environment, paths):
    """Two single-file activities (plan operator-config §5a, OC23) with their manifest paths."""
    from upb_sync_core.storage.state import State, save
    s = State()
    for cmid, path in paths.items():
        s.manifest["activities"][str(cmid)] = {
            "course": 1, "section": 5, "position": cmid, "name": f"A{cmid}", "module": "resource",
            "url": f"https://panda.uni-paderborn.de/mod/resource/view.php?id={cmid}", "path": path, "file": True}
    save(environment.storage, s)


def test_two_single_files_of_one_source_keep_their_own_file_oc23(net, environment):
    """OCAS-R1: identity (folder, source path, owner); a rename of the one never moves the other."""
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"datei")
    root = environment.storage.root
    _flat_state(environment, {7: "data/kurs/A.pdf", 8: "data/kurs/B.pdf"})
    links = [MediaLink(Kind.FILE, P7_URL, 1, root / "data/kurs", cmid, name=name) for cmid, name in ((8, "B.pdf"),
                                                                                                     (7, "A.pdf"))]
    r = process(links, environment)
    assert r.complete and r.files == {root / "data/kurs/A.pdf", root / "data/kurs/B.pdf"}
    state = load(environment.storage)
    assert sorted(f.local_path for f in state.files) == ["data/kurs/A.pdf", "data/kurs/B.pdf"]
    inode = (root / "data/kurs/B.pdf").stat().st_ino
    a = (root / "data/kurs/A.pdf").stat().st_ino
    r = process([replace(links[1], name="A2.pdf"), links[0]], replace(environment))  # a new wish name of 7 only
    assert r.complete and (root / "data/kurs/A2.pdf").stat().st_ino == a and not (root / "data/kurs/A.pdf").exists()
    assert (root / "data/kurs/B.pdf").stat().st_ino == inode
    manifest = load(environment.storage).manifest["activities"]
    assert (manifest["7"]["path"], manifest["8"]["path"]) == ("data/kurs/A2.pdf", "data/kurs/B.pdf")


def test_a_file_never_takes_another_manifest_path_oc23(net, environment):
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"datei")
    root = environment.storage.root
    _flat_state(environment, {7: "data/kurs/Blatt 1.pdf"})  # held by activity 7, whose file is not there yet
    r = process([MediaLink(Kind.FILE, P7_URL, 1, root / "data/kurs")], environment)
    (path,) = r.files
    assert path != root / "data/kurs/Blatt 1.pdf" and path.name.startswith("Blatt 1~")


def test_new_source_of_a_flat_activity_never_overwrites_the_old_file_ocr_r6(net, environment):
    """Codex review round 2, OCR-R6 (plan R13): the activity's file comes from a new source path; the old file and its
    state entry stay, the new version is stored under `~<8 hex>` until the deletion control (AP G)."""
    import hashlib
    from upb_sync_core.storage.state import FileEntry, save
    root = environment.storage.root
    old_source = "/pluginfile.php/55/mod_resource/content/0/old.pdf"
    new_url = P7_URL.replace("Blatt%201.pdf", "new.pdf").replace("/content/0/", "/content/1/")
    u = urlsplit(new_url)
    from upb_sync_core.net.context import Origin
    environment.context.remember_link(new_url, Origin(rule="P5", course=1))
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"NEW VERSION")
    _flat_state(environment, {7: "data/kurs/A.pdf"})
    state = load(environment.storage)
    (root / "data/kurs").mkdir(parents=True)
    (root / "data/kurs/A.pdf").write_bytes(b"OLD VERSION")
    state.files.append(FileEntry(old_source, None, 11, None, hashlib.sha256(b"OLD VERSION").hexdigest(),
                                 "data/kurs/A.pdf"))
    save(environment.storage, state)
    r = process([MediaLink(Kind.FILE, new_url, 1, root / "data/kurs", 7, name="A.pdf")], environment)
    assert r.complete
    assert (root / "data/kurs/A.pdf").read_bytes() == b"OLD VERSION"
    state = load(environment.storage)
    paths = {f.source_path: f.local_path for f in state.files}
    assert paths[old_source] == "data/kurs/A.pdf"
    new = paths[u.path]
    assert new.startswith("data/kurs/A~") and new.endswith(".pdf") and (root / new).read_bytes() == b"NEW VERSION"
    assert state.manifest["activities"]["7"]["path"] == new


@pytest.mark.parametrize("name", ["vortrag.mp3", "vortrag.m4a"])
def test_audio_is_loaded_as_a_file_without_encoding_mc25(net, environment, clips, name):
    """Plan moodle-coverage §6.3 (D239): original name and extension, no encoding job."""
    from upb_sync.sources.panda.activities import media_links
    url = P7_URL.replace("Blatt%201.pdf", name)
    net.server.routes[("GET", urlsplit(url).hostname, urlsplit(url).path)] = range_route(
        clips["aac"].read_bytes(), **{"Content-Type": "audio/mpeg"})
    (link,) = media_links(f'<audio controls><source src="{url}"></audio>', environment, rule="P5", course=1,
                          dir=environment.storage.root / "data/kurs", cmid=103)
    r = process([link], environment)
    assert r.complete, r.error
    assert [p.name for p in r.files] == [name] and not r.pending
    assert not load(environment.storage).encoding_jobs


def test_copy_of_a_confirmed_youtube_video_saves_its_entry_dp18(net, environment, clips):
    """Plan download-passes §7 (DP-R2): `_copy` stores its entry only through `loader.enter`, which keeps saving."""
    import hashlib
    from helpers.media_routes import youtube_replay
    from helpers.policy_cases import YT_LINK
    from upb_sync_core.media.download import Loader

    youtube_replay(net, clips)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    (destination,) = encode_jobs(environment.storage).files
    second = replace(link, dir=link.dir / "weitere")
    r = process([link, second], replace(environment))
    assert r.complete and len(r.files) == 2
    copy = next(p for p in r.files if p != destination)
    for s in (load(environment.storage), Loader(None, environment.storage, load(environment.storage)).state):
        entries = {e.local_path: e for e in s.files}
        original, entry = entries[str(destination.relative_to(environment.storage.root))], \
            entries[str(copy.relative_to(environment.storage.root))]
        assert entry.encoded is True and entry.tracks == original.tracks
        assert entry.source_identity == original.source_identity
        assert entry.sha256 == hashlib.sha256(copy.read_bytes()).hexdigest() == original.sha256
