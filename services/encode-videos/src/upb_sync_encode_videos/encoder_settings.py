"""Encoder settings of the encoding service from `VIDEO_PRESET` and `VIDEO_THREADS` (D64).

Only the encoding service reads them; the sync never does (plan ops-diagnostics §3).
"""

from dataclasses import dataclass

from upb_sync_core import env_checks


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
    for name in ("VIDEO_PRESET", "VIDEO_THREADS"):  # the checks of validate-env (plan calendar-sync §3b)
        if env_checks.failures(environ, (name,)):
            raise InvalidSetting(name.lower())
    default = EncoderSettings()
    return EncoderSettings(environ.get("VIDEO_PRESET") or default.preset, environ.get("VIDEO_THREADS") or default.threads)
