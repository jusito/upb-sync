"""Öffentliche Übergabe von B an die Medienverarbeitung (D50)."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from panda_sync.ausgabe.fehler import Fehler


class Art(StrEnum):
    DATEI = "datei"
    VIDEO = "video"
    VIMP = "vimp"
    YOUTUBE = "youtube"


@dataclass(frozen=True)
class MedienLink:
    art: Art
    url: str
    kurs: int
    ordner: Path
    cmid: int | None = None


@dataclass(frozen=True)
class MedienErgebnis:
    vollstaendig: bool
    dateien: frozenset[Path]  # von diesem Lauf bestätigt
    fehler: tuple[Fehler, ...]
    ausstehend: frozenset[Path] = frozenset()  # Ziele und Kopien mit offenem Kodierauftrag (Plan Medien-zweistufig §7.2)
