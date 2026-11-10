"""The value of VPN_CERTIFICATE without a crypto library (plan vpn-usability; D511, D512).

The value is the Base64 of a PKCS#12 file (.p12, .pfx) or of a PEM file with certificate and private key; spaces and
line breaks are ignored. `inspect` names the same fixed classes as the halt reasons of the service vpn
(`services/vpn/scripts/start_vpn.sh`, form of the first bytes alike). Without decryption it cannot see expiry, a
missing key inside a .p12, the password of a PEM key or whether certificate and key belong together; the service checks
those with openssl. `password_opens` verifies the MAC of a .p12 (RFC 7292, PKCS#12 key derivation with HMAC), which
shows a wrong import password without decrypting anything. It reads only a well-formed structure (review round 1,
VU-R2) with at most MAX_MAC_ITERATIONS iterations (VU-R1); anything else is no statement, and the service vpn decides
with openssl. Nothing here returns or logs a value.
"""

import base64
import binascii
import hashlib
import hmac
import re
from dataclasses import dataclass

MAX_BYTES = 65536
# Upper bound of the MAC iteration count read from the file (VU-R1): OpenSSL writes 2048 (PKCS12_DEFAULT_ITER), Java
# keytool 10000, before JDK 12 100000. Ten times the largest of these costs well under a second per try in Python; a
# crafted count (an INTEGER of any size, e.g. 2**64 in eleven bytes) must not stop validate-env and the whole project
# (D116).
MAX_MAC_ITERATIONS = 1_000_000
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


def _fields(data: bytes, *tags: int, optional: int = 0) -> list[bytes]:
    """The values of the DER elements in `data`, exactly these tags in this order, the last `optional` of them may be
    missing; ValueError otherwise."""
    parts = _elements(data)
    if not len(tags) - optional <= len(parts) <= len(tags) or any(tag != want for (tag, _), want in zip(parts, tags)):
        raise ValueError
    return [value for _, value in parts]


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


def _mac(raw: bytes) -> tuple[str, bytes, int, bytes, bytes] | None:
    """(digest name, salt, iterations, signed content, expected MAC) of a .p12 (RFC 7292: PFX, ContentInfo of type
    data, MacData); None without MacData, for a signed authSafe, PBMAC1 (RFC 9579), an unknown digest or more than
    MAX_MAC_ITERATIONS iterations; ValueError for any other structure."""
    tag, pfx, _ = _tlv(raw, 0)
    if tag != 0x30:
        raise ValueError
    version, auth_safe, *mac_data = _fields(pfx, 0x02, 0x30, 0x30, optional=1)
    oid, wrapped = _fields(auth_safe, 0x06, 0xA0)
    content, = _fields(wrapped, 0x04)
    if version != b"\x03" or not mac_data or oid.hex() != "2a864886f70d010701":
        return None
    digest_info, salt, *count = _fields(mac_data[0], 0x30, 0x04, 0x02, optional=1)
    algorithm, expected = _fields(digest_info, 0x30, 0x04)
    digest_oid, *_ = _fields(algorithm, 0x06, 0x05, optional=1)
    iterations = int.from_bytes(count[0], "big", signed=True) if count else 1
    name = _MAC_DIGESTS.get(digest_oid.hex())
    if name is None or not 1 <= iterations <= MAX_MAC_ITERATIONS:
        return None
    return name, salt, iterations, content, expected


def password_opens(raw: bytes, password: str) -> bool | None:
    """True or False from the MAC of a .p12; None when there is none or its form is not readable here."""
    try:
        found = _mac(raw)
    except ValueError:
        return None
    if found is None:
        return None
    name, salt, iterations, content, expected = found
    # OpenSSL reads the password as UTF-8 and also tries each byte as one BMP character (asc2uni); for ASCII both are
    # the same, so it is tried once.
    encoded = password.encode("utf-8", "surrogateescape")
    bytewise = b"".join(b"\0" + bytes([c]) for c in encoded)
    for bmp in dict.fromkeys((password.encode("utf-16-be", "surrogatepass"), bytewise)):
        key = _derive(name, bmp + b"\0\0", salt, iterations)
        if hmac.compare_digest(hmac.new(key, content, name).digest(), expected):
            return True
    return False
