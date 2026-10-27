"""Zustandsbehaftete Secret-Erkennung über Chunk-Grenzen (Re-Review AP A, Blocker 1).

Kodierungen können beliebig lang sein (HTML-Entitäten mit führenden Nullen), darum
reicht kein fester Überlappungspuffer auf den Rohbytes: jede Sicht dekodiert
fortlaufend und hält unvollständige Kodierungen am Chunk-Ende zurück.
"""

import json
import os
import secrets

import pytest

from panda_sync.geheim.register import SecretRegister


@pytest.fixture
def geheim():
    return secrets.token_urlsafe(18)  # 24 Byte


@pytest.fixture
def register(geheim):
    r = SecretRegister()
    r.merke(geheim)
    return r


def _kodierungen(geheim: str) -> dict[str, bytes]:
    return {
        "html_dezimal_gepolstert": "".join(f"&#{ord(z):07d};" for z in geheim).encode(),  # 24 → 216 Byte
        "html_hex_gemischt": "".join(f"&#X{ord(z):04x};" for z in geheim).encode(),
        "html_ohne_semikolon": "".join(f"&#{ord(z)}" for z in geheim).encode(),
        "prozent_klein": "".join(f"%{b:02x}" for b in geheim.encode()).encode(),
        "json_unicode": "".join(f"\\u{ord(z):04x}" for z in geheim).encode(),
        "roh": geheim.encode(),
    }


def _alle_teilungen(daten: bytes):
    for schnitt in range(1, len(daten)):
        yield [b"anfang " + daten[:schnitt], daten[schnitt:] + b" ende"]


@pytest.mark.parametrize("art", list(_kodierungen("x")))
def test_jede_teilung_wird_erkannt(register, geheim, art):
    kodiert = _kodierungen(geheim)[art]
    for teile in _alle_teilungen(kodiert):
        pruefer = register.strompruefer()
        treffer = any(pruefer.pruefe(t) for t in teile) or pruefer.ende()
        assert treffer, (art, len(teile[0]))


def test_drei_chunks_und_einzelbytes(register, geheim):
    kodiert = _kodierungen(geheim)["html_dezimal_gepolstert"]
    pruefer = register.strompruefer()
    assert any(pruefer.pruefe(kodiert[i:i + 1]) for i in range(len(kodiert))) or pruefer.ende()


def test_extrem_gepolsterte_entitaet_scheitert_geschlossen(register):
    pruefer = register.strompruefer()
    teile = [b"&#" + b"0" * (64 * 1024), b"0" * (64 * 1024)]
    assert any(pruefer.pruefe(t) for t in teile) or pruefer.ende()


def test_kein_fehlalarm_bei_binaerdaten(register):
    pruefer = register.strompruefer()
    zufall = os.urandom(256 * 1024).replace(b"&#", b"&x")
    teile = [zufall[i:i + 65536] for i in range(0, len(zufall), 65536)]
    teile.append(b"Text mit &amp; und %41 und &#65; und \\u0041 " * 100)
    assert not any(pruefer.pruefe(t) for t in teile)
    assert not pruefer.ende()


def test_json_escape_ueber_grenze(register, geheim):
    kodiert = json.dumps({"x": 'q"' + geheim + "\\"}, ensure_ascii=True).encode()
    for teile in _alle_teilungen(kodiert):
        pruefer = register.strompruefer()
        assert any(pruefer.pruefe(t) for t in teile) or pruefer.ende()


def test_freigegeben_ist_nur_gepruefter_teil(register, geheim):
    from panda_sync.geheim.register import SecretImStrom

    kodiert = "".join(f"&#{ord(z)};" for z in geheim)[:-1].encode()  # letzte Entität ohne Semikolon
    pruefer = register.strompruefer()
    freigegeben = pruefer.freigeben(b"<p>" + kodiert)
    assert not register.enthaelt(freigegeben)
    assert len(freigegeben) < len(b"<p>" + kodiert)
    with pytest.raises(SecretImStrom):
        pruefer.freigeben(b"x")


def test_saubere_daten_werden_vollstaendig_freigegeben(register):
    daten = [b"Text &amp und &#6", b"5; weiter %4", b"1 und \\u00", b"41 Ende &"]
    pruefer = register.strompruefer()
    ausgabe = b"".join(pruefer.freigeben(t) for t in daten) + pruefer.abschliessen()
    assert ausgabe == b"".join(daten)
