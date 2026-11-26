"""Public handover from B to media processing (D50)."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

from upb_sync_core.media.file_class import classify
from upb_sync_core.output.errors import ErrorCode


class Kind(StrEnum):
    FILE = "file"
    VIDEO = "video"
    VIMP = "vimp"
    YOUTUBE = "youtube"


@dataclass(frozen=True)
class MediaLink:
    kind: Kind
    url: str
    course: int
    dir: Path
    cmid: int | None = None
    owner: str | None = None  # name of the video file: activity, section title or announcement stem (§5.2)
    attempt: int | None = None  # a file of the quiz review of (cmid, attempt): P7 with origin P12 (D156)
    name: str | None = None  # file name in `dir` of a single-file activity (plan operator-config §5a.3, D217)
    source: str | None = None  # source ID of a ViMP video, `vimp/m<cmid>` or `vimp/k<16 hex>` (plan moodle-coverage §6.1)


def is_video(link: MediaLink) -> bool:
    """SYNC_VIDEOS (plan env-options §F, D590): by the kind of the link (video element, ViMP, YouTube) or the
    extension of a file (`mp4`, `m4v`, `mov`, `mkv`, `webm`, `avi`). A file whose type only the reply shows is not
    known before the download and loads as before."""
    return link.kind != Kind.FILE or classify(urlsplit(link.url).path) == "video"


@dataclass(frozen=True)
class MediaResult:
    complete: bool
    files: frozenset[Path]  # confirmed by this run
    error: tuple[ErrorCode, ...]
    pending: frozenset[Path] = frozenset()  # Targets and copies with an open encoding job (plan Medien-zweistufig §7.2)
