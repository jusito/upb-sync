"""The value of VPN_CERTIFICATE without a crypto library (plan vpn-usability; D511, D512).

The value is the Base64 of a PKCS#12 file (.p12, .pfx) or of a PEM file with certificate and private key; spaces and
line breaks are ignored. `inspect` names the same fixed classes as the halt reasons of the service vpn
(`services/vpn/scripts/start_vpn.sh`, form of the first bytes alike). Without decryption it cannot see expiry, a
missing key inside a .p12, the password of a PEM key or whether certificate and key belong together; the service checks
those with openssl. `password_opens` verifies the MAC of a .p12 (RFC 7292, PKCS#12 key derivation with HMAC), which
shows a wrong import password without decrypting anything. Nothing here returns or logs a value.
"""

import base64
import binascii
import hashlib
import hmac
import re
from dataclasses import dataclass

MAX_BYTES = 65536
_BASE64 = re.compile(rb"(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?")
_WHITESPACE = re.compile(rb"[ \t\r\n\v\f]+")
_PEM_CERTIFICATE = b"-----BEGIN CERTIFICATE-----"
_PEM_KEY = re.compile(rb"-----BEGIN (?:(?:RSA|EC|DSA|ENCRYPTED) )?PRIVATE KEY-----")
_PEM_ENCRYPTED = re.compile(rb"-----BEGIN ENCRYPTED PRIVATE KEY-----|^Proc-Type: 4,ENCRYPTED", re.M)
_PKCS12_VERSION = b"\x02\x01\x03"
# DER of the digest OIDs a MAC of a .p12 uses (OpenSSL: sha1 for -legacy, sha256 by default).
_MAC_DIGESTS = {"2b0e03021a": "sha1", "608648016503040204": "sha224", "608648016503040201": "sha256",
                "608648016503040202": "sha384", "608648016503040203": "sha512"}


@dataclass(frozen=True)
class Certificate:
    """`reason` None or a class; `form` 'pkcs12' or 'pem' when readable; `encrypted` for a PEM key."""
    reason: str | None
    form: str | None = None
    encrypted: bool = False
    raw: bytes = b""


def decode(value: str) -> bytes | None:
    """The file bytes, or None if the value is no standard Base64 of 1 to MAX_BYTES bytes."""
    try:
        text = _WHITESPACE.sub(b"", value.encode("ascii"))
    except UnicodeEncodeError:
        return None
    if not _BASE64.fullmatch(text):
        return None
    try:
        raw = base64.b64decode(text, validate=True)
    except binascii.Error:
        return None
    return raw if 1 <= len(raw) <= MAX_BYTES else None


def form(raw: bytes) -> str:
    """'pkcs12', 'truncated', 'pem' or 'unknown' from the first bytes, like `input_form` in start_vpn.sh."""
    if len(raw) < 2 or raw[0] != 0x30:
        return "pem" if _PEM_CERTIFICATE in raw else "unknown"
    first, start = raw[1], 2
    if first < 0x80:
        length = first
    elif first == 0x80:  # BER, indefinite length
        length = None
    elif first <= 0x84:
        count = first - 0x80
        if len(raw) < start + count:
            return "truncated"
        length, start = int.from_bytes(raw[start:start + count], "big"), start + count
    else:
        return "unknown"
    if length is not None and len(raw) < start + length:
        return "truncated"
    return "pkcs12" if raw[start:start + 3] == _PKCS12_VERSION else "unknown"


def inspect(value: str) -> Certificate:
    raw = decode(value)
    if raw is None:
        return Certificate("certificate_not_base64")
    kind = form(raw)
    if kind == "truncated":
        return Certificate("certificate_truncated")
    if kind == "unknown":
        return Certificate("certificate_format_unknown")
    if kind == "pem":
        if not _PEM_KEY.search(raw):
            return Certificate("certificate_key_missing", kind)
        return Certificate(None, kind, bool(_PEM_ENCRYPTED.search(raw)), raw)
    return Certificate(None, kind, raw=raw)


def _tlv(data: bytes, pos: int) -> tuple[int, bytes, int]:
    """(tag, value, next position) of a DER element with definite length; ValueError otherwise."""
    if pos + 2 > len(data):
        raise ValueError
    tag, first, pos = data[pos], data[pos + 1], pos + 2
    if first & 0x80:
        count = first & 0x7F
        if not 1 <= count <= 4:
            raise ValueError
        first, pos = int.from_bytes(data[pos:pos + count], "big"), pos + count
    if pos + first > len(data):
        raise ValueError
    return tag, data[pos:pos + first], pos + first


def _elements(data: bytes) -> list[tuple[int, bytes]]:
    pos, out = 0, []
    while pos < len(data):
        tag, value, pos = _tlv(data, pos)
        out.append((tag, value))
    return out


def _derive(name: str, bmp: bytes, salt: bytes, iterations: int) -> bytes:
    """PKCS#12 key derivation (RFC 7292 appendix B.2) of the BMP password, ID 3 (MAC key), as long as one digest."""
    u, v = hashlib.new(name).digest_size, hashlib.new(name).block_size

    def stretch(data: bytes) -> bytes:  # repeated to a multiple of v bytes
        size = v * -(-len(data) // v)
        return (data * (size // len(data) + 1))[:size] if data else b""

    digest = hashlib.new(name, bytes([3]) * v + stretch(salt) + stretch(bmp)).digest()
    for _ in range(iterations - 1):
        digest = hashlib.new(name, digest).digest()
    return digest[:u]


def password_opens(raw: bytes, password: str) -> bool | None:
    """True or False from the MAC of a .p12; None when there is none or its form is not readable here."""
    try:
        tag, pfx, _ = _tlv(raw, 0)
        parts = _elements(pfx)
        if tag != 0x30 or len(parts) < 3 or parts[0] != (0x02, b"\x03"):
            return None
        (_, oid), (explicit, wrapped) = _elements(parts[1][1])
        (octets, content), = _elements(wrapped)
        mac = _elements(parts[2][1])
        (_, algorithm), (_, expected) = _elements(mac[0][1])
        salt = mac[1][1]
        iterations = int.from_bytes(mac[2][1], "big") if len(mac) > 2 else 1
        name = _MAC_DIGESTS.get(_elements(algorithm)[0][1].hex())
    except ValueError:
        return None
    if oid.hex() != "2a864886f70d010701" or explicit != 0xA0 or octets != 0x04 or name is None or iterations < 1:
        return None  # e.g. a signed authSafe or PBMAC1 (RFC 9579)
    # OpenSSL reads the password as UTF-8 and also tries each byte as one BMP character (asc2uni).
    encoded = password.encode("utf-8", "surrogateescape")
    for bmp in (password.encode("utf-16-be", "surrogatepass"), b"".join(b"\0" + bytes([c]) for c in encoded)):
        key = _derive(name, bmp + b"\0\0", salt, iterations)
        if hmac.compare_digest(hmac.new(key, content, name).digest(), expected):
            return True
    return False
