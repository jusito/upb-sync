"""Console file per service (plan operator-config §6.1, D175 B, D211): the checked stderr lines, also in a file.

`logs/<service>/console-<YYYY-MM-DD>.log` (date UTC of each line), one `os.write` per line with an UTC timestamp,
at most `limit` bytes per file including the closing line (size check and write under `.console.lock`, so that
concurrent processes of one service keep the limit too), files older than `keep_days` removed in the own folder
only. The file receives only lines that already went checked to stderr; `Console` checks nothing itself. Any
`OSError` turns the mirror off for the rest of the process with one fixed line on stderr; it never raises and never
changes an exit code.
"""

import fcntl
import os
import re
import stat
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

LIMIT = 4 * 1024 * 1024
KEEP_DAYS = 14
TRUNCATED = "[upb-sync][WARN] step=console_truncated"
UNAVAILABLE = "[upb-sync][WARN] step=console_unavailable"
_NAME = re.compile(r"console-([0-9]{4}-[0-9]{2}-[0-9]{2})\.log")
_FLAGS = os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
_LOCK_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
LOCK = ".console.lock"  # one per service folder; rotation leaves it, it never grows


def _utcnow() -> datetime:
    return datetime.now(UTC)


def stamp(now: datetime) -> str:
    """`%Y-%m-%dT%H:%M:%S.%fZ` without `strftime`, which imports a module and fails while Python shuts down."""
    return (f"{now.year:04d}-{now.month:02d}-{now.day:02d}T{now.hour:02d}:{now.minute:02d}:{now.second:02d}."
            f"{now.microsecond:06d}Z")


class Console:
    def __init__(self, service: str, logs_dir: Path, *, clock=_utcnow, limit: int = LIMIT, keep_days: int = KEEP_DAYS,
                 owner: int | None = None):
        """`owner`: write only when `logs_dir` belongs to this UID (validate-env, plan §6.2)."""
        self.folder = Path(logs_dir) / service
        self.logs_dir = Path(logs_dir)
        self.clock, self.limit, self.keep_days, self.owner = clock, limit, keep_days, owner
        self.off = False
        self._rotated: set[date] = set()
        self._full: set[date] = set()

    def mirror(self, line: str) -> None:
        if self.off:
            return
        try:
            self._write(line)
        except OSError:
            self.off = True
            try:
                sys.stderr.write(UNAVAILABLE + "\n")
                sys.stderr.flush()
            except (OSError, ValueError):
                pass

    def _folder(self) -> None:
        if self.owner is not None:
            info = os.lstat(self.logs_dir)
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != self.owner:
                raise PermissionError
        try:
            os.mkdir(self.folder, 0o750)
        except FileExistsError:  # also another process of the same service at the same moment
            pass
        info = os.lstat(self.folder)
        if not stat.S_ISDIR(info.st_mode):  # also a symlink
            raise NotADirectoryError

    def _rotate(self, today: date) -> None:
        for name in os.listdir(self.folder):
            match = _NAME.fullmatch(name)
            if match is None:
                continue
            try:
                day = date.fromisoformat(match[1])
            except ValueError:
                continue
            path = self.folder / name
            try:  # another process of the same service may rotate at the same moment (OCR-R4)
                if day < today - timedelta(days=self.keep_days) and stat.S_ISREG(os.lstat(path).st_mode):
                    os.unlink(path)
            except FileNotFoundError:
                continue

    def _write(self, line: str) -> None:
        now = self.clock()
        today = now.date()
        if today in self._full:
            return
        self._folder()
        if today not in self._rotated:
            self._rotate(today)
            self._rotated.add(today)
        payload = f"{stamp(now)} {line}\n".encode("utf-8")
        closing = f"{stamp(now)} {TRUNCATED}\n".encode("utf-8")
        # One step across processes: size check and write under a lock beside the files (Codex review round 2,
        # OCR-R7); every line leaves room for the closing line, so the file never passes the limit.
        lock = os.open(self.folder / LOCK, _LOCK_FLAGS, 0o640)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            fd = os.open(self.folder / f"console-{today.isoformat()}.log", _FLAGS, 0o640)
            try:
                size = os.fstat(fd).st_size
                ending = TRUNCATED.encode() + b"\n"
                closed = size >= len(ending) and os.pread(fd, len(ending), size - len(ending)) == ending
                if closed or size + len(closing) > self.limit:
                    self._full.add(today)
                    return
                if size + len(payload) + len(closing) > self.limit:
                    payload = closing
                    self._full.add(today)
                os.write(fd, payload)
            finally:
                os.close(fd)
        finally:
            os.close(lock)


_ACTIVE: Console | None = None


def install(service: str, *, owner_required: bool = False) -> Console:
    """One console per process below `$SYNC_ROOT/logs` (plan §6.2). With `owner_required` (validate-env) only when
    the process is not root and `logs/` belongs to its UID; else the first line reports `console_unavailable`."""
    global _ACTIVE
    owner = None
    if owner_required:
        owner = os.geteuid() if os.geteuid() != 0 else -1  # root never owns the mirror
    _ACTIVE = Console(service, Path(os.environ.get("SYNC_ROOT", ".")) / "logs", owner=owner)
    return _ACTIVE


def uninstall() -> None:
    global _ACTIVE
    _ACTIVE = None


def mirror(line: str) -> None:
    if _ACTIVE is not None:
        _ACTIVE.mirror(line)
