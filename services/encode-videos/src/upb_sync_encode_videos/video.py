"""Reencoding: local source → own memfd → MP4 check; writing happens only afterwards (encoding service)."""

import os
from contextlib import contextmanager
from pathlib import Path

from upb_sync_encode_videos.mp4info import inspect
from upb_sync_core.net.subprocesses import call, ffmpeg_stream, FfmpegError
from upb_sync_core.output.errors import ErrorCode


@contextmanager
def encode_stream(quelle, root: Path, register, log, *, audio_input=None, audio=None, duration=None,
                  progress=None, preset="veryslow", threads="auto"):
    """Returns the MP4-checked output in the memfd; writes nothing. Inputs only below state/ or data/."""
    info = inspect(quelle)
    sound = inspect(audio_input) if audio_input is not None else info
    mode = audio or ("copy" if sound.aac else "aac")
    if mode == "copy" and not sound.aac:
        mode = "aac"
    duration = duration if duration is not None else info.duration
    timeout = 600 + duration if duration is not None else 14400
    try:
        max_bytes = int(os.environ.get("PANDA_VIDEO_MAX_MIB", "2048")) * 1024 * 1024
    except ValueError:
        raise FfmpegError(ErrorCode.VIDEO_TOO_LARGE) from None
    roots = (Path(root) / "state", Path(root) / "data")
    a = call(
        "ffmpeg",
        str(quelle),
        register,
        roots,
        audio=mode,
        audio_input=str(audio_input) if audio_input else None,
        preset=preset,
        threads=threads,
    )
    with ffmpeg_stream(
        a, log, register, roots, timeout=timeout, max_bytes=max_bytes, progress=progress
    ) as stream:
        output = inspect(stream)
        if not output.video or not output.faststart or (output.audio and not output.aac):
            raise FfmpegError(ErrorCode.FFMPEG_ERROR)
        yield stream
