"""Ablagesperre `state/.sperre` und Dienstsperre `state/.kodierdienst.sperre` (Plan Medien-zweistufig §5).

`flock` exklusiv je offener Dateibeschreibung; Deskriptoren mit `O_CLOEXEC`, damit `ffmpeg` keinen erbt.
Reihenfolge immer Dienstsperre → Ablagesperre. Wirkt nur auf demselben lokalen Dateisystem (V3).
"""

import fcntl
import os
import time
from pathlib import Path

ABLAGE = ".sperre"
DIENST = ".kodierdienst.sperre"

_uhr = time.monotonic
_schlafe = time.sleep


class Gesperrt(Exception):
    """Die Sperre blieb über die Wartezeit belegt."""


class Sperre:
    def __init__(self, fd: int):
        self.fd = fd

    def freigeben(self) -> None:
        if self.fd is not None:
            os.close(self.fd)  # schließt die Dateibeschreibung und gibt den flock frei
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.freigeben()


def pruefe(wurzel: Path, name: str) -> None:
    """Sperrdatei anlegen und öffnen, ohne zu sperren; `OSError`, wenn sie nicht nutzbar ist."""
    if name not in (ABLAGE, DIENST):
        raise ValueError
    os.close(os.open(Path(wurzel) / "state" / name, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600))


def nimm(wurzel: Path, name: str = ABLAGE, *, wartezeit: float | None = 600, takt: float = 1.0,
         beim_warten=None) -> Sperre:
    """Exklusiv nehmen; belegt alle `takt` Sekunden erneut, nach `wartezeit` `Gesperrt` (None: unbegrenzt).

    `beim_warten` läuft je Wartezyklus und darf das Warten durch eine Ausnahme beenden.
    """
    if name not in (ABLAGE, DIENST):
        raise ValueError
    fd = os.open(Path(wurzel) / "state" / name, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    try:
        beginn = _uhr()
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return Sperre(fd)
            except BlockingIOError:
                pass
            if wartezeit is not None and _uhr() - beginn >= wartezeit:
                raise Gesperrt
            if beim_warten is not None:
                beim_warten()
            _schlafe(takt)
    except BaseException:
        os.close(fd)
        raise
