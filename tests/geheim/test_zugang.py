"""Secret-Datei `uni_zugang` (Plan A-3): UTF-8, Zeilen benutzer=…, passwort=…."""

import secrets

import pytest

from panda_sync.geheim.register import SecretRegister
from panda_sync.geheim.zugang import ZugangFehlt, lade


def _datei(tmp_path, inhalt: bytes):
    pfad = tmp_path / "uni_zugang"
    pfad.write_bytes(inhalt)
    return pfad


def test_laedt_und_registriert(tmp_path):
    benutzer, wort = "nutzer" + secrets.token_hex(3), secrets.token_hex(12) + "=ä"
    register = SecretRegister()
    zugang = lade(_datei(tmp_path, f"# Kommentar\nbenutzer={benutzer}\r\npasswort={wort}\n".encode()), register)
    assert (zugang.benutzer, zugang.passwort) == (benutzer, wort)
    assert register.enthaelt(wort) and register.enthaelt(benutzer)
    assert wort not in repr(zugang) and wort not in str(zugang)
    assert benutzer not in repr(zugang)


@pytest.mark.parametrize(
    "inhalt",
    [
        b"",
        b"\n\n",
        b"benutzer=nutzer\n",
        "passwort=geheim123\n".encode(),
        b"benutzer=\npasswort=x1234567\n",
        b"benutzer=nutzer\npasswort=x1234567\nfremd=1\n",
        b"benutzer=nutzer\nbenutzer=nutzer\npasswort=x1234567\n",
        b"\xff\xfe kein utf-8",
        b"benutzer nutzer\npasswort=x1234567\n",
        b"benutzer=nutzer\npasswort=abc\n",
        b"benutzer=ab\npasswort=x1234567\n",
    ],
)
def test_ungueltig_oder_leer(tmp_path, inhalt):
    with pytest.raises(ZugangFehlt):
        lade(_datei(tmp_path, inhalt), SecretRegister())


def test_fehlende_datei_und_dev_null(tmp_path):
    with pytest.raises(ZugangFehlt):
        lade(tmp_path / "gibt_es_nicht", SecretRegister())
    with pytest.raises(ZugangFehlt):
        lade("/dev/null", SecretRegister())


def test_fehlertext_ohne_inhalt(tmp_path):
    wort = secrets.token_hex(12)
    with pytest.raises(ZugangFehlt) as info:
        lade(_datei(tmp_path, f"benutzer=nutzer\npasswort={wort}\nfremd={wort}\n".encode()), SecretRegister())
    assert wort not in str(info.value) + repr(info.value.args)
