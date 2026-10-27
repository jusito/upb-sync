"""Exit-Codes nach spec.md §6 und Plan A-2."""

import pytest

from panda_sync.lauf import EXIT_AUFRUF, Bereich, Zustand, exit_code

V, U, Z = Zustand.VOLLSTAENDIG, Zustand.UNVOLLSTAENDIG, Zustand.ZURUECKGESTELLT


@pytest.mark.parametrize(
    "zustaende, fehler, erwartet",
    [
        ([V, V], False, 0),
        ([V, U], False, 1),
        ([V, Z], False, 2),
        ([Z, U], False, 1),
        ([V], True, 1),
        ([], False, 1),
    ],
)
def test_exit_mapping(zustaende, fehler, erwartet):
    bereiche = [Bereich(f"b{i}", z) for i, z in enumerate(zustaende)]
    assert exit_code(bereiche, fehler=fehler) == erwartet


def test_aufruffehler_ist_4():
    assert EXIT_AUFRUF == 4
