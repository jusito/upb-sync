"""Exit codes per spec.md §6 and plan A-2."""

import pytest

from upb_sync_core.run import EXIT_USAGE, Area, AreaStatus, exit_code

V, U, Z = AreaStatus.COMPLETE, AreaStatus.INCOMPLETE, AreaStatus.DEFERRED


@pytest.mark.parametrize(
    "statuses, error, expected",
    [
        ([V, V], False, 0),
        ([V, U], False, 1),
        ([V, Z], False, 2),
        ([Z, U], False, 1),
        ([V], True, 1),
        ([], False, 1),
    ],
)
def test_exit_mapping(statuses, error, expected):
    areas = [Area(f"b{i}", z) for i, z in enumerate(statuses)]
    assert exit_code(areas, error=error) == expected


def test_call_error_is_4():
    assert EXIT_USAGE == 4


def test_refused_is_3_before_1_and_2_sch12():
    """Plan scheduler §5.2 (D194): a refused login ends with 3, before an incomplete or deferred area."""
    from upb_sync_core.run import EXIT_REFUSED
    assert EXIT_REFUSED == 3
    for statuses in ([V], [V, U], [V, Z], []):
        areas = [Area(f"b{i}", z) for i, z in enumerate(statuses)]
        assert exit_code(areas, error=True, refused=True) == 3
    assert exit_code([Area("b", V)], refused=False) == 0
