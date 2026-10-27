"""SecretRegister: findet Secrets roh und in Kodierungsvarianten."""

import base64
import html
import json
import re
import secrets
from urllib.parse import quote, quote_plus

import pytest

from panda_sync.geheim.register import SecretRegister, SecretZuKurz


@pytest.fixture
def geheim():
    # Synthetisches Secret mit Zeichen, die in allen Kodierungen anders aussehen
    return "Gx/" + secrets.token_hex(8) + "&+ä<"


@pytest.fixture
def register(geheim):
    r = SecretRegister()
    r.merke(geheim)
    return r


def test_roh(register, geheim):
    assert register.enthaelt("vorher " + geheim + " nachher")
    assert register.enthaelt(("x" + geheim).encode())


def test_url_kodiert(register, geheim):
    assert register.enthaelt("a=" + quote(geheim, safe=""))
    assert register.enthaelt("a=" + quote_plus(geheim))
    assert register.enthaelt("a=" + re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quote(geheim, safe="")))


@pytest.mark.parametrize("versatz", [0, 1, 2])
def test_base64_in_groesserem_blob(register, geheim, versatz):
    blob = b"p" * versatz + geheim.encode() + b"suffix"
    assert register.enthaelt(base64.b64encode(blob))
    assert register.enthaelt(base64.urlsafe_b64encode(blob).rstrip(b"="))


def test_hex(register, geheim):
    assert register.enthaelt(geheim.encode().hex())
    assert register.enthaelt(geheim.encode().hex().upper())


def test_html(register, geheim):
    assert register.enthaelt("<a>" + html.escape(geheim) + "</a>")
    assert register.enthaelt(html.escape(geheim, quote=False))


def test_kein_fehlalarm(register):
    assert not register.enthaelt("harmloser Text ohne Geheimnis 123")


def test_bytes_secret_und_laenge():
    r = SecretRegister()
    r.merke(b"\x00\x01binaer-geheim")
    assert r.enthaelt(b"xx\x00\x01binaer-geheimyy")
    assert r.laengste_variante >= len(b"\x00\x01binaer-geheim")


def test_leerer_wert_ist_kein_secret():
    r = SecretRegister()
    r.merke("")
    assert len(r) == 0


@pytest.mark.parametrize("wert", ["a", "ab", "abc", b"\x00\x01\x02"])
def test_kurze_secrets_werden_nicht_still_verworfen(wert):
    with pytest.raises(SecretZuKurz):
        SecretRegister().merke(wert)


@pytest.fixture
def sonder():
    # Nicht hexadezimal, mit JSON-, HTML- und URL-Sonderzeichen
    return 'q"' + secrets.token_urlsafe(6) + '\\/<&>+ %ä'


def test_json_escaped(sonder):
    r = SecretRegister()
    r.merke(sonder)
    assert r.enthaelt(json.dumps({"x": sonder}))
    assert r.enthaelt(json.dumps({"x": sonder}, ensure_ascii=False))
    assert r.enthaelt(json.dumps({"x": sonder}).replace("/", "\\/"))  # PHP-Stil


def test_prozentcodes_klein_und_gemischt(sonder):
    r = SecretRegister()
    r.merke(sonder)
    klein = re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quote(sonder, safe=""))
    assert r.enthaelt("a=" + klein)
    gemischt = "".join(f"%{b:02x}" if i % 2 else f"%{b:02X}" for i, b in enumerate(sonder.encode()))
    assert r.enthaelt("a=" + gemischt)


def test_klartext_bleibt_gross_und_klein_unterschieden():
    r = SecretRegister()
    r.merke("GeHeIm-Wert")
    assert not r.enthaelt("geheim-wert")


def test_html_entitaeten_beliebiger_form(sonder):
    r = SecretRegister()
    r.merke(sonder)
    assert r.enthaelt("".join(f"&#X{ord(z):X};" for z in sonder))
    assert r.enthaelt("".join(f"&#{ord(z):06d};" for z in sonder))


def test_struktur_vor_serialisierung(sonder):
    r = SecretRegister()
    r.merke(sonder)
    r.merke("382915640017263")
    assert r.enthaelt_struktur({"a": [1, {"b": sonder}]})
    assert r.enthaelt_struktur({sonder: 1})
    assert r.enthaelt_struktur({"sitzung": 382915640017263})
    assert not r.enthaelt_struktur({"a": [1, 2, "frei"], "b": None, "c": True})
