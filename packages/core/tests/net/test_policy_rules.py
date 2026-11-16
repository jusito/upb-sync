"""policy check against all cases from plan §4; docs reconciliation; meta test."""

import re
from collections import defaultdict

import pytest

from helpers.policy_cases import CASES, BLOCKED_IDS, build_request, context_for
from helpers.paths import ROOT
from upb_sync_core.net import policy
from upb_sync_core.net.rules import NO_ORIGIN_RULES, RULES

POLICY_MD = ROOT / "docs" / "request-policy.md"


@pytest.mark.parametrize("case", CASES, ids=str)
def test_case(case):
    context = context_for(case)
    result = policy.check(
        build_request(case), context, course=case.course, provenance=case.provenance, input_url=case.url,
        review=case.review,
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
    assert len(ids_docs) == 36  # C10, C11: plan paul-modules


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

    from upb_sync_core.output.errors import ErrorCode
    from upb_sync_core.net.context import Context

    def stream():
        yield b"username=x"

    request = httpx.Request("POST", "https://panda.uni-paderborn.de/login/index.php", content=stream())
    result = policy.check(request, Context())
    assert isinstance(result, policy.Rejected)
    assert result.error == ErrorCode.BODY_INVALID


def test_review_files_are_allowed_only_by_the_review_line():
    """UD1: every allowed review file comes from the P7 line with origin P12 (its own evidence), never the general one."""
    cases = [c for c in CASES if c.allowed and c.review is not None]
    assert len(cases) >= 17
    for case in cases:
        result = policy.check(build_request(case), context_for(case), course=case.course, input_url=case.url,
                              review=case.review)
        assert result.rule.evidence == "request-policy.md §2.1 P7 (Herkunft P12, D156)", case.name
    p7 = [r for r in RULES if r.id == "P7"]
    assert len(p7) == 2 and NO_ORIGIN_RULES == {"P12"}


@pytest.mark.parametrize("path,allowed", [
    ("/pluginfile.php/57/mod_url/intro/0/a.png", True),
    ("/pluginfile.php/57/mod_vimp/intro/0/a.png", True),
    ("/pluginfile.php/57/mod_book/chapter/12/a.png", True),
    ("/pluginfile.php/57/mod_book/intro/0/a.png", True),
    ("/pluginfile.php/57/mod_resource/content/0/a.pdf", True),
    ("/pluginfile.php/57/assignsubmission_file/submission_files/9/a.pdf", True),
    ("/pluginfile.php/57/mod_book/content/0/a.png", False),
    ("/pluginfile.php/57/user/icon/boost/f1", False),
    ("/pluginfile.php/57/contentbank/public/0/a.h5p", False),
    ("/pluginfile.php/57/block_html/content/a.png", False),
    ("/pluginfile.php/57/mod_glossary/entry/3/a.png", False),
    ("/pluginfile.php/57/mod_glossary", False),
    ("/pluginfile.php/57/mod_h5pactivity/intro/0/a.png", True),
    ("/pluginfile.php/57/mod_h5pactivity/package/0/a.h5p", False),
    ("/pluginfile.php/57/mod_1x/intro/0/a.png", False),
    ("/mod/page/view.php", False),
])
def test_p7_component_allowed_mc26(path, allowed):
    """Plan moodle-coverage §6.4 (D238): the same data as the first P7 line."""
    from upb_sync_core.net.rules import p7_component_allowed

    assert p7_component_allowed(path) is allowed


def test_new_lines_keep_the_ids_mc30():
    """Plan moodle-coverage §1: P4 and P5 get a second line each; no new rule ID, V1 names its origins without P12."""
    from upb_sync_core.net.rules import FromOrigin

    paths = {r.path for r in RULES if r.id == "P4"}
    assert paths == {"/course/view.php", "/course/section.php"}
    assert all(r.redirect_final for r in RULES if r.id == "P4")
    assert "/mod/book/tool/print/index.php" in {r.path for r in RULES if r.id == "P5"}
    (v1,) = [r for r in RULES if r.id == "V1"]
    origin = next(c for c in v1.conditions if isinstance(c, FromOrigin))
    assert origin.rules == {"P4", "P5", "P11"} and "P12" not in origin.rules
