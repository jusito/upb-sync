"""Load media and enqueue videos; encoding happens only in the encoding service (plan Medien-zweistufig §7)."""

import errno
from urllib.parse import urlsplit

from upb_sync_core.storage import manifest as manifest_schema
from upb_sync_core.storage import paths
from upb_sync_core.storage.storage import SecretInOutput, PathInvalid
from upb_sync_core.storage.state import load, save
from upb_sync_core.output.errors import ErrorCode, location_of
from upb_sync_core.output.links import replace_links
from upb_sync_core.media import encoding
from upb_sync.media.job import Kind, MediaResult, is_video
from upb_sync_core.media.download import Download, Loader, MediaError, read
from upb_sync_core.media.file_class import classify
from upb_sync.media.folders import Occupied, as_video, raw_destination, reserve
from upb_sync.media.vimp import prepare
from upb_sync.media.youtube import extract
from upb_sync_core.net.response import NetError, ResponseTooLarge, ReplyWithheld
from upb_sync_core.net.client import PolicyRejected
from upb_sync_core.net.context import YtDlpRejected, video_id
from upb_sync_core.net.ytdlp import YtdlpLock


class _Run:
    def __init__(self, u):
        self.loader = Loader(u.client, u.storage, load(u.storage))
        # Complete local integrity scan before the first network fetch.
        for entry in self.loader.state.files:
            self.loader.intact(u.storage.root / entry.local_path, entry)
        self.youtube = {}  # Video ID → confirmed target (Path) or open job (job ID)
        self._index(u)

    def _index(self, u):
        """`destinations`: (folder, source path, owner) → path; the owner is the cmid of a single-file activity whose
        file it is (plan operator-config §5a.3, OCAS-R1), else None. `occupied` holds the real source of each path;
        `held` the manifest element of each manifest path, kept apart (Codex review round 2, OCR-R6)."""
        root = u.storage.root
        manifest = self.loader.state.manifest
        flat = {root / e["path"]: int(k) for k, e in manifest["activities"].items() if e.get("file")}
        self.occupied = Occupied()
        self.held = Occupied()
        self.destinations = {}
        for entry in self.loader.state.files:
            destination = root / entry.local_path
            u.storage._parts(destination, ("data",))
            self.occupied[destination] = entry.source_path
            if entry.source_path.startswith("/pluginfile.php/"):
                self.destinations[(destination.parent, entry.source_path, flat.get(destination))] = destination
        for part in self.loader.state.parts.values():
            if part.get("target") and part.get("source_path"):
                destination = root / part["target"]
                u.storage._parts(destination, ("data",))
                self.occupied.setdefault(destination, part["source_path"])
                if part["source_path"].startswith("/pluginfile.php/"):
                    self.destinations[(destination.parent, part["source_path"], flat.get(destination))] = destination
        # Copy targets of open jobs are known only in the queue.
        for job in self.loader.state.encoding_jobs.values():
            for copy_item in job["copies"]:
                destination = u.storage.root / copy_item["target"]
                u.storage._parts(destination, ("data",))
                self.occupied.setdefault(destination, job["source_path"])
        for name in ("courses", "sections", "activities", "announcements", "reviews"):
            for key, entry in manifest[name].items():
                self.held[root / entry["path"]] = _held(name, key)


def _view(run, owner=None) -> "_View":
    """What `reserve` must treat as taken for a link: the real sources, and every manifest path of another element
    (OCAS-R1). The manifest path of the link's own activity stays as its real source says: free, its own file, or a
    file of another source (an older version, plan R13), which then is a collision (Codex review round 2, OCR-R6)."""
    return _View(run.occupied, run.held, _held("activities", owner) if owner is not None else None)


class _View:
    """`occupied` with the manifest paths of other elements on top, without copying either (plan download-passes §6);
    what `reserve` enters goes to `occupied`."""

    def __init__(self, occupied: Occupied, held: Occupied, mine: str | None) -> None:
        self._occupied, self._held, self._mine = occupied, held, mine

    def get(self, path, default=None):
        holder = self._held.get(path)
        if holder is not None and holder != self._mine:
            return holder
        return self._occupied.get(path, default)

    def same_name(self, destination) -> dict:
        found = dict(self._occupied.same_name(destination))
        for path, holder in self._held.same_name(destination).items():
            if holder != self._mine:
                found[path] = holder
        return found

    def __setitem__(self, path, source_path) -> None:
        self._occupied[path] = source_path


def _reserve(run, destination, source_path, owner, base):
    final = reserve(destination, source_path, _view(run, owner), base=base)
    run.occupied[final] = source_path
    return final


def _held(kind, key) -> str:
    """The occupant of a manifest path: no file of another element ever gets it (OCAS-R1)."""
    return f"manifest:{kind}:{key}"


def _bind(run, u, cmid, destination) -> None:
    """OCAS-R2: the activity entry of a single file holds the final path, saved with the first state that uses it."""
    run.loader.bindings[str(cmid)] = destination.relative_to(u.storage.root).as_posix()
    run.loader.apply_bindings(run.loader.state)


def _run(u):
    if not hasattr(u, "_media_run"):
        u._media_run = _Run(u)
    else:
        # Between two batches, B may have moved courses and updated their state paths.
        u._media_run.loader.state = load(u.storage)
        u._media_run._index(u)
    return u._media_run


def _video_names(links, register=None) -> dict:
    """`<owner>.mp4` per folder (plan readability §5.2); equal owners get a counter by source path (§5.3). The owner
    passes the link boundary first (plan moodle-coverage MC29)."""
    groups = {}
    for link in links:
        if link.kind == Kind.VIMP:
            source_path = link.source or f"vimp/m{link.cmid}"
        elif link.kind == Kind.YOUTUBE and video_id(link.url) is not None:
            source_path = f"youtube/{video_id(link.url)}"
        else:
            continue
        owner = paths.safe_name(replace_links(link.owner, register) if link.owner and register else link.owner or "video")
        groups.setdefault((link.dir, paths.fold(owner)), {})[source_path] = owner
    names = {}
    for (dir, _), members in groups.items():
        for n, source_path in enumerate(sorted(members), 1):
            names[(dir, source_path)] = paths.with_counter(members[source_path] + ".mp4", n, file=True)
    return names


def _known(run, u, dir: Path, source_path: str) -> Path | None:
    """Current path of a source in a folder, from files, parts or the copies of open jobs (§5.4)."""
    root = u.storage.root
    state = run.loader.state
    found = [root / e.local_path for e in state.files if e.source_path == source_path]
    found += [root / p["target"] for p in state.parts.values() if p.get("source_path") == source_path and p.get("target")]
    found += [root / c["target"] for j in state.encoding_jobs.values() if j["source_path"] == source_path
              for c in j["copies"]]
    return next((p for p in found if p.parent == dir), None)


def _follow(run, u, old: Path | None, new: Path) -> None:
    """A changed wish name renames the file; the state follows, nothing is loaded again (§5.4)."""
    if old is None or old == new:
        return
    if old.exists() or old.is_symlink():
        u.storage.move(old, new)
    manifest_schema.carry(run.loader.state, old.relative_to(u.storage.root).as_posix(),
                          new.relative_to(u.storage.root).as_posix())
    save(u.storage, run.loader.state)
    run.loader.saved(run.loader.state)
    if old in run.occupied:
        run.occupied[new] = run.occupied.pop(old)
    if old in run.held:
        run.held[new] = run.held.pop(old)
    for key, value in list(run.destinations.items()):
        if value == old:
            run.destinations[key] = new


def _error(exc):
    if hasattr(exc, "error"):
        return exc.error
    if isinstance(exc, SecretInOutput):
        return ErrorCode.SECRET_IN_OUTPUT
    if isinstance(exc, NetError):
        return ErrorCode.NET_TIMEOUT if exc.kind == "timeout" else ErrorCode.NET_ERROR
    if isinstance(exc, ResponseTooLarge):
        return ErrorCode.RESPONSE_TOO_LARGE
    if isinstance(exc, PathInvalid):
        return ErrorCode.PATH_INVALID
    if isinstance(exc, YtDlpRejected):
        return ErrorCode.YTDLP_CALL_MISSING
    if isinstance(exc, OSError):
        return ErrorCode.OS_ERROR
    return ErrorCode.INTERNAL_ERROR


# Plan ops-diagnostics §4.3 (D74): fixed errno classes in `comparison`.
_ERRNO_CLASSES = ("ENOSPC", "EDQUOT", "EACCES", "EPERM", "EROFS", "EIO", "ENOENT", "ENAMETOOLONG", "EMFILE")
_ERRNO = {getattr(errno, name): name.lower() for name in _ERRNO_CLASSES if hasattr(errno, name)}


def errno_class(exc: OSError) -> str:
    if exc.errno is None:
        return "none"
    return _ERRNO.get(exc.errno, "other")


_EXPECTED = (
    MediaError,
    PolicyRejected,
    NetError,
    ResponseTooLarge,
    ReplyWithheld,
    SecretInOutput,
    PathInvalid,
    YtDlpRejected,
    YtdlpLock,
    OSError,
    ValueError,  # D370 (provisional): an internal error of one file skips only that file, with its location
)


def _ids(course, cmid):
    return [i for i in (course, cmid) if type(i) is int and i >= 0]


def _log_error(u, exc, step, course, cmid, file_class):
    error = _error(exc)
    comparison = errno_class(exc) if error == ErrorCode.OS_ERROR else getattr(exc, "comparison", None)
    u.log.event(level="error", error=error,
                   step=getattr(exc, "step", None) or step, ids=_ids(course, cmid), comparison=comparison,
                   location=location_of(exc) if error == ErrorCode.INTERNAL_ERROR else None,
                   file_class=file_class)


def _copy(run, u, source, destination):
    entry = run.loader.entry(source)
    r = Download(
        None,
        "",
        entry.source_path,
        {k: getattr(entry, k) for k in ("etag", "size", "last_modified")},
        source_identity=entry.source_identity,
    )
    digest = u.storage.write_stream(
        destination,
        read(source),
        before_replace=lambda temp, written: run.loader.check_entry(r, destination, written, encoded=True,
                                                                    tracks=entry.tracks),
    )
    run.loader.enter(r, destination, sha256=digest, encoded=True, tracks=entry.tracks)


def _kept(run, u, link) -> Path | None:
    """SYNC_VIDEOS=off (plan env-options §F): what an earlier run loaded for this link, in its folder, else None. A
    single-file activity owns the file of its name (EO-R1): two of one source in one folder stay apart."""
    if link.name is not None:
        state = run.loader.state
        root = u.storage.root
        path = link.dir / link.name
        held = {root / e.local_path for e in state.files}
        held |= {root / p["target"] for p in state.parts.values() if p.get("target")}
        held |= {root / c["target"] for j in state.encoding_jobs.values() for c in j["copies"]}
        return path if path in held else None
    if link.kind == Kind.YOUTUBE:
        source_path = f"youtube/{video_id(link.url)}"
    elif link.kind == Kind.VIMP:
        source_path = link.source or f"vimp/m{link.cmid}"
    else:
        source_path = urlsplit(link.url).path
    return _known(run, u, link.dir, source_path)


def process(links, environment) -> MediaResult:
    u = environment
    run = _run(u)
    loader = run.loader
    files = set()
    pending = set()
    error = []
    seen = set()
    links = tuple(links)
    video_names = _video_names(links, u.register)
    data = u.storage.root / "data"
    for link in links:
        if link in seen:
            continue
        seen.add(link)
        if not u.videos and is_video(link):  # nothing is loaded; a file of an earlier run stays and counts as seen
            kept = _kept(run, u, link)
            if kept is not None:
                (files if kept in {u.storage.root / e.local_path for e in loader.state.files} else pending).add(kept)
            continue
        step = "media_preparation"
        file_class = None  # known only with a target (plan ops-diagnostics §4.3)
        u.log.event(step="media_start", comparison=link.kind.value, ids=_ids(link.course, link.cmid))
        try:
            if link.kind == Kind.YOUTUBE:
                vid = video_id(link.url)
                destination = _reserve(run, link.dir / video_names[(link.dir, f"youtube/{vid}")], f"youtube/{vid}",
                                       None, data)
                _follow(run, u, _known(run, u, link.dir, f"youtube/{vid}"), destination)
                file_class = "video"
                u.storage._parts(destination, ("data",))
                # Local duplicates also need role and PANDA origin in the current course.
                call = u.context.start_ytdlp(link.url, link.course)
                try:
                    if vid in run.youtube:
                        before = run.youtube[vid]
                        if isinstance(before, str):
                            # Open source: another target without duplicates in `kopien` (plan §7.1).
                            if encoding.add_copy(loader, before, destination, link.course, link.cmid):
                                pending.add(destination)
                            else:
                                files.add(destination)
                        else:
                            _copy(run, u, before, destination)
                            files.add(destination)
                        continue
                    info, tracks = extract(link, u, call)
                    step = "media_download"
                    waiting = encoding.open_youtube_job(loader, tracks, destination, f"youtube/{vid}")
                    if waiting is not None:
                        # Open job with the same tracks: it stays; repeated secret check read-only (D530).
                        encoding.check_job(loader, waiting)
                        run.youtube[vid] = waiting
                        pending.add(destination)
                        continue
                    downloads, versions, unchanged = loader.load_youtube(tracks, link.course, destination, f"youtube/{vid}")
                finally:
                    u.context.stop_ytdlp(call)
                if unchanged:
                    files.add(destination)
                    run.youtube[vid] = destination
                elif encoding.confirm_byte_identical(loader, downloads, destination, versions):
                    files.add(destination)
                    run.youtube[vid] = destination
                else:
                    audio = next((s.get("acodec", "") for s in reversed(tracks) if s.get("acodec") != "none"), "")
                    run.youtube[vid] = encoding.enqueue(
                        loader, downloads, destination, course=link.course, cmid=link.cmid,
                        audio="copy" if audio.startswith("mp4a") else "aac", duration=info.get("duration"),
                        tracks=versions)
                    pending.add(destination)
                continue
            duration = None
            choose_destination = None
            if link.kind == Kind.VIMP:
                url, duration = prepare(link, u)
                source_path = link.source or f"vimp/m{link.cmid}"
                destination = _reserve(run, link.dir / video_names[(link.dir, source_path)], source_path, None, data)
                _follow(run, u, _known(run, u, link.dir, source_path), destination)
                file_class = "video"
            else:
                url = link.url
                owner = link.cmid if link.name is not None else None  # single-file activity (OCAS-R1)
                original = link.dir / link.name if owner is not None else raw_destination(url, link.dir, base=data)
                source_path = urlsplit(url).path
                key = (original.parent, source_path, owner)
                known = run.destinations.get(key)
                if known is not None:
                    # A known path stays only while it is the wish name (§5.4); the suffix keeps the type.
                    wish = as_video(original) if known.suffix == ".mp4" != original.suffix else original
                    wish = _reserve(run, wish, source_path, owner, data)
                    _follow(run, u, known, wish)
                    known = wish
                    if owner is not None:
                        _bind(run, u, owner, wish)

                def choose_destination(is_video):
                    candidate = as_video(original) if is_video or link.kind == Kind.VIDEO else original
                    if known is not None and known.suffix == candidate.suffix:
                        candidate = known
                    final_destination = _reserve(run, candidate, source_path, owner, data)
                    run.destinations[key] = final_destination
                    if owner is not None:
                        _bind(run, u, owner, final_destination)
                    return final_destination

                destination = choose_destination(True) if link.kind == Kind.VIDEO else known or original
                file_class = classify(source_path)
            u.storage._parts(destination, ("data",))
            step = "media_download"
            r = loader.load(
                url, link.course, destination, source_path=source_path, resumption=link.kind != Kind.VIMP, destination_choose=choose_destination,
                review=(link.cmid, link.attempt) if link.attempt is not None else None,
            )
            destination = r.destination
            video = r.video or link.kind in (Kind.VIDEO, Kind.VIMP)
            if r.job is not None:
                # Open job with a matching raw file: it stays; repeated secret check read-only.
                encoding.check_job(loader, r.job)
                pending.add(destination)
                continue
            if r.unchanged and video and not loader.entry(destination).encoded:
                # Confirmed, still raw inventory (classification change): it stays until the takeover.
                match = loader.job_match(destination, r.source_path, (r.source_identity,), r.version)
                if match is not None:
                    encoding.check_job(loader, match[0])
                    pending.add(destination)
                    continue
                loader._prepare_reencoding(r, destination)
            if r.unchanged:
                files.add(destination)
            elif video:
                encoding.enqueue(loader, [r], destination, course=link.course, cmid=link.cmid, duration=duration)
                pending.add(destination)
            else:
                step = "media_confirmation"
                loader.confirm(r, destination)
                files.add(destination)
        except _EXPECTED as exc:
            code = _error(exc)
            error.append(code)
            _log_error(u, exc, step, link.course, link.cmid, file_class)
    return MediaResult(not error, frozenset(files), tuple(error), frozenset(pending))
