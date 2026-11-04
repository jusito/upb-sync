"""policy check against all cases from plan §4; docs reconciliation; meta test."""

import re
from collections import defaultdict
from pathlib import Path

import pytest

from helpers.policy_cases import CASES, BLOCKED_IDS, build_request, context_for
from panda_sync.net import policy
from panda_sync.net.rules import RULES

POLICY_MD = Path(__file__).resolve().parents[2] / "docs" / "request-policy.md"


@pytest.mark.parametrize("case", CASES, ids=str)
def test_case(case):
    context = context_for(case)
    result = policy.check(
        build_request(case), context, kurs=case.kurs, provenance=case.provenance, input_url=case.url
    )
    if case.allowed:
        assert isinstance(result, policy.Allowed), result
        assert result.rule.id == case.rule
    else:
        assert isinstance(result, policy.Rejected), result
        assert result.error == case.error
        assert result.rule == case.rule


def test_docs_reconciliation_ids():
    text = POLICY_MD.read_text(encoding="utf-8")
    ids_docs = set(re.findall(r"^\| ([PVACWY]\d+) \|", text, flags=re.MULTILINE))
    ids_code = {r.id for r in RULES}
    assert ids_docs == ids_code
    assert len(ids_docs) == 32


def test_meta_each_id_allowed_and_rejected():
    allowed, rejected = defaultdict(int), defaultdict(int)
    for case in CASES:
        if case.rule:
            (allowed if case.allowed else rejected)[case.rule] += 1
    for rule_id in {r.id for r in RULES}:
        assert rejected[rule_id] > 0, f"kein Abgelehnt-Fall für {rule_id}"
        if rule_id in BLOCKED_IDS:
            assert allowed[rule_id] == 0
        else:
            assert allowed[rule_id] > 0, f"kein Erlaubt-Fall für {rule_id}"


def test_checked_request_only_from_policy():
    with pytest.raises(TypeError):
        policy.CheckedRequest(object(), object())


def test_rule_has_evidence():
    for rule in RULES:
        assert rule.evidence.startswith("request-policy.md §"), rule.id


def test_streaming_body_is_rejected():
    import httpx

    from panda_sync.output.errors import ErrorCode
    from panda_sync.net.context import Context

    def stream():
        yield b"username=x"

    request = httpx.Request("POST", "https://panda.uni-paderborn.de/login/index.php", content=stream())
    result = policy.check(request, Context())
    assert isinstance(result, policy.Rejected)
    assert result.error == ErrorCode.BODY_INVALID
