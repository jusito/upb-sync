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


def test_location_of_a_function_outside_the_own_source_is_fixed():
    """A test module is not in KNOWN_LOCATIONS (plan operator-config §6.3): only the fixed form leaves."""
    try:
        _raises()
    except RuntimeError as exc:
        assert location_of(exc) == "other:exception"


def test_location_without_traceback():
    assert location_of(RuntimeError()) == "other:exception"


# OC15 part (plan operator-config §6.3; D176, OC-R4): fixed locations from allowlists only.

import random  # noqa: E402
import string  # noqa: E402
import sys  # noqa: E402
import types  # noqa: E402

import pytest  # noqa: E402

from upb_sync_core.output import errors  # noqa: E402
from upb_sync_core.output.locations import KNOWN_LOCATIONS  # noqa: E402

SECRET = "SYNTHETIC_LOGGER_SECRET"


@pytest.mark.parametrize("name, expected", [
    ("httpx", "httpx:log"), (f"httpx.{SECRET}", "httpx:log"), (SECRET, "other:log"), ("root", "root:log"),
    ("upb_sync_core.net.client", "upb_sync_core:log"), ("upb_sync_x.y", "other:log"), ("upb_syncx", "other:log"),
    ("", "other:log"), ("yt_dlp", "yt_dlp:log"), ("asyncio", "asyncio:log"),
])
def test_logger_location(name, expected):
    assert errors.logger_location(name) == expected


def test_warning_location():
    assert errors.warning_location(UserWarning) == "builtins:UserWarning"
    assert errors.warning_location(ResourceWarning) == "builtins:ResourceWarning"
    forged = type(SECRET, (UserWarning,), {"__module__": "builtins"})
    assert errors.warning_location(forged) == "other:warning"
    named = type("UserWarning", (UserWarning,), {"__module__": f"{SECRET}.mod"})
    assert errors.warning_location(named) == "other:warning"
    assert errors.warning_location("not a class") == "other:warning"


def _raise_in(globals_):
    exec("def SYNTHETIC_EXCEPTION_SECRET():\n    raise ValueError()\n", globals_)
    try:
        globals_["SYNTHETIC_EXCEPTION_SECRET"]()
    except ValueError as exc:
        return exc


def test_forged_module_name_round_3():
    exc = _raise_in({"__name__": "upb_sync_core.output.log"})
    assert errors.channel_location(exc) == errors.location_of(exc) == "upb_sync_core:exception"
    exc = _raise_in({"__name__": f"{SECRET}.x"})
    assert errors.channel_location(exc) == errors.location_of(exc) == "other:exception"
    exc = _raise_in({"__name__": 7})
    assert errors.location_of(exc) == "other:exception"


@pytest.mark.parametrize("name", ["upb_sync_core.SYNTHETIC_MODULE_SECRET", "upb_sync_core.env_checks"])
def test_injected_module_round_4(monkeypatch, name):
    module = types.ModuleType(name)
    monkeypatch.setitem(sys.modules, name, module)
    exec("def fail():\n    raise ValueError()\n", vars(module))
    try:
        module.fail()
    except ValueError as exc:
        assert errors.channel_location(exc) == errors.location_of(exc) == "upb_sync_core:exception"


def test_real_exception_in_a_listed_function():
    from upb_sync_core.env_checks import parse_dav_server
    with pytest.raises(ValueError) as caught:
        parse_dav_server("x")
    assert errors.location_of(caught.value) == "upb_sync_core.env_checks:parse_dav_server"
    assert errors.location_of(caught.value) in KNOWN_LOCATIONS
    assert errors.channel_location(caught.value) == "upb_sync_core:exception"


def test_every_output_is_known_or_fixed_property():
    rng = random.Random(4711)
    roots = ["upb_sync", "upb_sync_core", "httpx", "upb_sync_x", "x", "", "upb_sync_core.output.log"]
    for _ in range(300):
        name = rng.choice(roots) + rng.choice(["", "."]) + "".join(rng.choices(string.ascii_letters + "._", k=6))
        function = "".join(rng.choices(string.ascii_letters, k=8))
        exc = _raise_in({"__name__": name}) if function else None
        location = errors.location_of(exc)
        segment, _, kind = location.partition(":")
        assert location in KNOWN_LOCATIONS or location == "other:exception" or (segment in errors.KNOWN_LOGGERS and (
            kind == "exception" or kind in errors._NAMED_EXCEPTIONS.values())), (name, location)  # D411
        assert "SYNTHETIC_EXCEPTION_SECRET" not in location


# Plan field-fixes-2 §1 (D411): a location in third-party code names the exception class from a fixed list

def test_third_party_location_names_a_listed_exception_class():
    import httpx
    with pytest.raises(UnicodeEncodeError) as caught:
        httpx.Headers([("Content-Disposition", "inline; filename=\"Übung.pdf\"")])
    assert errors.location_of(caught.value) == errors.channel_location(caught.value) == "httpx:UnicodeEncodeError"
    with pytest.raises(httpx.DecodingError) as caught:
        httpx.Response(200, headers={"Content-Encoding": "gzip"}, content=b"no gzip").read()
    assert errors.location_of(caught.value) == "httpx:DecodingError"


def test_unlisted_or_derived_class_and_own_code_stay_fixed():
    class SYNTHETIC_EXCEPTION_SECRET(ValueError):
        pass
    exec("def fail(t):\n    raise t()\n", scope := {"__name__": "httpx._models"})
    for kind, expected in ((SYNTHETIC_EXCEPTION_SECRET, "httpx:exception"), (KeyError, "httpx:KeyError")):
        with pytest.raises(kind) as caught:
            scope["fail"](kind)
        assert errors.channel_location(caught.value) == expected
    exc = _raise_in({"__name__": "upb_sync_core.output.log"})
    assert errors.channel_location(exc) == "upb_sync_core:exception"  # own code: a pair or the fixed form
