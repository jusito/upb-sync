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


@pytest.fixture
def environment(net, tmp_path):
    return Environment(
        net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register, False
    )


def test_sync_file_and_error(net, environment):
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"datei")
    link = MediaLink(Kind.FILE, P7_URL, 1, environment.storage.root / "data/kurs")
    r = process([link, replace(link, url=P7_URL.replace("Blatt%201", "unbekannt"))], environment)
    assert not r.complete and len(r.dateien) == 1
    assert next(iter(r.dateien)).read_bytes() == b"datei"


def test_encoding_first_in_service(net, environment, clips, monkeypatch):
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, environment.storage.root / "data/kurs")
    r = process([link], environment)
    assert r.complete and not r.dateien and len(r.pending) == 1
    assert not list((environment.storage.root / "data").rglob("*.mp4"))
    e = encode_jobs(environment.storage)
    assert len(e.dateien) == 1 and e.dateien == r.pending
    assert next(iter(e.dateien)).exists()


def test_youtube_complete_replay(net, environment, clips):
    from helpers.media_routes import youtube_replay
    from helpers.policy_cases import YT_LINK

    youtube_replay(net, clips)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")
    r = process([link], environment)
    assert r.complete, r.error
    assert net.context.current_call is None
    e = encode_jobs(environment.storage)
    assert e.discarded == [] and len(e.dateien) == 1
    assert all(z.get("rule") in ("Y1", "Y2", "Y3", None) for z in net.log_lines())
    assert not any(z.get("method") and z.get("error") for z in net.log_lines())
    assert all("Cookie" not in a.header for a in net.server.requests)


def test_dry_run_nothing_persisted(net, environment):
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"datei")
    environment.dry_run = True
    environment.storage.dry_run = True
    r = process([MediaLink(Kind.FILE, P7_URL, 1, environment.storage.root / "data/kurs")], environment)
    assert r.complete
    assert not (environment.storage.root / "data").exists()
    assert not (environment.storage.root / "state").exists()


@pytest.mark.parametrize("change", ["unveraendert", "etag", "lokal", "geloescht"])
def test_video_follow_up_run_version_and_integrity(net, environment, clips, monkeypatch, change):
    u = urlsplit(P7_URL)
    key = ("GET", u.hostname, u.path)
    net.server.routes[key] = range_route(clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    destination = next(iter(encode_jobs(environment.storage).dateien))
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
        assert r.dateien == {destination} and not r.pending and encode_jobs(new.storage).dateien == set()
    else:
        assert r.pending == {destination} and encode_jobs(new.storage).dateien == {destination}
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
    assert list((environment.storage.root / "state/teile").glob("*.teil")) == []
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
    assert len(encode_jobs(new.storage).dateien) == 1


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
    (job,) = load(environment.storage).kodierung.values()
    assert len(job["kopien"]) == 1
    e = encode_jobs(environment.storage)
    assert len(e.dateien) == 2
    assert len({p.read_bytes() for p in e.dateien}) == 1


def test_youtube_follow_up_run_unchanged_no_bodies_or_encoding(net, environment, clips, monkeypatch):
    from helpers.media_routes import youtube_replay
    from helpers.policy_cases import YT_LINK

    youtube_replay(net, clips)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    destination = next(iter(encode_jobs(environment.storage).dateien))

    def forbidden(*a, **kw):
        raise AssertionError("Unverändertes Video neu geladen")

    monkeypatch.setattr(environment.storage, "write_part", forbidden)
    new = replace(environment)
    r = process([link], new)
    assert r.complete and r.dateien == {destination} and not r.pending
    assert encode_jobs(new.storage).dateien == set()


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
    assert not r.complete and len(r.dateien) == 2
    assert (dir / "1.pdf").read_bytes() == b"alt"
    assert (dir / "2.pdf").read_bytes() == b"2"


def test_upper_limit_per_video_rest_runs_further(net, environment, clips, monkeypatch):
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
            raise FfmpegError(ErrorCode.VIDEO_TOO_LARGE)
        with original(*a, **kw) as stream:
            yield stream

    monkeypatch.setattr(encoding_service, "encode_stream", once)
    assert process(
        [MediaLink(Kind.VIDEO, url, 1, environment.storage.root / "data/kurs") for url in urls], environment
    ).complete
    e = encode_jobs(environment.storage)
    assert e.discarded == ["video_too_large"] and len(e.dateien) == 1
    assert nr == 2


def test_media_save_overwrites_no_newer_adapter_data(net, environment, clips):
    from upb_sync_core.storage.state import load, save, FileEntry
    from upb_sync_core.media.download import sha256

    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(clips["aac"].read_bytes())
    link = MediaLink(Kind.VIDEO, P7_URL, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    foreign = environment.storage.root / "data/kurs/termine.json"
    environment.storage.write(foreign, b"[]")
    current = load(environment.storage)
    current.kurse["1"] = {"semester": "WS2026-27"}
    current.abrufe["panda-monatsansicht"] = {"abgerufen": "2026-10-27T00:00:00Z"}
    current.dateien.append(FileEntry("panda/termine/1", None, 2, None, sha256(foreign), "data/kurs/termine.json"))
    save(environment.storage, current)
    assert len(encode_jobs(environment.storage).dateien) == 1
    afterwards = load(environment.storage)
    assert afterwards.kurse == current.kurse and afterwards.abrufe == current.abrufe
    assert {e.lokaler_pfad for e in afterwards.dateien} == {"data/kurs/termine.json", "data/kurs/Blatt 1.mp4"}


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
    before = {p: p.read_bytes() for p in r.dateien}
    assert r.complete and len(before) == 2
    r = process(reversed(links), replace(environment))
    assert r.complete and {p: p.read_bytes() for p in r.dateien} == before


def test_dry_run_changed_inventory_stays_byte_identical(net, environment):
    from upb_sync_core.storage.state import save, State, FileEntry
    from upb_sync_core.media.download import sha256

    destination = environment.storage.root / "data/kurs/Blatt 1.pdf"
    environment.storage.write(destination, b"alt")
    state = State(
        dateien=[FileEntry(urlsplit(P7_URL).path, '"alt"', 3, None, sha256(destination), "data/kurs/Blatt 1.pdf")]
    )
    save(environment.storage, state)
    state_path = environment.storage.root / "state/state.json"
    before = state_path.read_bytes()
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(b"neu", etag='"neu"')
    environment.dry_run = True
    environment.storage.dry_run = True
    r = process([MediaLink(Kind.FILE, P7_URL, 1, destination.parent)], environment)
    assert r.complete and destination.read_bytes() == b"alt" and state_path.read_bytes() == before
    assert environment.storage.planned and not (environment.storage.root / "state/teile").exists()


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
    assert len(list((environment.storage.root / "state/teile").glob("*.teil"))) == 2
    with monkeypatch.context() as m:
        m.setattr(encoding_service, "encode_stream", error)
        assert encode_jobs(environment.storage).discarded == ["ffmpeg_error"]
    assert list((environment.storage.root / "state/teile").glob("*.teil")) == []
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
    assert len(encode_jobs(new.storage).dateien) == 1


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
