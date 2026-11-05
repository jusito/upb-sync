"""Error catalog and code location."""

from upb_sync_core.output.errors import ErrorCode, location_of


def _raises():
    raise RuntimeError("beliebiger Text")


def test_catalog_contains_contract_codes():
    for code in (
        "credentials_missing",
        "not_implemented",
        "run_halted",
        "login_failed",
        "password_expired",
        "forum_preference",
        "secret_filtered",
        "secret_in_output",
        "redirect_destination_rejected",
        "redirect_limit",
    ):
        assert ErrorCode(code) == code


def test_location_is_module_and_function_the_last_site():
    try:
        _raises()
    except RuntimeError as exc:
        assert location_of(exc) == f"{__name__}:_raises"


def test_location_without_traceback():
    assert location_of(RuntimeError()) == "unknown:unknown"
