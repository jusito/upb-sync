"""SecretRegister: findet Secrets roh und in Kodierungsvarianten."""

import base64
import html
import secrets
from urllib.parse import quote, quote_plus

import pytest

from panda_sync.geheim.register import SecretRegister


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
    assert register.enthaelt("a=" + quote(geheim, safe="").lower())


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


def test_zu_kurze_werte_werden_ignoriert():
    r = SecretRegister()
    r.merke("ab")
    r.merke("")
    assert len(r) == 0
