"""Load media and enqueue videos; encoding happens only in the encoding service (plan Medien-zweistufig §7)."""

import errno
from urllib.parse import urlsplit

from upb_sync_core.storage.storage import SecretInOutput, PathInvalid
from upb_sync_core.storage.state import load
from upb_sync_core.output.errors import ErrorCode, location_of
from upb_sync_core.media import encoding
from upb_sync.media.job import Kind, MediaResult
from upb_sync_core.media.download import Download, Loader, MediaError, read
from upb_sync_core.media.file_class import classify
from upb_sync.media.folders import raw_destination, reserve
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
        self.occupied = {}
        self.destinations = {}
        for entry in self.loader.state.files:
            destination = u.storage.root / entry.local_path
            u.storage._parts(destination, ("data",))
            self.occupied[destination] = entry.source_path
            if entry.source_path.startswith("/pluginfile.php/"):
                self.destinations[(destination.parent, entry.source_path)] = destination
        for part in self.loader.state.parts.values():
            if part.get("target") and part.get("source_path"):
                destination = u.storage.root / part["target"]
                u.storage._parts(destination, ("data",))
                self.occupied.setdefault(destination, part["source_path"])
                if part["source_path"].startswith("/pluginfile.php/"):
                    self.destinations[(destination.parent, part["source_path"])] = destination
        # Copy targets of open jobs are known only in the queue.
        for job in self.loader.state.encoding_jobs.values():
            for copy_item in job["copies"]:
                destination = u.storage.root / copy_item["target"]
                u.storage._parts(destination, ("data",))
                self.occupied.setdefault(destination, job["source_path"])


def _run(u):
    if not hasattr(u, "_media_run"):
        u._media_run = _Run(u)
    elif not u.dry_run:
        # Between two batches, B may have moved courses and updated their state paths.
        u._media_run.loader.state = load(u.storage)
        u._media_run._index(u)
    return u._media_run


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
    if u.dry_run:
        u.storage.planned.append(("copy", destination))
        return
    entry = run.loader.entry(source)
    r = Download(
        None,
        "",
        entry.source_path,
        {k: getattr(entry, k) for k in ("etag", "size", "last_modified")},
        source_identity=entry.source_identity,
    )
    u.storage.write_stream(
        destination,
        read(source),
        before_replace=lambda temp: run.loader.check_entry(r, destination, temp, encoded=True, tracks=entry.tracks),
    )
    run.loader.enter(r, destination, encoded=True, tracks=entry.tracks)


def process(links, environment) -> MediaResult:
    u = environment
    run = _run(u)
    loader = run.loader
    files = set()
    pending = set()
    error = []
    seen = set()
    for link in links:
        if link in seen:
            continue
        seen.add(link)
        step = "media_preparation"
        file_class = None  # known only with a target (plan ops-diagnostics §4.3)
        u.log.event(step="media_start", comparison=link.kind.value, ids=_ids(link.course, link.cmid))
        try:
            if link.kind == Kind.YOUTUBE:
                vid = video_id(link.url)
                destination = reserve(link.dir / f"youtube__{vid}.mp4", f"youtube/{vid}", run.occupied)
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
                    downloads, versions, unchanged = loader.load_youtube(tracks, link.course, destination, f"youtube/{vid}")
                finally:
                    u.context.stop_ytdlp(call)
                if unchanged:
                    files.add(destination)
                    run.youtube[vid] = destination
                elif u.dry_run:
                    u.storage.planned.append(("encode", destination))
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
                source_path = f"vimp/m{link.cmid}"
                destination = reserve(link.dir / "video.mp4", source_path, run.occupied)
                file_class = "video"
            else:
                url = link.url
                original = raw_destination(url, link.dir)
                source_path = urlsplit(url).path
                known = run.destinations.get((original.parent, source_path))

                def choose_destination(is_video):
                    candidate = original.with_suffix(".mp4") if is_video or link.kind == Kind.VIDEO else original
                    if known is not None and known.suffix == candidate.suffix:
                        candidate = known
                    final_destination = reserve(candidate, source_path, run.occupied)
                    run.destinations[(original.parent, source_path)] = final_destination
                    return final_destination

                destination = choose_destination(True) if link.kind == Kind.VIDEO else known or original
                file_class = classify(source_path)
            u.storage._parts(destination, ("data",))
            step = "media_download"
            r = loader.load(
                url, link.course, destination, source_path=source_path, resumption=link.kind != Kind.VIMP, destination_choose=choose_destination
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
                match = None if u.dry_run else loader.job_match(destination, r.source_path, (r.source_identity,),
                                                                       r.version)
                if match is not None:
                    encoding.check_job(loader, match[0])
                    pending.add(destination)
                    continue
                loader._prepare_reencoding(r, destination)
            if r.unchanged:
                files.add(destination)
            elif video:
                if u.dry_run:
                    u.storage.planned.append(("encode", destination))
                else:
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
