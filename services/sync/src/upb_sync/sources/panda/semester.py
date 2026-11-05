"""Priority per spec §5.4; the only date-based semester calculator is AP C."""

import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from upb_sync_core.events.semester import semester_of


def attribution(course, override=None, *, boundaries=()):
    if override and override.get("semester"):
        return override["semester"]
    match = re.search(r"\.WS(\d{2})(\d{2})(?:\b|$)", course.shortname)
    if match and int(match[2]) == (int(match[1])+1) % 100:
        return f"WS20{match[1]}-{match[2]}"
    if course.startdate > 0:
        date_value = datetime.fromtimestamp(course.startdate, UTC).astimezone(ZoneInfo("Europe/Berlin")).date()
        return semester_of(date_value, boundaries)
    return "unzugeordnet"
