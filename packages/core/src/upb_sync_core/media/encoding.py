"""Encoding jobs: source content, enqueueing, switching and encoding state (plan Medien-zweistufig §4, §7).

After a complete, checked download, the sync stores a durable job and never starts `ffmpeg`.
Raw files of a stored job are neither changed nor deleted while it references them;
only switching and discarding after a secret hit release the reference here, each in one state commit.
"""

import hashlib
import json
import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import SecretInOutput
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import Area, AreaStatus
from upb_sync_core.media.download import _content_key, sha256

AREA = "panda:encoding"
SILENT = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(UTC)


def source_content(source_path: str, hashes: list[str]) -> str:
    """ViMP and direct videos: SHA-256 of the single raw file; YouTube: digest over all tracks in order."""
    if source_path.startswith("youtube/"):
        canonical = json.dumps(["youtube-quellinhalt-v1", list(hashes)], ensure_ascii=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("ascii")).hexdigest()
    return hashes[0]


def _part(loader, k: str) -> Path:
    return loader.storage.root / "state" / "parts" / f"{k}.part"


def _rel(loader, destination: Path) -> str:
    return str(destination.relative_to(loader.storage.root))


def inputs_valid(loader, job: dict) -> bool:
    for k in job["inputs"]:
        t = loader.state.parts.get(k) or {}
        part = _part(loader, k)
        try:
            if not (t.get("complete") is True and not part.is_symlink() and part.is_file()
                    and part.stat().st_size == t.get("length") and sha256(part) == t.get("sha256")):
                return False
        except OSError:
            return False
    return True


def _remove(loader, k: str) -> None:
    """Remove the job and the input `parts` in one state commit, delete raw files only afterwards."""
    s = status.load(loader.storage)
    loader.apply_bindings(s)
    job = s.encoding_jobs.pop(k, None)
    if job is None:
        return
    for e in job["inputs"]:
        s.parts.pop(e, None)
    status.save(loader.storage, s)
    loader.saved(s)
    for e in job["inputs"]:
        loader.storage.delete_part(_part(loader, e))


def check_job(loader, k: str) -> None:
    """Cache hit of an open job: secret check read-only; a hit removes the job."""
    try:
        for e in loader.state.encoding_jobs[k]["inputs"]:
            loader.storage.check_part(_part(loader, e))
    except SecretInOutput:
        _remove(loader, k)
        raise


def open_youtube_job(loader, tracks, destination: Path, source_path: str) -> str | None:
    """F10 for open jobs (D152, D530): a job for this target whose tracks have the same `itag`, `clen` and `lmt` in the
    same order, with intact raw files, needs no Y3 request; the signed track URLs change with every call."""
    open = loader.open_job(destination, copies=True)
    if open is None:
        return None
    k, job = open
    keys = [_content_key(track["url"], source_path) for track in tracks]
    if (None in keys or job["source_path"] != source_path or len(job["tracks"]) != len(tracks)
            or len(job["inputs"]) != len(tracks)
            or not all(a.get("format_id") == str(t["format_id"]) and a.get("content_key") == c
                       for a, t, c in zip(job["tracks"], tracks, keys))
            or not inputs_valid(loader, job)):
        return None
    return k


def confirm_byte_identical(loader, downloads, destination: Path, tracks) -> bool:
    """YouTube (§7.1, D61): confirmed, intact entry with the same source content → no job.

    The new track data is taken over, the target stays (bytes and mtime). With an open job for the target,
    `enqueue` decides, so that no older job later overwrites the confirmed version.
    """
    old = loader.entry(destination)
    if old is None or not old.encoded or loader.open_job(destination, copies=True) is not None:
        return False
    r = downloads[0]
    content = source_content(r.source_path, [loader.state.parts[d.entry_key]["sha256"] for d in downloads])
    if old.source_path != r.source_path or old.source_content_sha256 != content or not loader.intact(destination, old):
        return False
    loader._save(file=replace(old, **{k: r.version[k] for k in ("etag", "size", "last_modified")},
                                   tracks=[dict(s) for s in tracks], source_identity=r.source_identity))
    for d in downloads:
        loader.remove(d)
    return True


def enqueue(loader, downloads, destination: Path, *, course: int, cmid: int | None, audio: str | None = None,
              duration=None, tracks=()) -> str:
    """Store a job after a complete, checked download or switch an open one (§4.4, §7.1)."""
    inputs = [r.entry_key for r in downloads]
    content = source_content(downloads[0].source_path, [loader.state.parts[k]["sha256"] for k in inputs])
    # A job that holds the target as a copy is the same job, too (MZ-R1: reversed link order).
    open = loader.open_job(destination, copies=True)
    if open is not None:
        old_k, old = open
        if old["inputs"] == inputs:
            return old_k
        if old["source_content_sha256"] == content and inputs_valid(loader, old):
            # Same source content: discard the new raw files, the job stays including `seit`.
            for r in downloads:
                loader.remove(r)
            return old_k
    equal = open is not None and open[1]["source_content_sha256"] == content
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
        duration = None
    r = downloads[0]
    copies = []
    if open is not None:
        # The new main target leaves the copies; a previous different main target becomes a copy.
        rel = _rel(loader, destination)
        # A broken job without a part entry has no known main target; it is only replaced (§7.1, MZ-R8).
        main = (loader.state.parts.get(open[1]["inputs"][0]) or {}).get("target")
        copies = [dict(k) for k in open[1]["copies"] if k["target"] != rel]
        if main is not None and main != rel:
            copies.append({"target": main, "course": open[1]["course"], "cmid": open[1]["cmid"]})
    job = {
        "inputs": inputs,
        "source_content_sha256": content,
        "source_path": r.source_path,
        "version": {k: r.version[k] for k in ("etag", "size", "last_modified")},
        "source_identity": r.source_identity,
        "tracks": [dict(s) for s in tracks],
        "audio": audio,
        "duration": duration,
        "course": course,
        "cmid": cmid,
        "copies": copies,
        "since": open[1]["since"] if equal else status.timestamp(_now()),
    }
    s = status.load(loader.storage)
    loader.apply_bindings(s)
    old_items = []
    if open is not None:
        s.encoding_jobs.pop(open[0], None)
        old_items = [e for e in open[1]["inputs"] if e not in inputs]
        for e in old_items:
            s.parts.pop(e, None)
    s.encoding_jobs[inputs[0]] = job
    status.save(loader.storage, s)  # one commit: new job, old job and old parts gone
    loader.saved(s)
    for e in old_items:
        loader.storage.delete_part(_part(loader, e))
    return inputs[0]


def add_copy(loader, k: str, destination: Path, course: int, cmid: int | None) -> bool:
    """Another target of the same open YouTube source; False if an intact identical entry is already there."""
    job = loader.state.encoding_jobs[k]
    entry = loader.entry(destination)
    if (entry is not None and entry.source_content_sha256 == job["source_content_sha256"]
            and loader.intact(destination, entry)):
        return False
    rel = _rel(loader, destination)
    if rel == loader.state.parts[job["inputs"][0]]["target"] or any(x["target"] == rel for x in job["copies"]):
        return True
    s = status.load(loader.storage)
    loader.apply_bindings(s)
    s.encoding_jobs[k]["copies"].append({"target": rel, "course": course, "cmid": cmid})
    status.save(loader.storage, s)
    loader.saved(s)
    return True


def _ids(m) -> list[int]:
    return [i for i in (m["course"], m["cmid"]) if i is not None]


def encoding_state(u, courses, *, pilot: bool = False) -> Area:
    """Queue, service state and reported marker for the evaluated courses (plan §4.3a, §7.3)."""
    courses = set(courses)
    s = status.load(u.storage)
    state_now = status.load_service_state(u.storage)
    if state_now is None:
        service = "service_missing"
    elif state_now["heartbeat"] is not None and _now() - status.from_timestamp(state_now["heartbeat"]) <= SILENT:
        service = "service_active"
    else:
        service = "service_silent"
    open = [a for a in s.encoding_jobs.values()
             if not pilot or a["course"] in courses or any(k["course"] in courses for k in a["copies"])]
    reports = [] if state_now is None else sorted(
        [("discarded", m) for m in state_now["discarded"]] + [("retry", m) for m in state_now["retries"].values()],
        key=lambda pair: pair[1]["number"])

    def unreported(m):
        marker = s.encoding_reports.get(str(m["course"]))
        return m["course"] in courses and (marker is None or marker["epoch"] != state_now["epoch"] or m["number"] > marker["number"])

    new = [(kind, m) for kind, m in reports if unreported(m)]
    discarded = [m for kind, m in new if kind == "discarded"]
    u.log.event(source="panda", step="encoding_state", metric="jobs", value=len(open),
                   count=len(discarded), comparison=service)
    for kind, m in new:
        u.log.event(level="error" if kind == "discarded" else "warning", source="panda",
                       step="encoding_report", ids=_ids(m), comparison=m["error"],
                       error=ErrorCode.JOB_DISCARDED if kind == "discarded" else ErrorCode.JOB_RETRY)
    if state_now is not None:
        markers = {}
        for _, m in reports:
            if m["course"] in courses:
                markers[str(m["course"])] = max(markers.get(str(m["course"]), 0), m["number"])
        new_items = {course: {"epoch": state_now["epoch"], "number": nr} for course, nr in markers.items()}
        if any(s.encoding_reports.get(course) != marker for course, marker in new_items.items()):
            s.encoding_reports.update(new_items)
            status.save(u.storage, s)
    if discarded:
        return Area(AREA, AreaStatus.INCOMPLETE, ErrorCode(discarded[0]["error"]))
    if open and service != "service_active":
        error = ErrorCode.ENCODING_SERVICE_MISSING if service == "service_missing" else ErrorCode.ENCODING_SERVICE_SILENT
        return Area(AREA, AreaStatus.INCOMPLETE, error)
    return Area(AREA, AreaStatus.COMPLETE)
