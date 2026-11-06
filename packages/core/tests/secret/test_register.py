"""SecretRegister: finds secrets raw and in encoding variants."""

import base64
import html
import json
import re
import secrets
from urllib.parse import quote, quote_plus

import pytest

from upb_sync_core.secret.register import SecretRegister, SecretTooShort


@pytest.fixture
def secret():
    # Synthetic secret with characters that look different in every encoding
    return "Gx/" + secrets.token_hex(8) + "&+ä<"


@pytest.fixture
def register(secret):
    r = SecretRegister()
    r.remember(secret)
    return r


def test_raw(register, secret):
    assert register.contains("vorher " + secret + " nachher")
    assert register.contains(("x" + secret).encode())


def test_url_encoded(register, secret):
    assert register.contains("a=" + quote(secret, safe=""))
    assert register.contains("a=" + quote_plus(secret))
    assert register.contains("a=" + re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quote(secret, safe="")))


@pytest.mark.parametrize("offset", [0, 1, 2])
def test_base64_in_larger_blob(register, secret, offset):
    blob = b"p" * offset + secret.encode() + b"suffix"
    assert register.contains(base64.b64encode(blob))
    assert register.contains(base64.urlsafe_b64encode(blob).rstrip(b"="))


def test_hex(register, secret):
    assert register.contains(secret.encode().hex())
    assert register.contains(secret.encode().hex().upper())


def test_html(register, secret):
    assert register.contains("<a>" + html.escape(secret) + "</a>")
    assert register.contains(html.escape(secret, quote=False))


def test_no_false_alarm(register):
    assert not register.contains("harmloser Text ohne Geheimnis 123")


def test_bytes_secret_and_length():
    r = SecretRegister()
    r.remember(b"\x00\x01binaer-geheim")
    assert r.contains(b"xx\x00\x01binaer-geheimyy")
    assert r.longest_variant >= len(b"\x00\x01binaer-geheim")


def test_empty_value_is_no_secret():
    r = SecretRegister()
    r.remember("")
    assert len(r) == 0


@pytest.mark.parametrize("val", ["a", "ab", "abc", b"\x00\x01\x02"])
def test_short_secrets_are_not_silently_discarded(val):
    with pytest.raises(SecretTooShort):
        SecretRegister().remember(val)


@pytest.fixture
def special():
    # Not hexadecimal, with JSON, HTML and URL special characters
    return 'q"' + secrets.token_urlsafe(6) + '\\/<&>+ %ä'


def test_json_escaped(special):
    r = SecretRegister()
    r.remember(special)
    assert r.contains(json.dumps({"x": special}))
    assert r.contains(json.dumps({"x": special}, ensure_ascii=False))
    assert r.contains(json.dumps({"x": special}).replace("/", "\\/"))  # PHP style


def test_percent_codes_small_and_mixed(special):
    r = SecretRegister()
    r.remember(special)
    small = re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quote(special, safe=""))
    assert r.contains("a=" + small)
    mixed = "".join(f"%{b:02x}" if i % 2 else f"%{b:02X}" for i, b in enumerate(special.encode()))
    assert r.contains("a=" + mixed)


def test_plaintext_stays_case_sensitive():
    r = SecretRegister()
    r.remember("GeHeIm-Wert")
    assert not r.contains("geheim-wert")


def test_html_entities_arbitrary_form(special):
    r = SecretRegister()
    r.remember(special)
    assert r.contains("".join(f"&#X{ord(z):X};" for z in special))
    assert r.contains("".join(f"&#{ord(z):06d};" for z in special))


def test_structure_before_serialization(special):
    r = SecretRegister()
    r.remember(special)
    r.remember("382915640017263")
    assert r.contains_structure({"a": [1, {"b": special}]})
    assert r.contains_structure({special: 1})
    assert r.contains_structure({"session": 382915640017263})
    assert not r.contains_structure({"a": [1, 2, "frei"], "b": None, "c": True})


# JSON escapes of a character outside the BMP (bugs.md "JSON view: escaped surrogate pair hides a non-BMP character")
NON_BMP = "tok\U0001F600-abcdef"


@pytest.mark.parametrize("payload", [
    r"tok\uD83D" r"\uDE00-abcdef",  # pair upper case, ASCII literal
    r"tok\uD83D" r"\ude00-abcdef",  # mixed case
    r"\u0074ok\ud83d" r"\ude00-abcdef",  # one ASCII character escaped as well
    "".join(f"\\u{ord(z):04x}" for z in "tok") + r"\ud83d" r"\ude00" + "".join(f"\\u{ord(z):04x}" for z in "-abcdef"),
    "".join(f"\\u{ord(z):04X}" for z in "tok") + r"\uD83D" r"\uDE00" + "".join(f"\\u{ord(z):04X}" for z in "-abcdef"),
], ids=["upper_pair", "mixed_pair", "one_ascii_escaped", "all_escaped_lower", "all_escaped_upper"])
def test_json_escaped_surrogate_pair(payload):
    r = SecretRegister()
    r.remember(NON_BMP)
    assert r.contains('{"x": "' + payload + '"}')
    assert r.contains(payload.encode())


@pytest.mark.parametrize("payload", [
    r"tok\uD83D-abcdef", r"tok\uDE00-abcdef", r"tok\uDE00\uD83D-abcdef", r"tok\uD83D\uD83D-abcdef",
    r"tok\uD83D\u0041-abcdef", r"tok\uD83D\uDE0-abcdef", r"tok\uD83D\\uDE00-abcdef", r"tok\uD83Z\uDE00-abcdef",
])
def test_single_or_invalid_surrogate_is_no_hit_and_no_crash(payload):
    r = SecretRegister()
    r.remember(NON_BMP)
    assert r.contains(payload) is False
    assert r.contains(payload.encode()) is False


@pytest.mark.parametrize("val", [[116, 111, 107, 237, 160, 189, 237, 184, 128], 9, 1.5, True, None,
                                 bytearray(b"abcdef"), memoryview(b"abcdef")])
def test_secret_that_is_neither_str_nor_bytes_is_rejected(val):
    """Review json-surrogate-check JSR-1: no conversion with `bytes()` (a list or an int would become a byte secret)."""
    r = SecretRegister()
    with pytest.raises(TypeError):
        r.remember(val)
    assert len(r) == 0 and r.longest_variant == 0
