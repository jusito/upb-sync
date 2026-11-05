"""Encoder settings of the encoding service from `VIDEO_PRESET` and `VIDEO_THREADS` (D64).

Only the encoding service reads them; the sync never does (plan ops-diagnostics §3).
"""

from dataclasses import dataclass

PRESETS = ("veryslow", "medium")
THREADS = ("auto", "1")


@dataclass(frozen=True)
class EncoderSettings:
    preset: str = "veryslow"
    threads: str = "auto"


class InvalidSetting(Exception):
    """Carries only the log name of the setting, never its value."""

    def __init__(self, name: str):
        self.name = name
        super().__init__(name)


def read(environ) -> EncoderSettings:
    """Exact lowercase values; missing or empty gives the default."""
    default = EncoderSettings()
    preset = environ.get("VIDEO_PRESET") or default.preset
    threads = environ.get("VIDEO_THREADS") or default.threads
    if preset not in PRESETS:
        raise InvalidSetting("video_preset")
    if threads not in THREADS:
        raise InvalidSetting("video_threads")
    return EncoderSettings(preset, threads)
