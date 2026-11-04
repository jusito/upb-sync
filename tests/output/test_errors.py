"""Error catalog and code location."""

from panda_sync.output.errors import ErrorCode, location_of


def _raises():
    raise RuntimeError("beliebiger Text")


def test_catalog_contains_contract_codes():
    for code in (
        "zugang_fehlt",
        "nicht_umgesetzt",
        "lauf_abgebrochen",
        "login_fehlgeschlagen",
        "passwort_abgelaufen",
        "forum_praeferenz",
        "secret_gefiltert",
        "secret_in_ausgabe",
        "redirect_ziel_abgelehnt",
        "redirect_limit",
    ):
        assert ErrorCode(code) == code


def test_location_is_module_and_function_the_last_site():
    try:
        _raises()
    except RuntimeError as exc:
        assert location_of(exc) == f"{__name__}:_raises"


def test_location_without_traceback():
    assert location_of(RuntimeError()) == "unbekannt:unbekannt"
