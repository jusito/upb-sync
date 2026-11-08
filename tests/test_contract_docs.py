"""EC4: spec §7.3 names the same allowlist, levels, error codes and report keys as the code."""

import re
from pathlib import Path

from output.test_pilot_report import full_evidence
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import _SEVERITIES, CHECKER
from upb_sync_core.output.pilot_report import evaluate

SPEC = (Path(__file__).resolve().parents[1] / "docs/spec.md").read_text(encoding="utf-8")
SECTION = SPEC.split("### 7.3 ", 1)[1].split("\n## ", 1)[0]
SPAN = re.compile(r"`([^`]+)`")


def _block(start, end):
    return SECTION.split(start, 1)[1].split(end, 1)[0]


def test_allowlist_matches_the_checker():
    rows = [line for line in _block("**Positivliste**", "**Stufen:**").splitlines() if line.startswith("| `")]
    assert [SPAN.search(row).group(1) for row in rows] == ["time", "run", *CHECKER]


def test_levels_match():
    line = _block("**Stufen:**", "\n")
    assert set(SPAN.findall(line)) == set(_SEVERITIES)


def test_error_catalog_matches_every_code_once():
    block = _block("**Fehlerkatalog**", "**F-Bericht**")
    codes = [c for line in block.splitlines() if line.startswith("| ") and "`" in line
             for c in SPAN.findall(line.split("|")[2])]
    assert len(codes) == len(set(codes))
    assert set(codes) == {c.value for c in ErrorCode}
    assert f"({len(codes)} Codes)" in block


def _keys(node):
    if isinstance(node, dict):  # `requests` maps rule IDs to counts: data, not keys
        return set(node) | {k for name, v in node.items() if name != "requests" for k in _keys(v)}
    if isinstance(node, list):
        return {k for v in node for k in _keys(v)}
    return set()


def test_report_keys_match_evaluate(tmp_path):
    report = evaluate(full_evidence(tmp_path), source="panda", course=980011)
    assert report["complete"] is True
    spans = set(SPAN.findall(_block("**F-Bericht**", "\n\n")))
    values = {"upb-sync-live-check", "not_measured", '{"complete": false, "errors": [...]}'}
    optional = {"error"}  # areas[].error only for incomplete areas
    assert spans - values == _keys(report) | optional


def test_old_mount_path_in_the_catalog_group_run_and_call_rl13():
    """Plan repo-layout §9.3 (RL13): the new code sits in the group „Lauf und Aufruf“."""
    (row,) = [line for line in SPEC.splitlines() if line.startswith("| Lauf und Aufruf |")]
    assert "`old_mount_path`" in row


def test_calendar_metrics_of_the_addendum_match_the_service_cc13():
    """CC13 (plan calendar-confirmation §7): the addendum names every metric the calendar service may log beyond
    calendar-sync, and only these."""
    from upb_sync_calendar_sync import service

    addendum = SECTION.split("(D321, D327", 1)[1].split("**F-Bericht**", 1)[0]
    named = set(SPAN.findall(addendum.split("`metric` ∈", 1)[1].split("(`deletions_deferred` entfällt)", 1)[0]))
    before = {"items_created", "items_updated", "items_deleted", "items_skipped", "items_failed"}
    assert named == set(service.LOGGED) - before
