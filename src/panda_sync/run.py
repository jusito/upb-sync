"""Bereiche eines Laufs und Exit-Code (spec.md §5.1, §6; Plan A-2).

0 = alle Bereiche vollständig; 1 = Fehler oder ein Bereich unvollständig;
2 = vollständig, aber Löschungen nach H2/H3 zurückgestellt;
4 = ungültiger Aufruf, fehlendes Secret oder Verzeichnisse nicht vorbereitet (Ergänzung, Plan A-2).
"""

from dataclasses import dataclass
from enum import StrEnum

from panda_sync.output.errors import ErrorCode

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_DEFERRED = 2
EXIT_USAGE = 4


class AreaStatus(StrEnum):
    COMPLETE = "vollstaendig"
    INCOMPLETE = "unvollstaendig"
    DEFERRED = "zurueckgestellt"


@dataclass(frozen=True)
class Area:
    name: str
    status: AreaStatus
    error: ErrorCode | None = None


def exit_code(areas: list[Area], *, error: bool = False) -> int:
    """Ohne einen einzigen Bereich gilt nichts als gelesen: 1."""
    if error or not areas or any(b.status is AreaStatus.INCOMPLETE for b in areas):
        return EXIT_ERROR
    if any(b.status is AreaStatus.DEFERRED for b in areas):
        return EXIT_DEFERRED
    return EXIT_OK
