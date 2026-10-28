"""Priorität nach Spec §5.4; der einzige datumsgestützte Semesterrechner ist AP C."""

import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from panda_sync.termine.semester import semester_von


def zuordnung(kurs, override=None, *, grenzen=()):
    if override and override.get("semester"):
        return override["semester"]
    match = re.search(r"\.WS(\d{2})(\d{2})(?:\b|$)", kurs.shortname)
    if match and int(match[2]) == (int(match[1])+1) % 100:
        return f"WS20{match[1]}-{match[2]}"
    if kurs.startdate > 0:
        datum = datetime.fromtimestamp(kurs.startdate, UTC).astimezone(ZoneInfo("Europe/Berlin")).date()
        return semester_von(datum, grenzen)
    return "unzugeordnet"
