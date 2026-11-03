"""Ablagesperre `state/.sperre` und Dienstsperre `state/.kodierdienst.sperre` (Plan Medien-zweistufig §5).

`flock` exklusiv je offener Dateibeschreibung; Deskriptoren mit `O_CLOEXEC`, damit `ffmpeg` keinen erbt.
Reihenfolge immer Dienstsperre → Ablagesperre. Wirkt nur auf demselben lokalen Dateisystem (V3).
"""

import fcntl
import os
import time
from pathlib import Path

STORAGE = ".sperre"
SERVICE = ".kodierdienst.sperre"

_clock = time.monotonic
_sleep = time.sleep


class Blocked(Exception):
    """Die Sperre blieb über die Wartezeit belegt."""


class Lock:
    def __init__(self, fd: int):
        self.fd = fd

    def release(self) -> None:
        if self.fd is not None:
            os.close(self.fd)  # schließt die Dateibeschreibung und gibt den flock frei
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.release()


def check(root: Path, name: str) -> None:
    """Sperrdatei anlegen und öffnen, ohne zu sperren; `OSError`, wenn sie nicht nutzbar ist."""
    if name not in (STORAGE, SERVICE):
        raise ValueError
    os.close(os.open(Path(root) / "state" / name, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600))


def take(root: Path, name: str = STORAGE, *, wait_time: float | None = 600, tick: float = 1.0,
         on_wait=None) -> Lock:
    """Exklusiv nehmen; belegt alle `takt` Sekunden erneut, nach `wartezeit` `Gesperrt` (None: unbegrenzt).

    `beim_warten` läuft je Wartezyklus und darf das Warten durch eine Ausnahme beenden.
    """
    if name not in (STORAGE, SERVICE):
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
