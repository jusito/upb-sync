"""Einziger Prozessweg: feste ffmpeg-Argumente, geprüfte lokale Eingaben, eigener memfd."""

import os
import re
import subprocess
import time
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister

FFMPEG = "ffmpeg"
AUDIO = {"copy": ("copy",), "aac": ("aac", "-b:a", "128k")}
_PROTOKOLL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
MAX_PFAD_BYTES = 4096
# Nutzer, 2026-10-27: 720p als Zielgrenze, ohne Upscale; gerade Encodermaße.
SKALIERUNG = (
    "scale=w='trunc(min(min(iw,1280),min(ih,720)*dar)/2)*2':h='trunc(min(min(ih,720),min(iw,1280)/dar)/2)*2',setsar=1"
)


class UnterprozessAbgelehnt(Exception):
    """Aufruf nicht erlaubt; kein fremder Text."""


class FfmpegFehler(Exception):
    def __init__(self, fehler: Fehler, *, signal: bool = False):
        self.fehler = fehler
        self.signal = signal  # durch ein fremdes Signal beendet, z. B. OOM (Plan Medien-zweistufig §6.3)
        super().__init__(fehler.value)


class YtDlpHandler(Protocol):
    def sende(self, methode: str, url: str, *, headers: dict, content: bytes | None): ...


@dataclass(frozen=True)
class FfmpegAufruf:
    eingabe: str
    audio: str = "copy"
    audio_eingabe: str | None = None


def _lokal_unter_wurzel(pfad, wurzeln: tuple[Path, ...]) -> bool:
    if not isinstance(pfad, str) or not pfad.startswith("/") or pfad.startswith("-") or _PROTOKOLL.match(pfad):
        return False
    if len(pfad.encode("utf-8", "surrogatepass")) > MAX_PFAD_BYTES or "%" in pfad:
        return False
    if any(unicodedata.category(z).startswith("C") for z in pfad):
        return False
    if any(teil in ("", ".", "..") for teil in pfad.split("/")[1:]):
        return False
    aufgeloest = Path(pfad).resolve(strict=False)
    return any(aufgeloest.is_relative_to(Path(w).resolve(strict=False)) for w in wurzeln)


def _pruefe(a: FfmpegAufruf, register: SecretRegister, wurzeln: tuple[Path, ...]) -> None:
    if type(a) is not FfmpegAufruf or a.audio not in AUDIO or not wurzeln:
        raise UnterprozessAbgelehnt
    eingaben = [a.eingabe] + ([a.audio_eingabe] if a.audio_eingabe is not None else [])
    if any(not _lokal_unter_wurzel(p, wurzeln) or register.enthaelt(p) for p in eingaben):
        raise UnterprozessAbgelehnt
    if len({Path(p).resolve(strict=False) for p in eingaben}) != len(eingaben):
        raise UnterprozessAbgelehnt


def befehl(a: FfmpegAufruf, fd: int) -> list[str]:
    argumente = [
        FFMPEG,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-protocol_whitelist",
        "file",
        "-i",
        a.eingabe,
    ]
    if a.audio_eingabe is not None:
        argumente += ["-protocol_whitelist", "file", "-i", a.audio_eingabe]
    return argumente + [
        "-map",
        "0:v:0",
        "-map",
        "1:a:0" if a.audio_eingabe else "0:a?",
        "-vf",
        SKALIERUNG,
        "-c:v",
        "libx264",
        "-crf",
        "27",
        "-preset",
        "veryslow",
        "-c:a",
        *AUDIO[a.audio],
        "-movflags",
        "+faststart",
        "-f",
        "mp4",
        "-y",
        f"/dev/fd/{fd}",
    ]


def aufruf(
    programm: str,
    eingabe: str,
    register: SecretRegister,
    wurzeln: tuple[Path, ...],
    *,
    audio: str = "copy",
    audio_eingabe: str | None = None,
) -> FfmpegAufruf:
    if programm != FFMPEG:
        raise UnterprozessAbgelehnt
    a = FfmpegAufruf(eingabe, audio, audio_eingabe)
    _pruefe(a, register, wurzeln)
    return a


class FfmpegStrom:
    """Seekbarer, nur lesbarer Zugriff für MP4-Prüfung und anschließendes Schreiben."""

    def __init__(self, fd: int):
        self._fd = fd

    def read(self, n: int = -1) -> bytes:
        if n < 0:
            n = os.fstat(self._fd).st_size - os.lseek(self._fd, 0, os.SEEK_CUR)
        return os.read(self._fd, n)

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        return os.lseek(self._fd, offset, whence)

    def tell(self) -> int:
        return self.seek(0, os.SEEK_CUR)

    def __iter__(self):
        self.seek(0)
        while chunk := self.read(65536):
            yield chunk


@contextmanager
def ffmpeg_strom(
    a: FfmpegAufruf,
    log: Log,
    register: SecretRegister,
    wurzeln: tuple[Path, ...],
    *,
    timeout: float = 14400,
    max_bytes: int = 2048 * 1024 * 1024,
    fortschritt=None,
):
    """`fortschritt` läuft je Poll eines noch lebenden Prozesses; eine Ausnahme darin beendet ihn (Kodierdienst)."""
    _pruefe(a, register, wurzeln)
    if timeout <= 0 or max_bytes <= 0:
        raise UnterprozessAbgelehnt
    fd = os.memfd_create("panda-ffmpeg", os.MFD_CLOEXEC)
    proc = None
    beginn = time.monotonic()
    try:
        _pruefe(a, register, wurzeln)  # unmittelbar vor dem Start auch beide Eingaben erneut prüfen
        proc = subprocess.Popen(
            befehl(a, fd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            pass_fds=(fd,),
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        while True:
            if os.fstat(fd).st_size > max_bytes:
                raise FfmpegFehler(Fehler.VIDEO_ZU_GROSS)
            rest = timeout - (time.monotonic() - beginn)
            if rest <= 0:
                raise FfmpegFehler(Fehler.FFMPEG_TIMEOUT)
            try:
                code = proc.wait(timeout=min(0.5, rest))
                break
            except subprocess.TimeoutExpired:
                if fortschritt is not None:
                    fortschritt()
                continue
        # Ein schneller Prozess kann die Grenze zwischen zwei Polls überschreiten und Exit 0 liefern.
        if os.fstat(fd).st_size > max_bytes:
            raise FfmpegFehler(Fehler.VIDEO_ZU_GROSS)
        if code != 0:
            # ffmpeg fängt SIGTERM/SIGINT selbst ab und endet dann mit 255 statt per Signal; beides ist eine
            # Unterbrechung (Fall 2, D63), kein Kodierfehler der Eingabe.
            raise FfmpegFehler(Fehler.FFMPEG_FEHLER, signal=code < 0 or code == 255)
        log.ereignis(
            schritt="ffmpeg", kennzahl="exit_code", wert=code, dauer_ms=int((time.monotonic() - beginn) * 1000)
        )
        yield FfmpegStrom(fd)
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
        os.close(fd)


# Die Ausführung bietet ausschließlich den geprüften Strom, niemals eine Dateiausgabe.
fuehre_aus = ffmpeg_strom
