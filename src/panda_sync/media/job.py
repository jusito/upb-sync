"""Öffentliche Übergabe von B an die Medienverarbeitung (D50)."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from panda_sync.output.errors import ErrorCode


class Kind(StrEnum):
    FILE = "datei"
    VIDEO = "video"
    VIMP = "vimp"
    YOUTUBE = "youtube"


@dataclass(frozen=True)
class MediaLink:
    kind: Kind
    url: str
    kurs: int
    dir: Path
    cmid: int | None = None


@dataclass(frozen=True)
class MediaResult:
    complete: bool
    dateien: frozenset[Path]  # von diesem Lauf bestätigt
    error: tuple[ErrorCode, ...]
    pending: frozenset[Path] = frozenset()  # Ziele und Kopien mit offenem Kodierauftrag (Plan Medien-zweistufig §7.2)
