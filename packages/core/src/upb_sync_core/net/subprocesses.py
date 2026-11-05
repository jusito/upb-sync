"""The only process path: fixed ffmpeg arguments, checked local inputs, own memfd."""

import os
import re
import subprocess
import time
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister

FFMPEG = "ffmpeg"
AUDIO = {"copy": ("copy",), "aac": ("aac", "-b:a", "128k")}
PRESETS = ("veryslow", "medium")  # D64: VIDEO_PRESET
THREADS = ("auto", "1")  # D64: VIDEO_THREADS
_PROTOCOL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
MAX_PATH_BYTES = 4096
# User, 2026-10-27: 720p as the target limit, no upscaling; even encoder dimensions.
SCALING = (
    "scale=w='trunc(min(min(iw,1280),min(ih,720)*dar)/2)*2':h='trunc(min(min(ih,720),min(iw,1280)/dar)/2)*2',setsar=1"
)


class SubprocessRejected(Exception):
    """Call not allowed; no foreign text."""


class FfmpegError(Exception):
    def __init__(self, error: ErrorCode, *, signal: bool = False):
        self.error = error
        self.signal = signal  # terminated by a foreign signal, e.g. OOM (plan Medien-zweistufig §6.3)
        super().__init__(error.value)


class YtDlpHandler(Protocol):
    def send(self, method: str, url: str, *, headers: dict, content: bytes | None): ...


@dataclass(frozen=True)
class FfmpegCall:
    input: str
    audio: str = "copy"
    audio_input: str | None = None
    preset: str = "veryslow"
    threads: str = "auto"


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
    if (type(a) is not FfmpegCall or a.audio not in AUDIO or not roots
            or not isinstance(a.preset, str) or a.preset not in PRESETS
            or not isinstance(a.threads, str) or a.threads not in THREADS):
        raise SubprocessRejected
    inputs = [a.input] + ([a.audio_input] if a.audio_input is not None else [])
    if any(not _local_under_root(p, roots) or register.contains(p) for p in inputs):
        raise SubprocessRejected
    if len({Path(p).resolve(strict=False) for p in inputs}) != len(inputs):
        raise SubprocessRejected


def command(a: FfmpegCall, fd: int) -> list[str]:
    # One thread (D64): filter graph, every decoder and the encoder; `auto` keeps the list of before.
    one = ["-threads", "1"] if a.threads == "1" else []
    arguments = [
        FFMPEG,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        *(["-filter_threads", "1"] if one else []),
        *one,
        "-protocol_whitelist",
        "file",
        "-i",
        a.input,
    ]
    if a.audio_input is not None:
        arguments += [*one, "-protocol_whitelist", "file", "-i", a.audio_input]
    return arguments + [
        "-map",
        "0:v:0",
        "-map",
        "1:a:0" if a.audio_input else "0:a?",
        "-vf",
        SCALING,
        "-c:v",
        "libx264",
        *one,
        "-crf",
        "27",
        "-preset",
        a.preset,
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
    preset: str = "veryslow",
    threads: str = "auto",
) -> FfmpegCall:
    if program != FFMPEG:
        raise SubprocessRejected
    a = FfmpegCall(input, audio, audio_input, preset, threads)
    _check(a, register, roots)
    return a


class FfmpegStream:
    """Seekable, read-only access for the MP4 check and the subsequent write."""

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
    """`progress` runs on each poll of a still living process; an exception in it ends the process (encoding service)."""
    _check(a, register, roots)
    if timeout <= 0 or max_bytes <= 0:
        raise SubprocessRejected
    fd = os.memfd_create("upb-sync-ffmpeg", os.MFD_CLOEXEC)
    proc = None
    begin = time.monotonic()
    try:
        _check(a, register, roots)  # re-check both inputs immediately before the start as well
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
        # A fast process can cross the limit between two polls and still exit with 0.
        if os.fstat(fd).st_size > max_bytes:
            raise FfmpegError(ErrorCode.VIDEO_TOO_LARGE)
        if code != 0:
            # ffmpeg catches SIGTERM/SIGINT itself and then exits with 255 instead of by signal; both are an
            # interruption (case 2, D63), not an encoding error of the input.
            raise FfmpegError(ErrorCode.FFMPEG_ERROR, signal=code < 0 or code == 255)
        log.event(
            step="ffmpeg", metric="exit_code", value=code, duration_ms=int((time.monotonic() - begin) * 1000)
        )
        yield FfmpegStream(fd)
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
        os.close(fd)


# The execution only offers the checked stream, never a file output.
execute = ffmpeg_stream
