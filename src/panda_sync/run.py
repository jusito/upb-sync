"""Areas of a run and exit code (spec.md §5.1, §6; plan A-2).

0 = all areas complete; 1 = error or an area incomplete;
2 = complete, but deletions deferred per H2/H3;
4 = invalid call, missing secret or directories not prepared (addition, plan A-2).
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
    """Without a single area nothing counts as read: 1."""
    if error or not areas or any(b.status is AreaStatus.INCOMPLETE for b in areas):
        return EXIT_ERROR
    if any(b.status is AreaStatus.DEFERRED for b in areas):
        return EXIT_DEFERRED
    return EXIT_OK
