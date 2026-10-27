"""Schnittstellen für Unterprozesse (Policy §1.9, spec.md Garantie 2).

- `ffmpeg` nur über die fachlich enge Schnittstelle `FfmpegAufruf`: genau eine
  lokale Eingabe und eine lokale Ausgabe unter den erlaubten Wurzeln, Audio
  kopieren oder AAC. Die Argumente baut dieses Modul selbst, immer mit
  `-protocol_whitelist file` vor der Eingabe; es gibt keine freien Optionen.
- `fuehre_aus` prüft jeden Aufruf vor dem Start erneut, auch einen direkt
  gebauten oder nachträglich veränderten.
- `yt-dlp` läuft nie als Unterprozess, sondern in E als Bibliothek mit einem
  `YtDlpHandler`, der jeden Request an den `PolicyClient` gibt.
- Jedes andere Programm wird abgelehnt.

Ausgaben von Unterprozessen werden nie weitergereicht; geloggt werden nur
Exit-Code und Dauer. A selbst startet keinen Unterprozess.
"""

import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister

FFMPEG = "ffmpeg"
AUDIO = {"copy": ("copy",), "aac": ("aac", "-b:a", "128k")}
# Nur Zeichen, die ffmpeg weder als Protokoll (`:`), Muster (`%`), Pipe (`|`) noch Option deutet
_LOKALER_PFAD = re.compile(r"/[A-Za-z0-9 ._~+,=@()\[\]/-]{1,4000}")


class UnterprozessAbgelehnt(Exception):
    """Aufruf nicht erlaubt. Trägt keinen Text (Argumente können Secrets enthalten)."""


class YtDlpHandler(Protocol):
    """Request-Handler für yt-dlp (AP E): jeder Request geht durch den PolicyClient."""

    def sende(self, methode: str, url: str, *, headers: dict, content: bytes | None): ...


@dataclass(frozen=True)
class FfmpegAufruf:
    eingabe: str
    ausgabe: str
    audio: str = "copy"


def _lokal_unter_wurzel(pfad, wurzeln: tuple[Path, ...]) -> bool:
    if not isinstance(pfad, str) or not _LOKALER_PFAD.fullmatch(pfad):
        return False
    if any(teil in (".", "..") for teil in pfad.split("/")):
        return False
    aufgeloest = Path(pfad).resolve(strict=False)
    return any(aufgeloest.is_relative_to(Path(w).resolve(strict=False)) for w in wurzeln)


def _pruefe(a: FfmpegAufruf, register: SecretRegister, wurzeln: tuple[Path, ...]) -> None:
    if type(a) is not FfmpegAufruf or a.audio not in AUDIO or not wurzeln:
        raise UnterprozessAbgelehnt
    if not _lokal_unter_wurzel(a.eingabe, wurzeln) or not _lokal_unter_wurzel(a.ausgabe, wurzeln):
        raise UnterprozessAbgelehnt
    if Path(a.eingabe).resolve(strict=False) == Path(a.ausgabe).resolve(strict=False):
        raise UnterprozessAbgelehnt
    if any(register.enthaelt(t) for t in (a.eingabe, a.ausgabe)):
        raise UnterprozessAbgelehnt


def befehl(a: FfmpegAufruf) -> list[str]:
    """Feste Argumente nach D12/D20 und Notizen §3; nur Eingabe, Ausgabe und Audiomodus variieren."""
    return [
        FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error",
        "-protocol_whitelist", "file", "-i", a.eingabe,
        "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", "-crf", "27", "-preset", "veryslow",
        "-c:a", *AUDIO[a.audio],
        "-f", "mp4", "-y", a.ausgabe,
    ]


def aufruf(programm: str, eingabe: str, ausgabe: str, register: SecretRegister, wurzeln: tuple[Path, ...],
           *, audio: str = "copy") -> FfmpegAufruf:
    """Baut einen erlaubten Aufruf oder wirft `UnterprozessAbgelehnt`."""
    if programm != FFMPEG:
        raise UnterprozessAbgelehnt
    a = FfmpegAufruf(eingabe=eingabe, ausgabe=ausgabe, audio=audio)
    _pruefe(a, register, wurzeln)
    return a


def fuehre_aus(a: FfmpegAufruf, log: Log, register: SecretRegister, wurzeln: tuple[Path, ...], *,
               timeout: float | None = None) -> int:
    """Prüft erneut, startet ffmpeg ohne Eingabe und verwirft stdout/stderr; loggt nur Exit-Code und Dauer."""
    _pruefe(a, register, wurzeln)
    argumente = befehl(a)
    beginn = time.monotonic()
    ergebnis = subprocess.run(
        argumente,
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
