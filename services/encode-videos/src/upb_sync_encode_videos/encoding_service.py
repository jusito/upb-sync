"""Encoding service `encode-videos` (plan Medien-zweistufig §4.3, §5, §6; D58–D63).

Without network and without secrets (empty register, §8), strictly serial: at most one `ffmpeg` (D60). Selects
without the lock from a snapshot of `state.json`, encodes into a work file below `state/encoding-work/` (D159) and
takes over under the storage lock only if job and raw source are still valid. Errors per D63: discard encoding errors
immediately, retry interruptions immediately, I/O and takeover errors with spacing; discard after three consecutive
failures. The next sync reloads a discarded original. Too little room below state/ (`state_full`) only waits with
spacing: it never counts and never discards (plan user-decisions §6b, F5).
"""

import copy
import errno
import os
import signal
import sys
import threading
import time
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path

from upb_sync_core import build_info, run
from upb_sync_core.storage import lock, migration
from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import Storage, PathInvalid
from upb_sync_core.storage.state import SOURCE_CONTENT_PATH, FileEntry, is_data_path, timestamp
from upb_sync_core.output.errors import ErrorCode, location_of
from upb_sync_core.output import console
from upb_sync_core.output.log import Log, install_error_channels, install_guards, tame_libraries, untame_libraries
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.media.download import read, sha256
from upb_sync_core.media.encoding import source_content
from upb_sync_encode_videos.encoder_settings import EncoderSettings, InvalidSetting
from upb_sync_encode_videos.encoder_settings import read as read_encoder_settings
from upb_sync_encode_videos.video import encode_stream
from upb_sync_core.net.subprocesses import FfmpegError, SubprocessRejected

# Fixed ticks and limits (plan §3); no configuration.
TICK = 60
HEARTBEAT = 60
LOCK_INTERVAL = 5
MAX_FAILURES = 3
MAX_TAKEOVERS = 3
MAX_DISCARDED = 1000
EXIT_OK, EXIT_ERROR, EXIT_USAGE = 0, 1, 4
DIRECTORIES = ("data", "logs", "state")
STATE_RESERVE = 256 * 1024 * 1024  # free bytes below state/ beside the raw files of a job (plan user-decisions §6b)


def spacing(count: int) -> int:
    """1, 2, 4, … minutes, at most 60 (seconds)."""
    return min(3600, 60 * 2 ** (count - 1))


def _ids(entry) -> list[int]:
    return [i for i in (entry["course"], entry["cmid"]) if i is not None]


class Ended(Exception):
    """SIGTERM or SIGINT: stop `ffmpeg`, do not finish encoding; the job stays open (§6.2)."""


class _Failure(Exception):
    """Job-related failure; `kind` is `interruption` (without spacing) or `io` (with spacing)."""

    def __init__(self, error: ErrorCode, kind: str, *, comparison: str | None = None, takeover: bool = False):
        self.error = error
        self.kind = kind
        self.comparison = comparison
        self.takeover = takeover  # can be taken over again with the same output
        super().__init__(error.value)


class Snapshot:
    """Service state in memory; main loop and heartbeat thread change it only under the lock (N-2)."""

    def __init__(self, storage: Storage, payload: dict):
        self._storage = storage
        self.payload = payload
        self._lock = threading.RLock()

    def __enter__(self):
        self._lock.acquire()
        return self.payload

    def __exit__(self, *_):
        self._lock.release()

    def save(self) -> None:
        """The only write path for `state/encoding-service.json`: snapshot and write under the same lock."""
        with self._lock:
            status.save_service_state(self._storage, copy.deepcopy(self.payload))


class Service:
    def __init__(self, root: Path, log: Log, *, time_of_day=None, wait=None, settings: EncoderSettings | None = None):
        self.root = Path(root).absolute()
        self.log = log
        self.settings = settings or EncoderSettings()
        self.register = SecretRegister()  # empty: the service knows no run secret (§8)
        self.storage = Storage(self.root, self.register, log)
        self.time_of_day = time_of_day or (lambda: datetime.now(UTC))
        self._wait = wait
        self.stop = threading.Event()
        self.state_now: Snapshot | None = None
        self._service_lock = None
        self._end_heartbeat = threading.Event()
        self._heartbeat = None
        self._not_before: dict[str, tuple[str, datetime]] = {}
        self._ended = False
        self._state_full: dict[str, int] = {}  # job → consecutive `state_full` (never a D63 count)
        self._migration_reported = False
        self._placement_reported = False

    # Life cycle

    def start(self, *, heartbeat: bool = True) -> None:
        self.log.event(step="service_start", version=build_info.version(), commit=build_info.commit(),
                       video_preset=self.settings.preset, video_threads=self.settings.threads)
        reported = []

        def wait():
            if self.stop.is_set():
                raise Ended
            if not reported:
                reported.append(True)
                self.log.event(step="service_waiting")

        self._service_lock = lock.take(self.root, lock.SERVICE, wait_time=None, tick=LOCK_INTERVAL,
                                         on_wait=wait)
        self._migrate_service_state(wait)
        self.storage.remove_work_leftovers()  # one service at a time: every work file is from an ended run
        self.state_now = Snapshot(self.storage, status.load_service_state(self.storage) or status.newer_service_state())
        self.progress()
        self.state_now.save()
        if heartbeat:
            self._heartbeat = threading.Thread(target=self._heartbeat_loop, name="heartbeat", daemon=True)
            self._heartbeat.start()

    def _migrate_service_state(self, wait) -> None:
        """The only writer migrates its own service state (plan readability §8.4): with the old lock held, a
        valid version 1 becomes version 2 (epoch, counter and unreported discards stay); invalid → new epoch.
        The old file and the old lock file are removed in both cases."""
        old = self.root / "state" / migration.OLD_SERVICE_FILE
        if (self.root / "state" / status.SERVICE_FILE).exists() or not old.exists():
            return
        with lock.take(self.root, migration.OLD_SERVICE_LOCK, wait_time=None, tick=LOCK_INTERVAL, on_wait=wait):
            new = migration.service_state_v2(migration.read_json(old))
            if new is not None:
                status.save_service_state(self.storage, new)
                self.log.event(step="service_state_migrated")
            # An invalid old state counts as missing (D78): the service starts a new epoch, the old file goes.
            self.storage.delete_state(old)
            self.storage.delete_state(self.root / "state" / migration.OLD_SERVICE_LOCK)

    def _heartbeat_loop(self) -> None:
        while not self._end_heartbeat.wait(HEARTBEAT):
            try:
                self.state_now.save()
            except Exception as exc:
                self.log.event(level="error", step="service_error", error=ErrorCode.INTERNAL_ERROR,
                                  location=location_of(exc))

    def terminate(self) -> None:
        if self._ended:
            return
        self._ended = True
        self._end_heartbeat.set()
        if self._heartbeat is not None:
            self._heartbeat.join()
        try:
            if self.state_now is not None:
                self.state_now.save()
        finally:
            if self._service_lock is not None:
                self._service_lock.release()
            self.log.event(step="service_end")

    def run(self) -> int:
        """After the start, the loop ends only on a signal; exceptions are service errors with spacing."""
        error = 0
        try:
            while True:
                try:
                    pause = self.tick()
                    error = 0
                except Ended:
                    raise
                except Exception as exc:
                    error += 1
                    self.log.event(level="error", step="service_error", error=ErrorCode.INTERNAL_ERROR,
                                      location=location_of(exc))
                    pause = spacing(error)
                if pause:
                    self.wait(pause)
        except Ended:
            return EXIT_OK

    # Progress and waiting

    def progress(self) -> None:
        """The heartbeat reports the last progress, not the clock time; a stop signal ends here."""
        if self.stop.is_set():
            raise Ended
        with self.state_now as d:
            d["heartbeat"] = timestamp(self.time_of_day())

    def wait(self, seconds: float) -> None:
        if self._wait is not None:
            self._wait(seconds)
        else:
            finish = time.monotonic() + seconds
            while (rest := finish - time.monotonic()) > 0:
                if self.stop.wait(min(LOCK_INTERVAL, rest)):
                    raise Ended
                self.progress()
        self.progress()

    def _storage_lock(self):
        return lock.take(self.root, wait_time=None, tick=LOCK_INTERVAL, on_wait=self.progress)

    # Tick

    def tick(self) -> float:
        """One pass; returns the pause until the next one (0 after a processed job)."""
        self.progress()
        if migration.pending(self.root):  # the sync migrates the storage; no takeover, no error count (§8.1)
            if not self._migration_reported:
                self._migration_reported = True
                self.log.event(step="migration_pending")
            return TICK
        if (self.root / "state" / status.PLACEMENT_FILE).exists():  # job targets may be stale until the sync recovered (N6)
            if not self._placement_reported:
                self._placement_reported = True
                self.log.event(step="placement_pending")
            return TICK
        self._placement_reported = False
        snapshot = status.load(self.storage)
        self._clean(snapshot)
        self._crash(snapshot)
        chosen = self._choose(snapshot)
        if chosen is None:
            return TICK
        self._process(*chosen, snapshot)
        return 0

    def _clean(self, snapshot) -> None:
        jobs = snapshot.encoding_jobs
        displaced = 0
        with self.state_now as d:
            changed = False
            for k, f in list(d["failures"].items()):
                a = jobs.get(k)
                if a is None or a["source_content_sha256"] != f["source_content_sha256"] or a["since"] != f["since"]:
                    del d["failures"][k]
                    changed = True
            for k in list(d["retries"]):
                if k not in jobs:
                    del d["retries"][k]
                    changed = True

            def reported(m):
                marker = snapshot.encoding_reports.get(str(m["course"]))
                return marker is not None and marker["epoch"] == d["epoch"] and marker["number"] >= m["number"]

            kept = [m for m in d["discarded"] if not reported(m)]
            if len(kept) > MAX_DISCARDED:
                displaced = len(kept) - MAX_DISCARDED
                kept = kept[displaced:]
            if len(kept) != len(d["discarded"]):
                d["discarded"] = kept
                changed = True
        for k in list(self._not_before):
            if k not in jobs:
                del self._not_before[k]
        for k in list(self._state_full):
            if k not in jobs:
                del self._state_full[k]
        if displaced:
            self.log.event(level="error", step="service_error", comparison="reports_displaced",
                              count=displaced)
        if changed:
            self.state_now.save()

    def _crash(self, snapshot) -> None:
        """An open attempt without `interrupted` comes from a crash: interruption `kodierung_absturz`."""
        with self.state_now as d:
            attempt = d["attempt"]
        if attempt is None:
            return
        a = snapshot.encoding_jobs.get(attempt["job"])
        if attempt["interrupted"] is None and a is not None and a["source_content_sha256"] == attempt["source_content_sha256"]:
            self._failure(attempt["job"], a, _Failure(ErrorCode.ENCODING_CRASH, "interruption"))
            return
        with self.state_now as d:
            d["attempt"] = None
        self.state_now.save()

    def _choose(self, snapshot):
        now = self.time_of_day()
        candidates = []
        for k, a in snapshot.encoding_jobs.items():
            blocked = self._not_before.get(k)
            if blocked is not None and blocked[0] == a["since"] and now < blocked[1]:
                continue
            if all((snapshot.parts.get(e) or {}).get("complete") is True for e in a["inputs"]):
                candidates.append((a["since"], k))
        if not candidates:
            return None
        _, k = min(candidates)
        return k, snapshot.encoding_jobs[k]

    # Checks

    def _inputs(self, job, s) -> list[Path]:
        """Size and SHA-256 of each raw file against `parts` and the source content of the job."""
        paths, hashes = [], []
        for k in job["inputs"]:
            part = s.parts.get(k) or {}
            path = self.root / "state" / "parts" / f"{k}.part"
            try:
                valid = (part.get("complete") is True and not path.is_symlink() and path.is_file()
                           and path.stat().st_size == part.get("length") and sha256(path) == part.get("sha256"))
            except OSError:
                valid = False
            if not valid:
                raise _Failure(ErrorCode.RAW_SOURCE_CHANGED, "io")
            paths.append(path)
            hashes.append(part["sha256"])
        if source_content(job["source_path"], hashes) != job["source_content_sha256"]:
            raise _Failure(ErrorCode.RAW_SOURCE_CHANGED, "io")
        return paths

    def _unchanged(self, job, s) -> bool:
        try:
            self._inputs(job, s)
            return True
        except _Failure:
            return False

    def _check_occupancy(self, s, rel: str, source_path: str, takeover: bool) -> None:
        present = next((e for e in s.files if e.local_path == rel), None)
        if present is not None and present.source_path != source_path:
            raise _Failure(ErrorCode.PATH_INVALID, "io", comparison="destination_occupied", takeover=takeover)

    def _destination(self, job, s, *, takeover: bool) -> Path:
        """The main target is the current `parts[inputs[0]].target`, which B carries along on folder moves."""
        rel = (s.parts.get(job["inputs"][0]) or {}).get("target")
        try:
            if not is_data_path(rel):
                raise PathInvalid
            destination = self.root / rel
            self.storage._parts(destination, ("data",))
        except PathInvalid:
            raise _Failure(ErrorCode.PATH_INVALID, "io", takeover=takeover) from None
        self._check_occupancy(s, rel, job["source_path"], takeover)
        return destination

    # Processing

    def _free(self) -> int:
        result = os.statvfs(self.root / "state")
        return result.f_bavail * result.f_frsize

    def _full(self, k: str, job: dict, comparison: str = "state_full") -> None:
        """Too little room below state/ (or no work file, `work_file`): wait with spacing 1, 2, 4 … 60 min, logged once
        per level; no D63 count, never a discard (a discard would load the original again into the same full state/,
        F5)."""
        count = self._state_full.get(k, 0) + 1
        self._state_full[k] = count
        with self.state_now as d:
            d["attempt"] = None
        self.state_now.save()
        self._not_before[k] = (job["since"], self.time_of_day() + timedelta(seconds=spacing(count)))
        if count == 1 or spacing(count) != spacing(count - 1):
            self.log.event(level="warning", step="job_retry", error=ErrorCode.STORAGE_WRITE_ERROR,
                           comparison=comparison, count=count, ids=_ids(job))

    def _process(self, k: str, job: dict, snapshot) -> None:
        try:
            inputs = self._inputs(job, snapshot)
            self._destination(job, snapshot, takeover=False)
        except _Failure as f:
            self._failure(k, job, f)
            return
        if self._free() < sum(p.stat().st_size for p in inputs) + STATE_RESERVE:
            self._full(k, job)
            return
        try:  # before the attempt marker: a failed open is no crash and no D63 failure (review round 1, UD-R3)
            work, fd = self.storage.open_work_file()
        except (OSError, PathInvalid) as exc:
            full = isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT)
            self._full(k, job, comparison="state_full" if full else "work_file")
            return
        try:  # from here on the work file always goes, whatever fails (code review round 2, UD-R4)
            with self.state_now as d:
                d["attempt"] = {"job": k, "source_content_sha256": job["source_content_sha256"],
                                "started": timestamp(self.time_of_day()), "interrupted": None}
            self.state_now.save()
            self.log.event(step="job_start", ids=_ids(job))
            try:
                with encode_stream(inputs[0], self.root, self.register, self.log, work_fd=fd,
                                   audio_input=inputs[1] if len(inputs) == 2 else None,
                                   audio=job["audio"], duration=job["duration"],
                                   progress=self.progress, preset=self.settings.preset,
                                   threads=self.settings.threads) as stream:
                    taken_over = self._take_over(k, job, stream)
                if taken_over:
                    self._success(k, job)
            except _Failure as f:
                self._failure(k, job, f)
            except FfmpegError as exc:
                if exc.error == ErrorCode.FFMPEG_ERROR and not exc.signal and self._free() < STATE_RESERVE:
                    self._full(k, job)  # measured before the work file is cut or removed
                elif exc.signal:
                    self._failure(k, job, _Failure(exc.error, "interruption", comparison="signal"))
                elif not self._unchanged(job, snapshot):
                    self._failure(k, job, _Failure(ErrorCode.RAW_SOURCE_CHANGED, "io"))
                else:
                    self._discard(k, job, exc.error)
            except SubprocessRejected:
                self._discard(k, job, ErrorCode.SUBPROCESS_REJECTED)
        except Ended:
            with self.state_now as d:
                if d["attempt"] is not None:
                    d["attempt"]["interrupted"] = timestamp(self.time_of_day())
            self.state_now.save()
            raise
        except Exception:
            with self.state_now as d:
                d["attempt"] = None
            self.state_now.save()
            raise
        finally:
            os.close(fd)
            self.storage.remove_work_file(work)

    def _take_over(self, k: str, job: dict, stream) -> bool:
        """At most three takeover attempts with the same output, spacing 1 and 2 min."""
        for nr in range(MAX_TAKEOVERS):
            try:
                with self._storage_lock():
                    return self._takeover(k, job, stream)
            except _Failure as f:
                if not f.takeover or nr == MAX_TAKEOVERS - 1:
                    raise
            self.wait(spacing(nr + 1))
        return False  # unreachable

    def _takeover(self, k: str, job: dict, stream) -> bool:
        """Under the storage lock (plan §5): check, write, one state commit, then delete raw files."""
        current = status.load(self.storage)
        a = current.encoding_jobs.get(k)
        if (a is None or a["source_content_sha256"] != job["source_content_sha256"]
                or a["inputs"] != job["inputs"]):
            self.log.event(step="job_discarded", comparison="job_changed", ids=_ids(job))
            with self.state_now as d:
                d["attempt"] = None
            self.state_now.save()
            return False
        self._inputs(a, current)
        destination = self._destination(a, current, takeover=True)
        source_hash = a["source_content_sha256"] if SOURCE_CONTENT_PATH.fullmatch(a["source_path"]) else None
        entries = []

        def entry(path):
            def build(temp, written):
                entries.append(FileEntry(
                    a["source_path"], **a["version"], sha256=written,
                    local_path=str(path.relative_to(self.root)), encoded=True,
                    tracks=copy.deepcopy(a["tracks"]), source_identity=a["source_identity"],
                    source_content_sha256=source_hash))
            return build

        try:
            self.storage.write_stream(destination, stream, before_replace=entry(destination))
        except OSError:
            raise _Failure(ErrorCode.STORAGE_WRITE_ERROR, "io", takeover=True) from None
        except PathInvalid:
            raise _Failure(ErrorCode.PATH_INVALID, "io", takeover=True) from None
        for copy_item in a["copies"]:
            previously = len(entries)
            try:
                if not is_data_path(copy_item["target"]):
                    raise PathInvalid
                self._check_occupancy(current, copy_item["target"], a["source_path"], True)
                destination_copy = self.root / copy_item["target"]
                self.storage.write_stream(destination_copy, read(destination), before_replace=entry(destination_copy))
            except (OSError, PathInvalid, _Failure) as exc:
                # The main takeover counts; the next sync catches up on the copy via `_copy`.
                del entries[previously:]
                code = ErrorCode.STORAGE_WRITE_ERROR if isinstance(exc, OSError) else ErrorCode.PATH_INVALID
                self.log.event(level="warning", step="job_taken_over", error=code, ids=_ids(copy_item))
        new = {e.local_path for e in entries}
        current.files = [e for e in current.files if e.local_path not in new] + entries
        del current.encoding_jobs[k]
        for e in a["inputs"]:
            current.parts.pop(e, None)
        try:
            status.save(self.storage, current)
        except OSError:
            raise _Failure(ErrorCode.STORAGE_WRITE_ERROR, "io", takeover=True) from None
        self._delete_raw_files(a)
        return True

    def _delete_raw_files(self, job) -> None:
        for e in job["inputs"]:
            self.storage.delete_part(self.root / "state" / "parts" / f"{e}.part")

    def _success(self, k: str, job: dict) -> None:
        with self.state_now as d:
            d["attempt"] = None
            d["failures"].pop(k, None)
            d["retries"].pop(k, None)
        self.state_now.save()
        self._not_before.pop(k, None)
        self._state_full.pop(k, None)
        self.log.event(step="job_taken_over", ids=_ids(job))

    def _failure(self, k: str, job: dict, f: _Failure) -> None:
        """Counts consecutive failures of the same job with the same source content and `seit`."""
        with self.state_now as d:
            old = d["failures"].get(k)
            equal = (old is not None and old["source_content_sha256"] == job["source_content_sha256"]
                      and old["since"] == job["since"])
            count = old["count"] + 1 if equal else 1
        if count >= MAX_FAILURES:
            self._discard(k, job, f.error)
            return
        now = self.time_of_day()
        with self.state_now as d:
            d["failures"][k] = {"source_content_sha256": job["source_content_sha256"], "since": job["since"],
                                    "count": count}
            before = d["retries"].get(k)
            nr = d["next_number"]
            d["next_number"] = nr + 1
            d["retries"][k] = {"number": nr, "course": job["course"], "cmid": job["cmid"],
                                      "error": ErrorCode(f.error).value,
                                      "count": before["count"] + 1 if before else 1, "last": timestamp(now)}
            d["attempt"] = None
        self.state_now.save()
        if f.kind == "io":
            self._not_before[k] = (job["since"], now + timedelta(seconds=spacing(count)))
        self.log.event(level="warning", step="job_retry", error=f.error, comparison=f.comparison,
                          count=count, ids=_ids(job))

    def _discard(self, k: str, job: dict, error: ErrorCode) -> None:
        """D63 under the storage lock: state commit, then report, then delete raw files (N-7)."""
        with self._storage_lock():
            current = status.load(self.storage)
            a = current.encoding_jobs.get(k)
            if (a is None or a["source_content_sha256"] != job["source_content_sha256"]
                    or a["since"] != job["since"]):
                with self.state_now as d:
                    d["attempt"] = None
                    d["failures"].pop(k, None)
                self.state_now.save()
                self.log.event(step="job_discarded", comparison="job_changed", ids=_ids(job))
                return
            del current.encoding_jobs[k]
            for e in a["inputs"]:
                current.parts.pop(e, None)
            status.save(self.storage, current)
            with self.state_now as d:
                nr = d["next_number"]
                d["next_number"] = nr + 1
                d["discarded"].append({"number": nr, "job": k, "course": job["course"], "cmid": job["cmid"],
                                       "error": ErrorCode(error).value, "time": timestamp(self.time_of_day())})
                d["retries"].pop(k, None)
                d["failures"].pop(k, None)
                d["attempt"] = None
            self.state_now.save()
            self._delete_raw_files(a)
        self._not_before.pop(k, None)
        self.log.event(level="error", step="job_discarded", error=error, comparison="reload",
                          ids=_ids(job))


def _directories_ready(root: Path, message: Log) -> bool:
    ready = True
    for name in DIRECTORIES:
        path = root / name
        if path.is_symlink() or not path.is_dir():
            error = ErrorCode.DIRECTORY_MISSING
        elif not os.access(path, os.W_OK | os.X_OK):
            error = ErrorCode.DIRECTORY_NOT_WRITABLE
        else:
            continue
        message.event(level="error", step=f"check_{name}", error=error)
        ready = False
    return ready


def _state_ready(root: Path, message: Log) -> bool:
    """Check service lock and service state before the log; otherwise every restart would create a log file (MZ-R6)."""
    state_now = root / "state" / status.SERVICE_FILE
    try:
        lock.check(root, lock.SERVICE)
        if state_now.is_symlink() or (state_now.exists() and not state_now.is_file()):
            raise OSError
    except OSError:
        message.event(level="error", step="check_state", error=ErrorCode.PATH_INVALID)
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    """`encode-videos` without arguments; start errors end with 4 before the log is opened, only on stderr."""
    install_guards()  # plan operator-config §6.3 (D176)
    console.install("encode-videos")  # plan operator-config §6.2: the checked lines also in logs/encode-videos/
    argv = sys.argv[1:] if argv is None else list(argv)
    register = SecretRegister()
    message = Log.only_stderr(register, strict=False)
    if argv:
        message.event(level="error", error=ErrorCode.INVALID_CALL)
        return EXIT_USAGE
    if run.old_mount_present():  # old override mount target (D131): stop before lock and log
        message.event(level="error", error=ErrorCode.OLD_MOUNT_PATH)
        return EXIT_USAGE
    try:
        settings = read_encoder_settings(os.environ)
    except InvalidSetting as invalid:  # names the setting, never the value (plan ops-diagnostics §4.1)
        message.event(level="error", error=ErrorCode.INVALID_CALL, comparison=invalid.name)
        return EXIT_USAGE
    root = Path(os.environ.get("SYNC_ROOT", ".")).absolute()
    if not _directories_ready(root, message) or not _state_ready(root, message):
        return EXIT_USAGE
    try:
        log = Log.open_in(root / "logs", register, strict=False, prefix="encoding-")
    except OSError:
        message.event(level="error", error=ErrorCode.INTERNAL_ERROR, location="upb_sync_encode_videos.encoding_service:main")
        return EXIT_ERROR
    service = Service(root, log, settings=settings)
    old_channels = (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning)
    old_signals = {s: signal.signal(s, lambda number, frame: service.stop.set())
                    for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        install_error_channels(log)
        tame_libraries(log)
        try:
            service.start()
            return service.run()
        except Ended:
            return EXIT_OK
        finally:
            service.terminate()
    except BaseException as exception:
        log.event(level="error", error=ErrorCode.INTERNAL_ERROR, location=location_of(exception))
        return EXIT_ERROR
    finally:
        untame_libraries()
        sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning = old_channels
        for s, handler in old_signals.items():
            signal.signal(s, handler)
        log.close()
