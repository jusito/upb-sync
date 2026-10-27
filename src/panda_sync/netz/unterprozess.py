"""Schnittstellen für Unterprozesse (Policy §1.9, spec.md Garantie 2).

- `ffmpeg` nur mit `-protocol_whitelist file` vor jeder Eingabe und nur mit
  lokalen Pfaden unter den erlaubten Wurzeln; keine Secrets als Argument.
- `yt-dlp` läuft nie als Unterprozess, sondern in E als Bibliothek mit einem
  `YtDlpHandler`, der jeden Request an den `PolicyClient` gibt.
- Jedes andere Programm wird abgelehnt.

Ausgaben von Unterprozessen werden nie weitergereicht; geloggt werden nur
Exit-Code und Dauer. A selbst startet keinen Unterprozess.
"""

import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister

FFMPEG = "ffmpeg"


class UnterprozessAbgelehnt(Exception):
    """Aufruf nicht erlaubt. Trägt keinen Text (Argumente können Secrets enthalten)."""


class YtDlpHandler(Protocol):
    """Request-Handler für yt-dlp (AP E): jeder Request geht durch den PolicyClient."""

    def sende(self, methode: str, url: str, *, headers: dict, content: bytes | None): ...


def _unter_wurzel(pfad: str, wurzeln: tuple[Path, ...]) -> bool:
    if not pfad.startswith("/") or ":" in pfad or "\x00" in pfad:
        return False
    aufgeloest = Path(pfad).resolve(strict=False)
    return any(aufgeloest.is_relative_to(Path(w).resolve(strict=False)) for w in wurzeln)


@dataclass(frozen=True)
class FfmpegAufruf:
    argumente: tuple[str, ...]

    def befehl(self) -> list[str]:
        return [FFMPEG, *self.argumente]


def aufruf(programm: str, argumente: list[str], register: SecretRegister, wurzeln: tuple[Path, ...]) -> FfmpegAufruf:
    """Baut einen erlaubten Aufruf oder wirft `UnterprozessAbgelehnt`."""
    if programm != FFMPEG or not argumente:
        raise UnterprozessAbgelehnt
    if any(register.enthaelt(a) or "://" in a for a in argumente):
        raise UnterprozessAbgelehnt
    whitelist_gesetzt = False
    eingaben = []
    i = 0
    while i < len(argumente):
        arg = argumente[i]
        if arg == "-protocol_whitelist":
            if i + 1 >= len(argumente) or argumente[i + 1] != "file":
                raise UnterprozessAbgelehnt
            whitelist_gesetzt = True
            i += 2
            continue
        if arg == "-i":
            if not whitelist_gesetzt or i + 1 >= len(argumente):
                raise UnterprozessAbgelehnt
            eingaben.append(argumente[i + 1])
            whitelist_gesetzt = False
            i += 2
            continue
        i += 1
    ausgabe = argumente[-1]
    if not eingaben or ausgabe in eingaben or ausgabe.startswith("-"):
        raise UnterprozessAbgelehnt
    if not all(_unter_wurzel(p, wurzeln) for p in (*eingaben, ausgabe)):
        raise UnterprozessAbgelehnt
    return FfmpegAufruf(tuple(argumente))


def fuehre_aus(ffmpeg: FfmpegAufruf, log: Log, *, timeout: float | None = None) -> int:
    """Startet ffmpeg ohne Eingabe und verwirft stdout/stderr; loggt nur Exit-Code und Dauer."""
    if type(ffmpeg) is not FfmpegAufruf:
        raise UnterprozessAbgelehnt
    beginn = time.monotonic()
    ergebnis = subprocess.run(
        ffmpeg.befehl(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        timeout=timeout,
        check=False,
    )
    log.ereignis(schritt="ffmpeg", kennzahl="exit_code", wert=ergebnis.returncode,
                 dauer_ms=int((time.monotonic() - beginn) * 1000))
    return ergebnis.returncode
