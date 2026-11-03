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

from panda_sync.output.errors import ErrorCode
from panda_sync.output.log import Log
from panda_sync.secret.register import SecretRegister

FFMPEG = "ffmpeg"
AUDIO = {"copy": ("copy",), "aac": ("aac", "-b:a", "128k")}
_PROTOCOL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
MAX_PATH_BYTES = 4096
# Nutzer, 2026-10-27: 720p als Zielgrenze, ohne Upscale; gerade Encodermaße.
SCALING = (
    "scale=w='trunc(min(min(iw,1280),min(ih,720)*dar)/2)*2':h='trunc(min(min(ih,720),min(iw,1280)/dar)/2)*2',setsar=1"
)


class SubprocessRejected(Exception):
    """Aufruf nicht erlaubt; kein fremder Text."""


class FfmpegError(Exception):
    def __init__(self, error: ErrorCode, *, signal: bool = False):
        self.error = error
        self.signal = signal  # durch ein fremdes Signal beendet, z. B. OOM (Plan Medien-zweistufig §6.3)
        super().__init__(error.value)


class YtDlpHandler(Protocol):
    def send(self, method: str, url: str, *, headers: dict, content: bytes | None): ...


@dataclass(frozen=True)
class FfmpegCall:
    input: str
    audio: str = "copy"
    audio_input: str | None = None


def _local_under_root(path, roots: tuple[Path, ...]) -> bool:
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("-") or _PROTOCOL.match(path):
        return False
    if len(path.encode("utf-8", "surrogatepass")) > MAX_PATH_BYTES or "%" in path:
        return False
    if any(unicodedata.category(z).startswith("C") for z in path):
        return False
    if any(part in ("", ".", "..") for part in path.split("/")[1:]):
        return False
    resolved = Path(path).resolve(strict=False)
    return any(resolved.is_relative_to(Path(w).resolve(strict=False)) for w in roots)


def _check(a: FfmpegCall, register: SecretRegister, roots: tuple[Path, ...]) -> None:
    if type(a) is not FfmpegCall or a.audio not in AUDIO or not roots:
        raise SubprocessRejected
    inputs = [a.input] + ([a.audio_input] if a.audio_input is not None else [])
    if any(not _local_under_root(p, roots) or register.contains(p) for p in inputs):
        raise SubprocessRejected
    if len({Path(p).resolve(strict=False) for p in inputs}) != len(inputs):
        raise SubprocessRejected


def command(a: FfmpegCall, fd: int) -> list[str]:
    arguments = [
        FFMPEG,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-protocol_whitelist",
        "file",
        "-i",
        a.input,
    ]
    if a.audio_input is not None:
        arguments += ["-protocol_whitelist", "file", "-i", a.audio_input]
    return arguments + [
        "-map",
        "0:v:0",
        "-map",
        "1:a:0" if a.audio_input else "0:a?",
        "-vf",
        SCALING,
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


def call(
    program: str,
    input: str,
    register: SecretRegister,
    roots: tuple[Path, ...],
    *,
    audio: str = "copy",
    audio_input: str | None = None,
) -> FfmpegCall:
    if program != FFMPEG:
        raise SubprocessRejected
    a = FfmpegCall(input, audio, audio_input)
    _check(a, register, roots)
    return a


class FfmpegStream:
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
def ffmpeg_stream(
    a: FfmpegCall,
    log: Log,
    register: SecretRegister,
    roots: tuple[Path, ...],
    *,
    timeout: float = 14400,
    max_bytes: int = 2048 * 1024 * 1024,
    progress=None,
):
    """`fortschritt` läuft je Poll eines noch lebenden Prozesses; eine Ausnahme darin beendet ihn (Kodierdienst)."""
    _check(a, register, roots)
    if timeout <= 0 or max_bytes <= 0:
        raise SubprocessRejected
    fd = os.memfd_create("panda-ffmpeg", os.MFD_CLOEXEC)
    proc = None
    begin = time.monotonic()
    try:
        _check(a, register, roots)  # unmittelbar vor dem Start auch beide Eingaben erneut prüfen
        proc = subprocess.Popen(
            command(a, fd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            pass_fds=(fd,),
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        while True:
            if os.fstat(fd).st_size > max_bytes:
                raise FfmpegError(ErrorCode.VIDEO_TOO_LARGE)
            rest = timeout - (time.monotonic() - begin)
            if rest <= 0:
                raise FfmpegError(ErrorCode.FFMPEG_TIMEOUT)
            try:
                code = proc.wait(timeout=min(0.5, rest))
                break
            except subprocess.TimeoutExpired:
                if progress is not None:
                    progress()
                continue
        # Ein schneller Prozess kann die Grenze zwischen zwei Polls überschreiten und Exit 0 liefern.
        if os.fstat(fd).st_size > max_bytes:
            raise FfmpegError(ErrorCode.VIDEO_TOO_LARGE)
        if code != 0:
            # ffmpeg fängt SIGTERM/SIGINT selbst ab und endet dann mit 255 statt per Signal; beides ist eine
            # Unterbrechung (Fall 2, D63), kein Kodierfehler der Eingabe.
            raise FfmpegError(ErrorCode.FFMPEG_ERROR, signal=code < 0 or code == 255)
        log.event(
            schritt="ffmpeg", kennzahl="exit_code", wert=code, dauer_ms=int((time.monotonic() - begin) * 1000)
        )
        yield FfmpegStream(fd)
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
        os.close(fd)


# Die Ausführung bietet ausschließlich den geprüften Strom, niemals eine Dateiausgabe.
execute = ffmpeg_stream
