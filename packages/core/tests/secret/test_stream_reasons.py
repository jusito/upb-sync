"""Fixed stream diagnoses distinguish pattern match, encoding boundary and both."""

import pytest

from upb_sync_core.secret.register import MAX_PENDING, SecretInStream, SecretRegister


SECRET = b"synthetic-stream-reason-secret"
BOUNDARY = b"&#x" + b"0" * (MAX_PENDING - 3)


def _register():
    register = SecretRegister()
    register.remember(SECRET)
    return register


@pytest.mark.parametrize(("payload", "comparison", "pattern"), [
    (SECRET, "variant_finding", True),
    (BOUNDARY + b"0", "open_encoding_boundary", False),
    (SECRET + b" " + BOUNDARY + b"0", "variant_finding_and_encoding_boundary", True),
], ids=["muster", "grenze", "beide"])
def test_different_payloads_distinguish_all_reasons(payload, comparison, pattern):
    register = _register()
    assert register.contains(payload) is pattern
    assert register.stream_checker().check(payload) is True
    with pytest.raises(SecretInStream) as info:
        register.stream_checker().release(payload)
    assert info.value.comparison == comparison
    assert info.value.args == ()
    assert SECRET.decode() not in repr(info.value)


def test_exact_boundary_is_unchanged_released():
    register = _register()
    assert not register.contains(BOUNDARY)
    checker = register.stream_checker()
    assert checker.release(BOUNDARY) == b""
    assert checker.finalize() == BOUNDARY


def test_encoding_boundary_over_chunks_without_pattern_match():
    register = _register()
    assert not register.contains(BOUNDARY + b"0")
    checker = register.stream_checker()
    assert checker.release(BOUNDARY) == b""
    with pytest.raises(SecretInStream) as info:
        checker.release(b"0")
    assert info.value.comparison == "open_encoding_boundary"


def test_empty_register_blocks_also_over_limit_not():
    checker = SecretRegister().stream_checker()
    payload = SECRET + b" " + BOUNDARY + b"0"
    assert checker.check(payload) is False
    assert checker.finish() is False
    assert checker.release(payload) + checker.finalize() == payload


def test_completion_keeps_boolean_api_and_reports_variant_finding():
    register = _register()
    payload = b"".join(b"&#%d;" % z for z in SECRET)[:-1]
    checker = register.stream_checker()
    assert checker.check(payload) is False
    assert checker.finish() is True
    checker = register.stream_checker()
    checker.release(payload)
    with pytest.raises(SecretInStream) as info:
        checker.finalize()
    assert info.value.comparison == "variant_finding"
    assert info.value.args == ()


@pytest.mark.parametrize("comparison", [None, "synthetic-private-diagnostic-text"])
def test_legacy_and_unknown_diagnosis_carry_no_free_text(comparison):
    exc = SecretInStream() if comparison is None else SecretInStream(comparison=comparison)
    assert exc.comparison is None
    assert exc.args == ()
    assert "synthetic-private" not in repr(exc)
