"""Storage lock `state/.storage.lock` and the service locks `state/.encoding-service.lock` (plan Medien-zweistufig
§5) and `state/.calendar-sync.lock` (plan calendar-sync §8); the scheduler locks (plan scheduler §4.6): service lock
`.sync-scheduler.lock`, run lock `.sync-run.lock`, state lock `.sync-scheduler-state.lock`, taken in this order and
always before the storage lock, which only the child `upb-sync` takes.

`flock` exclusive per open file description; descriptors with `O_CLOEXEC` so that `ffmpeg` inherits none.
Order is always service lock → storage lock. Works only on the same local file system (V3).
"""

import fcntl
import os
import time
from pathlib import Path

STORAGE = ".storage.lock"
SERVICE = ".encoding-service.lock"
CALENDAR = ".calendar-sync.lock"
SCHEDULER = ".sync-scheduler.lock"
RUN = ".sync-run.lock"
SCHEDULER_STATE = ".sync-scheduler-state.lock"
_NAMES = (STORAGE, SERVICE, CALENDAR, SCHEDULER, RUN, SCHEDULER_STATE)
# Old names, taken only by the migration of a storage of version 1 (plan readability §8.1, §8.4).
_OLD = (".sperre", ".kodierdienst.sperre")

_clock = time.monotonic
_sleep = time.sleep


class Blocked(Exception):
    """The lock stayed occupied for the whole wait time."""


class Lock:
    def __init__(self, fd: int):
        self.fd = fd

    def release(self) -> None:
        if self.fd is not None:
            os.close(self.fd)  # closes the file description and releases the flock
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.release()


def check(root: Path, name: str) -> None:
    """Create and open the lock file without locking; `OSError` if it is not usable."""
    if name not in _NAMES:
        raise ValueError
    os.close(os.open(Path(root) / "state" / name, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600))


def take(root: Path, name: str = STORAGE, *, wait_time: float | None = 600, tick: float = 1.0,
         on_wait=None) -> Lock:
    """Take exclusively; if occupied retry every `tick` seconds, after `wait_time` raise `Blocked` (None: unlimited).

    `on_wait` runs once per wait cycle and may end the wait by raising an exception.
    """
    if name not in (*_NAMES, *_OLD):
        raise ValueError
    fd = os.open(Path(root) / "state" / name, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        begin = _clock()
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return Lock(fd)
            except BlockingIOError:
                pass
            if wait_time is not None and _clock() - begin >= wait_time:
                raise Blocked
            if on_wait is not None:
                on_wait()
            _sleep(tick)
    except BaseException:
        os.close(fd)
        raise
