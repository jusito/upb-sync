"""SecretRegister: findet Secrets roh und in Kodierungsvarianten."""

import base64
import html
import json
import re
import secrets
from urllib.parse import quote, quote_plus

import pytest

from panda_sync.secret.register import SecretRegister, SecretTooShort


@pytest.fixture
def secret():
    # Synthetisches Secret mit Zeichen, die in allen Kodierungen anders aussehen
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
    # Nicht hexadezimal, mit JSON-, HTML- und URL-Sonderzeichen
    return 'q"' + secrets.token_urlsafe(6) + '\\/<&>+ %ä'


def test_json_escaped(special):
    r = SecretRegister()
    r.remember(special)
    assert r.contains(json.dumps({"x": special}))
    assert r.contains(json.dumps({"x": special}, ensure_ascii=False))
    assert r.contains(json.dumps({"x": special}).replace("/", "\\/"))  # PHP-Stil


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
    assert r.contains_structure({"sitzung": 382915640017263})
    assert not r.contains_structure({"a": [1, 2, "frei"], "b": None, "c": True})
