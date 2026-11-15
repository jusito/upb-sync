"""Value-free facts of the PAUL handover C1 → C2 (plan paul-c2-denied, D550)."""

import json

import pytest

from upb_sync_core.output import paul_chain
from upb_sync_core.output.paul_chain import ReplyFacts, chain, gap_class, http_class, set_cookie_facts, valid

NOW = 1_794_000_000.0  # 2026-11-08, fixed "now" for Expires


def _facts(set_cookies=(), stored=(), sent=(), http="http/1.1", stream=None):
    return ReplyFacts(set_cookies=tuple(set_cookies), stored=tuple(stored), sent=tuple(sent), http=http, stream=stream)


def test_observed_c1_line_paul_c2_denied():
    # pseudonymised capture paul_fresh_login_2026-11-10 #53: `cnsc=<hex>; HttpOnly; secure`
    assert set_cookie_facts(["cnsc=fake-hex-value; HttpOnly; secure"], now=NOW) == (
        {"name": "cnsc", "attributes": ["httponly", "secure"], "deletion": False},)


def test_observed_identity_server_lines_paul_c2_denied():
    lines = ["Antiforgery.Datenlotsen.IdentityServer_Xy7Qsecretsuffix=abcdefgh; path=/IdentityServer; secure; "
             "samesite=strict; httponly",
             "idsrv.session=0123456789abcdef; path=/IdentityServer; secure; samesite=none",
             "idsrv=abcdefghijkl; expires=Fri, 11 Dec 2026 02:23:46 GMT; max-age=2628288; path=/; secure; "
             "samesite=lax; httponly"]
    assert [(f["name"], f["attributes"], f["deletion"]) for f in set_cookie_facts(lines, now=NOW)] == [
        ("antiforgery", ["httponly", "path", "samesite", "secure"], False),
        ("idsrv.session", ["path", "samesite", "secure"], False),
        ("idsrv", ["expires", "httponly", "max-age", "path", "samesite", "secure"], False)]


@pytest.mark.parametrize("line,deletion", [
    ("cnsc=; path=/", True),
    ("cnsc=  ; path=/", True),
    ("cnsc=fake-val; Max-Age=0", True),
    ("cnsc=fake-val; max-age=-5", True),
    ("cnsc=fake-val; expires=Thu, 01-Jan-1970 00:00:01 GMT", True),
    ("cnsc=fake-val; Expires=Thu, 01 Jan 1970 00:00:01 GMT; Path=/scripts", True),
    ("cnsc=fake-val; expires=Fri, 11 Dec 2026 02:23:46 GMT", False),
    ("cnsc=fake-val; max-age=100; expires=Thu, 01 Jan 1970 00:00:01 GMT", False),  # Max-Age wins (RFC 6265 §5.3)
    ("cnsc=fake-val; max-age=x", False),
    ("cnsc=fake-val; expires=never", False),
    ("cnsc=fake-val", False),
])
def test_deletion(line, deletion):
    (fact,) = set_cookie_facts([line], now=NOW)
    assert fact["deletion"] is deletion


@pytest.mark.parametrize("line,name", [
    ("cnsc=a", "cnsc"), ("CNSC=a", "other"), ("idsrv=a", "idsrv"), ("idsrv.session=a", "idsrv.session"),
    ("Antiforgery.Datenlotsen.IdentityServer_abc=a", "antiforgery"), ("Antiforgery=a", "antiforgery"),
    ("MoodleSessionupblms=a", "other"), ("=a", "other"), ("noequals", "other"), ("", "other"),
    (" cnsc =a", "cnsc"),
])
def test_names_from_the_list(line, name):
    (fact,) = set_cookie_facts([line], now=NOW)
    assert fact["name"] == name


def test_attribute_names_from_the_list():
    (fact,) = set_cookie_facts(["cnsc=a; Domain=.uni-paderborn.de; Partitioned; Priority=High; SameSite=None; "
                                "SECURE; ; Path"], now=NOW)
    assert fact["attributes"] == ["domain", "other", "path", "samesite", "secure"]


@pytest.mark.parametrize("version,klass", [
    (b"HTTP/1.1", "http/1.1"), (b"HTTP/1.0", "http/1.0"), (b"HTTP/2", "http/2"), ("HTTP/2", "http/2"),
    (b"HTTP/3", "http/3"), (b"HTTP/9", "other"), (b"\xff", "other"), (None, "none"), (42, "other")])
def test_http_class(version, klass):
    assert http_class(version) == klass


@pytest.mark.parametrize("seconds,klass", [
    (0.0, "below_10ms"), (0.0099, "below_10ms"), (0.01, "below_100ms"), (0.099, "below_100ms"),
    (0.1, "below_500ms"), (0.5, "below_1s"), (0.999, "below_1s"), (1.0, "below_2s"), (1.9, "below_2s"),
    (2.0, "below_5s"), (5.0, "larger"), (3600.0, "larger"), (-0.1, "below_10ms")])
def test_gap_class(seconds, klass):
    assert gap_class(seconds) == klass


def test_chain_as_in_the_browser_paul_c2_denied():
    stream = object()
    c1 = _facts(set_cookie_facts(["cnsc=fake-val; HttpOnly; secure"], now=NOW), stored=["cnsc"], stream=stream)
    c2 = _facts(sent=["cnsc"], stream=stream, http="http/2")
    assert chain(c1, c2, gap=1.02) == {
        "c1_http": "http/1.1", "c2_http": "http/2", "c1_set_cookies": 1,
        "c1_cookies": [{"name": "cnsc", "attributes": ["httponly", "secure"], "deletion": False}],
        "cnsc_stored": True, "cnsc_deletion": False, "c2_cookies": ["cnsc"], "c2_other_cookies": 0,
        "connection_reused": "yes", "gap": "below_2s", "a3_idsrv": "unknown"}


def test_chain_without_cnsc_and_with_a_deletion():
    c1 = _facts(set_cookie_facts(["cnsc=fake-val; path=/", "cnsc=; path=/scripts", "x=1", "y=2"], now=NOW),
                stored=["other", "other"], stream=object())
    c2 = _facts(sent=["other", "other", "idsrv"], stream=object())
    result = chain(c1, c2, gap=0.001)
    assert (result["c1_set_cookies"], result["cnsc_stored"], result["cnsc_deletion"]) == (4, False, True)
    assert (result["c2_cookies"], result["c2_other_cookies"]) == (["idsrv"], 2)
    assert (result["connection_reused"], result["gap"]) == ("no", "below_10ms")
    assert valid(result)


def test_unknown_connection_and_missing_facts():
    assert chain(_facts(), _facts(stream=object()), gap=0.2)["connection_reused"] == "unknown"
    result = chain(None, None, gap=0.2)
    assert (result["c1_http"], result["c2_http"], result["connection_reused"], result["c1_set_cookies"]) == (
        "none", "none", "unknown", 0)
    assert valid(result)


def test_lists_and_counts_are_bounded():
    c1 = _facts(set_cookie_facts([f"c{i}=v" for i in range(1500)], now=NOW))
    c2 = _facts(sent=["other"] * 1500)
    result = chain(c1, c2, gap=0.0)
    assert result["c1_set_cookies"] == 999 and len(result["c1_cookies"]) == paul_chain.ENTRIES
    assert result["c2_other_cookies"] == 999 and valid(result)


def test_no_value_reaches_the_chain_paul_c2_denied():
    secrets = ["Wert1234geheim", "Mustermann", "suffixGeheim99", "/geheimer/pfad", "geheim.example.org",
               "123456789012345", "Partition4711"]
    lines = [f"cnsc={secrets[0]}; Path={secrets[3]}; Domain={secrets[4]}",
             f"Antiforgery.Datenlotsen.IdentityServer_{secrets[2]}={secrets[5]}; {secrets[6]}=1",
             f"{secrets[1]}={secrets[0]}; expires={secrets[5]}"]
    c1 = _facts(set_cookie_facts(lines, now=NOW), stored=["cnsc", "antiforgery", "other"])
    c2 = _facts(sent=["cnsc", "other"])
    text = json.dumps(chain(c1, c2, gap=0.3))
    assert not [s for s in secrets if s in text]


def _good():
    return chain(_facts(set_cookie_facts(["cnsc=a; HttpOnly"], now=NOW), stored=["cnsc"]), _facts(sent=["cnsc"]),
                 gap=1.0)


@pytest.mark.parametrize("change", [
    lambda c: c.pop("gap"), lambda c: c.update(extra=1), lambda c: c.update(gap="below_3s"),
    lambda c: c.update(c1_http="HTTP/1.1"), lambda c: c.update(c2_http=None),
    lambda c: c.update(c1_set_cookies=-1), lambda c: c.update(c1_set_cookies=1000),
    lambda c: c.update(c1_set_cookies=True), lambda c: c.update(pause_ms=1000),
    lambda c: c.update(cnsc_stored=1), lambda c: c.update(cnsc_deletion="no"),
    lambda c: c.update(connection_reused=True), lambda c: c.update(connection_reused="maybe"),
    lambda c: c.update(c2_cookies=["Mustermann"]), lambda c: c.update(c2_cookies=["other"]),
    lambda c: c.update(c2_cookies=["idsrv", "cnsc"]), lambda c: c.update(c2_cookies="cnsc"),
    lambda c: c.update(c2_cookies=["cnsc", "cnsc"]), lambda c: c.update(c2_other_cookies="1"),
    lambda c: c.update(c1_cookies="x"), lambda c: c.update(c1_cookies=[{"name": "cnsc"}]),
    lambda c: c.update(c1_cookies=[{"name": "Mustermann", "attributes": [], "deletion": False}]),
    lambda c: c.update(c1_cookies=[{"name": "cnsc", "attributes": ["Mustermann"], "deletion": False}]),
    lambda c: c.update(c1_cookies=[{"name": "cnsc", "attributes": ["secure", "path"], "deletion": False}]),
    lambda c: c.update(c1_cookies=[{"name": "cnsc", "attributes": [], "deletion": 0}]),
    lambda c: c.update(c1_cookies=[{"name": "cnsc", "attributes": [], "deletion": False, "value": "x"}]),
    lambda c: c.update(c1_cookies=[{"name": "cnsc", "attributes": [], "deletion": False}] * 21),
    lambda c: c.update(c1_cookies=["cnsc"]),
])
def test_checker_rejects(change):
    c = _good()
    assert valid(c)
    change(c)
    assert not valid(c)


def test_checker_rejects_other_shapes():
    assert not valid(None) and not valid([]) and not valid("chain")
    c = _good()
    reordered = dict(reversed(list(c.items())))
    assert not valid(reordered)


def test_log_field_chain():
    from upb_sync_core.output.log import CHECKER, Log
    assert CHECKER["chain"](_good()) and not CHECKER["chain"]({"gap": "x"})
    assert Log._compact_part("chain", {"a": 1}) == 'chain={"a": 1}'


# D554: whether the IdentityServer login from A3 is persistent (`idsrv` with Expires or Max-Age), as in the browser
@pytest.mark.parametrize("lines,expected", [
    (["idsrv=abc; expires=Fri, 11 Dec 2026 02:23:46 GMT; max-age=2628288; path=/; secure"], "persistent"),
    (["idsrv=abc; max-age=600; path=/"], "persistent"),
    (["idsrv=abc; expires=Fri, 11 Dec 2026 02:23:46 GMT"], "persistent"),
    (["idsrv.session=abc; path=/IdentityServer", "idsrv=abc; path=/; secure; httponly"], "session"),
    (["idsrv=; expires=Thu, 01 Jan 1970 00:00:01 GMT"], "deletion"),
    (["idsrv.session=abc; path=/IdentityServer"], "none"),
    ([], "none"),
])
def test_a3_idsrv(lines, expected):
    a3 = _facts(set_cookie_facts(lines, now=NOW))
    result = chain(_facts(), _facts(), gap=0.0, a3=a3)
    assert result["a3_idsrv"] == expected and valid(result)


def test_checker_rejects_other_a3_idsrv():
    c = _good()
    for bad in ("Persistent", "", None, True, ["persistent"]):
        c["a3_idsrv"] = bad
        assert not valid(c)
