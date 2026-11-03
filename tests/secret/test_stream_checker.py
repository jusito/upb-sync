"""Zustandsbehaftete Secret-Erkennung über Chunk-Grenzen (Re-Review AP A, Blocker 1).

Kodierungen können beliebig lang sein (HTML-Entitäten mit führenden Nullen), darum
reicht kein fester Überlappungspuffer auf den Rohbytes: jede Sicht dekodiert
fortlaufend und hält unvollständige Kodierungen am Chunk-Ende zurück.
"""

import json
import os
import secrets

import pytest

from panda_sync.secret.register import SecretRegister


@pytest.fixture
def secret():
    return secrets.token_urlsafe(18)  # 24 Byte


@pytest.fixture
def register(secret):
    r = SecretRegister()
    r.remember(secret)
    return r


def _encodings(secret: str) -> dict[str, bytes]:
    return {
        "html_dezimal_gepolstert": "".join(f"&#{ord(z):07d};" for z in secret).encode(),  # 24 → 216 Byte
        "html_hex_gemischt": "".join(f"&#X{ord(z):04x};" for z in secret).encode(),
        "html_ohne_semikolon": "".join(f"&#{ord(z)}" for z in secret).encode(),
        "prozent_klein": "".join(f"%{b:02x}" for b in secret.encode()).encode(),
        "json_unicode": "".join(f"\\u{ord(z):04x}" for z in secret).encode(),
        "roh": secret.encode(),
    }


def _all_splits(payload: bytes):
    for cut in range(1, len(payload)):
        yield [b"anfang " + payload[:cut], payload[cut:] + b" ende"]


@pytest.mark.parametrize("kind", list(_encodings("x")))
def test_each_split_is_detected(register, secret, kind):
    kodiert = _encodings(secret)[kind]
    for teile in _all_splits(kodiert):
        checker = register.stream_checker()
        match = any(checker.check(t) for t in teile) or checker.finish()
        assert match, (kind, len(teile[0]))


def test_three_chunks_and_single_bytes(register, secret):
    kodiert = _encodings(secret)["html_dezimal_gepolstert"]
    checker = register.stream_checker()
    assert any(checker.check(kodiert[i:i + 1]) for i in range(len(kodiert))) or checker.finish()


def test_extremely_padded_entity_fails_closed(register):
    checker = register.stream_checker()
    teile = [b"&#" + b"0" * (64 * 1024), b"0" * (64 * 1024)]
    assert any(checker.check(t) for t in teile) or checker.finish()


def test_no_false_alarm_on_binary_data(register):
    checker = register.stream_checker()
    chance = os.urandom(256 * 1024).replace(b"&#", b"&x")
    teile = [chance[i:i + 65536] for i in range(0, len(chance), 65536)]
    teile.append(b"Text mit &amp; und %41 und &#65; und \\u0041 " * 100)
    assert not any(checker.check(t) for t in teile)
    assert not checker.finish()


def test_json_escape_over_boundary(register, secret):
    kodiert = json.dumps({"x": 'q"' + secret + "\\"}, ensure_ascii=True).encode()
    for teile in _all_splits(kodiert):
        checker = register.stream_checker()
        assert any(checker.check(t) for t in teile) or checker.finish()


def test_released_is_only_checked_part(register, secret):
    from panda_sync.secret.register import SecretInStream

    kodiert = "".join(f"&#{ord(z)};" for z in secret)[:-1].encode()  # letzte Entität ohne Semikolon
    checker = register.stream_checker()
    released = checker.release(b"<p>" + kodiert)
    assert not register.contains(released)
    assert len(released) < len(b"<p>" + kodiert)
    with pytest.raises(SecretInStream):
        checker.release(b"x")


def test_clean_payload_are_complete_released(register):
    payload = [b"Text &amp und &#6", b"5; weiter %4", b"1 und \\u00", b"41 Ende &"]
    checker = register.stream_checker()
    output = b"".join(checker.release(t) for t in payload) + checker.finalize()
    assert output == b"".join(payload)
