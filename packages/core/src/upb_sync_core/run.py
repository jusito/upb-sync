"""Areas of a run and exit code (spec.md §5.1, §6; plan A-2).

0 = all areas complete; 1 = error or an area incomplete;
2 = complete, but deletions deferred per H2/H3;
3 = login refused by the source or password expired (plan scheduler §5.2, D194), before 1 and 2;
4 = invalid call, missing secret or directories not prepared (addition, plan A-2);
128 + signal number = run stopped by SIGINT (130) or SIGTERM (143) (D72).
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from upb_sync_core.output.errors import ErrorCode

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_DEFERRED = 2
EXIT_REFUSED = 3
EXIT_USAGE = 4

# Container path before UPB Sync (D131). The images never create it; it only exists through an override with an old
# mount target, which would mount next to the new volumes. Tests point the constant into tmp_path.
OLD_MOUNT_PATH = Path("/srv/panda")  # rl8: old-mount-path


def old_mount_present() -> bool:
    """Checked by `upb-sync` and `encode-videos` after reading the arguments, before lock, log and requests."""
    return OLD_MOUNT_PATH.exists()


class RunAborted(BaseException):
    """SIGTERM or SIGINT in the sync (D72): unwinds through the existing cleanup paths, never caught as an error."""

    def __init__(self, signum: int):
        self.signum = signum
        super().__init__(signum)


class AreaStatus(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    DEFERRED = "deferred"


@dataclass(frozen=True)
class Area:
    name: str
    status: AreaStatus
    error: ErrorCode | None = None


def exit_code(areas: list[Area], *, error: bool = False, refused: bool = False) -> int:
    """Without a single area nothing counts as read: 1. A refused login: 3."""
    if refused:
        return EXIT_REFUSED
    if error or not areas or any(b.status is AreaStatus.INCOMPLETE for b in areas):
        return EXIT_ERROR
    if any(b.status is AreaStatus.DEFERRED for b in areas):
        return EXIT_DEFERRED
    return EXIT_OK
