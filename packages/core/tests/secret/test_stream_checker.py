"""Stateful secret detection across chunk boundaries (re-review AP A, blocker 1).

Encodings can be arbitrarily long (HTML entities with leading zeros), so
a fixed overlap buffer on the raw bytes is not enough: every view decodes
continuously and holds back incomplete encodings at the chunk end.
"""

import json
import os
import secrets

import pytest

from upb_sync_core.secret.register import SecretRegister


@pytest.fixture
def secret():
    return secrets.token_urlsafe(18)  # 24 bytes


@pytest.fixture
def register(secret):
    r = SecretRegister()
    r.remember(secret)
    return r


def _encodings(secret: str) -> dict[str, bytes]:
    return {
        "html_dezimal_gepolstert": "".join(f"&#{ord(z):07d};" for z in secret).encode(),  # 24 → 216 bytes
        "html_hex_gemischt": "".join(f"&#X{ord(z):04x};" for z in secret).encode(),
        "html_ohne_semikolon": "".join(f"&#{ord(z)}" for z in secret).encode(),
        "percent_lower": "".join(f"%{b:02x}" for b in secret.encode()).encode(),
        "json_unicode": "".join(f"\\u{ord(z):04x}" for z in secret).encode(),
        "raw": secret.encode(),
    }


def _all_splits(payload: bytes):
    for cut in range(1, len(payload)):
        yield [b"anfang " + payload[:cut], payload[cut:] + b" ende"]


@pytest.mark.parametrize("kind", list(_encodings("x")))
def test_each_split_is_detected(register, secret, kind):
    encoded = _encodings(secret)[kind]
    for parts in _all_splits(encoded):
        checker = register.stream_checker()
        match = any(checker.check(t) for t in parts) or checker.finish()
        assert match, (kind, len(parts[0]))


def test_three_chunks_and_single_bytes(register, secret):
    encoded = _encodings(secret)["html_dezimal_gepolstert"]
    checker = register.stream_checker()
    assert any(checker.check(encoded[i:i + 1]) for i in range(len(encoded))) or checker.finish()


def test_extremely_padded_entity_fails_closed(register):
    checker = register.stream_checker()
    parts = [b"&#" + b"0" * (64 * 1024), b"0" * (64 * 1024)]
    assert any(checker.check(t) for t in parts) or checker.finish()


def test_no_false_alarm_on_binary_data(register):
    checker = register.stream_checker()
    chance = os.urandom(256 * 1024).replace(b"&#", b"&x")
    parts = [chance[i:i + 65536] for i in range(0, len(chance), 65536)]
    parts.append(b"Text mit &amp; und %41 und &#65; und \\u0041 " * 100)
    assert not any(checker.check(t) for t in parts)
    assert not checker.finish()


def test_json_escape_over_boundary(register, secret):
    encoded = json.dumps({"x": 'q"' + secret + "\\"}, ensure_ascii=True).encode()
    for parts in _all_splits(encoded):
        checker = register.stream_checker()
        assert any(checker.check(t) for t in parts) or checker.finish()


def test_released_is_only_checked_part(register, secret):
    from upb_sync_core.secret.register import SecretInStream

    encoded = "".join(f"&#{ord(z)};" for z in secret)[:-1].encode()  # last entity without semicolon
    checker = register.stream_checker()
    released = checker.release(b"<p>" + encoded)
    assert not register.contains(released)
    assert len(released) < len(b"<p>" + encoded)
    with pytest.raises(SecretInStream):
        checker.release(b"x")


def test_clean_payload_are_complete_released(register):
    payload = [b"Text &amp und &#6", b"5; weiter %4", b"1 und \\u00", b"41 Ende &"]
    checker = register.stream_checker()
    output = b"".join(checker.release(t) for t in payload) + checker.finalize()
    assert output == b"".join(payload)
