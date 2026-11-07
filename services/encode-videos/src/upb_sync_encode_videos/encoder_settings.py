"""Encoder settings of the encoding service from `VIDEO_PRESET` and `VIDEO_THREADS` (D64).

Only the encoding service reads them; the sync never does (plan ops-diagnostics §3).
"""

from dataclasses import dataclass

from upb_sync_core import env_checks


@dataclass(frozen=True)
class EncoderSettings:
    preset: str = env_checks.DEFAULTS["VIDEO_PRESET"]
    threads: str = env_checks.DEFAULTS["VIDEO_THREADS"]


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
    defaults = env_checks.DEFAULTS  # empty stays equivalent to the default (plan operator-config §4)
    return EncoderSettings(environ.get("VIDEO_PRESET") or defaults["VIDEO_PRESET"],
                           environ.get("VIDEO_THREADS") or defaults["VIDEO_THREADS"])
