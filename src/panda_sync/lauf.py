"""Bereiche eines Laufs und Exit-Code (spec.md §5.1, §6; Plan A-2).

0 = alle Bereiche vollständig; 1 = Fehler oder ein Bereich unvollständig;
2 = vollständig, aber Löschungen nach H2/H3 zurückgestellt;
4 = ungültiger Aufruf, fehlendes Secret oder Verzeichnisse nicht vorbereitet (Ergänzung, Plan A-2).
"""

from dataclasses import dataclass
from enum import StrEnum

from panda_sync.ausgabe.fehler import Fehler

EXIT_OK = 0
EXIT_FEHLER = 1
EXIT_ZURUECKGESTELLT = 2
EXIT_AUFRUF = 4


class Zustand(StrEnum):
    VOLLSTAENDIG = "vollstaendig"
    UNVOLLSTAENDIG = "unvollstaendig"
    ZURUECKGESTELLT = "zurueckgestellt"


@dataclass(frozen=True)
class Bereich:
    name: str
    zustand: Zustand
    fehler: Fehler | None = None


def exit_code(bereiche: list[Bereich], *, fehler: bool = False) -> int:
    """Ohne einen einzigen Bereich gilt nichts als gelesen: 1."""
    if fehler or not bereiche or any(b.zustand is Zustand.UNVOLLSTAENDIG for b in bereiche):
        return EXIT_FEHLER
    if any(b.zustand is Zustand.ZURUECKGESTELLT for b in bereiche):
        return EXIT_ZURUECKGESTELLT
    return EXIT_OK
