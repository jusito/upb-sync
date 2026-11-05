"""SecretRegister: all secrets of the run and their encoding variants.

Every output channel (log, state, storage, file names) asks the register before
anything is written (spec.md §2 guarantee 3, §7.1). It searches several
views of the data without changing the plaintext:

- raw, with normalized percent codes (`%2f` → `%2F`), percent-decoded (also
  `+` as space) and HTML-decoded (all entity forms);
- in each, for the secret itself and for its URL, JSON (also `\\/`), HTML,
  hex and Base64 form (any position inside a larger blob).

`contains_structure` checks structured values before serialization. Secrets
shorter than 4 bytes are not silently discarded but rejected. `contains`
remembers each result until the register learns a new variant, so repeated
saves of a large state do not decode every unchanged string again.
"""

import base64
import html
import json
import re
from urllib.parse import quote_from_bytes, unquote_to_bytes

MIN_LENGTH = 4
MEMO_ENTRIES = 100_000  # bound of the `contains` memo; it is emptied when full
MEMO_BYTES = 32 * 1024 * 1024  # bound of the remembered payload bytes
_PERCENT_CODE = re.compile(rb"%[0-9a-fA-F]{2}")


class SecretTooShort(ValueError):
    """A secret below 4 bytes could not be detected reliably. Carries no value."""


def _base64_cores(unparsed: bytes) -> set[bytes]:
    """Base64 fragments that stay the same regardless of the position in a larger blob.

    For each offset k (0..2 bytes before) only the characters whose 6 bits
    come entirely from the secret are reliable.
    """
    cores = set()
    for k in range(3):
        range_start = (8 * k + 5) // 6
        finish = (8 * (k + len(unparsed))) // 6
        for encoder in (base64.b64encode, base64.urlsafe_b64encode):
            core = encoder(b"\x00" * k + unparsed)[range_start:finish]
            if len(core) >= MIN_LENGTH:
                cores.add(core)
    return cores


def _variants(unparsed: bytes) -> set[bytes]:
    variants = {unparsed, unparsed.hex().encode(), unparsed.hex().upper().encode()}
    for safe in (b"", b"/"):
        url = quote_from_bytes(unparsed, safe=safe).encode()
        variants |= {url, url.replace(b"%20", b"+")}
    try:
        text = unparsed.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None:
        for quote in (True, False):
            variants.add(html.escape(text, quote=quote).encode("utf-8"))
        for ascii_ in (True, False):
            json_form = json.dumps(text, ensure_ascii=ascii_)[1:-1].encode("utf-8")
            variants |= {json_form, json_form.replace(b"/", b"\\/")}
    variants |= _base64_cores(unparsed)
    return {v for v in variants if len(v) >= MIN_LENGTH}


_JSON_ESCAPE = re.compile(rb'\\(u[0-9a-fA-F]{4}|["\\/bfnrt])')
_JSON_SIMPLE = {b'"': b'"', b"\\": b"\\", b"/": b"/", b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r",
                 b"t": b"\t"}
_HTML_OPEN = re.compile(rb"&(?:#[0-9]*|#[xX][0-9a-fA-F]*|[A-Za-z][A-Za-z0-9]{0,31})?")
_JSON_OPEN = re.compile(rb"\\(?:u[0-9a-fA-F]{0,3})?$")
MAX_PENDING = 64 * 1024  # longer incomplete encoding at the chunk end: fail closed
STREAM_REASONS = frozenset(("variant_finding", "open_encoding_boundary", "variant_finding_and_encoding_boundary"))


def _json_decoded(payload: bytes) -> bytes:
    def replace(m: re.Match) -> bytes:
        part = m.group(1)
        if part.startswith(b"u"):
            return chr(int(part[1:], 16)).encode("utf-8", "surrogatepass")
        return _JSON_SIMPLE[part]

    return _JSON_ESCAPE.sub(replace, payload)


def _html_decoded(payload: bytes) -> bytes:
    return html.unescape(payload.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")


def _open_percent(payload: bytes) -> int:
    if payload.endswith(b"%"):
        return 1
    if len(payload) >= 2 and payload[-2:-1] == b"%" and payload[-1:] in b"0123456789abcdefABCDEF":
        return 2
    return 0


def _open_html(payload: bytes) -> int:
    range_start = payload.rfind(b"&")
    return len(payload) - range_start if range_start >= 0 and _HTML_OPEN.fullmatch(payload, range_start) else 0


def _open_json(payload: bytes) -> int:
    match = _JSON_OPEN.search(payload)
    if match is None:
        return 0
    before = len(payload[: match.start()]) - len(payload[: match.start()].rstrip(b"\\"))
    return len(payload) - match.start() if before % 2 == 0 else 0


# Views of the data: (name, to withhold at the chunk end, decoding)
_VIEWS = (
    ("raw", lambda d: 0, lambda d: d),
    ("percent_normalized", _open_percent, lambda d: _PERCENT_CODE.sub(lambda m: m.group(0).upper(), d)),
    ("percent", _open_percent, unquote_to_bytes),
    ("percent_plus", _open_percent, lambda d: unquote_to_bytes(d.replace(b"+", b" "))),
    ("html", _open_html, _html_decoded),
    ("json", _open_json, _json_decoded),
)


def _views(payload: bytes) -> list[bytes]:
    return [decode(payload) for _, _, decode in _VIEWS]


class SecretInStream(Exception):
    """Variant match or conservative abort. Carries at most one fixed base identifier."""

    def __init__(self, *, comparison: str | None = None):
        self.comparison = comparison if comparison in STREAM_REASONS else None
        super().__init__()


class StreamChecker:
    """Detects secrets in a byte stream across chunk boundaries and releases only checked bytes.

    Each view decodes continuously; an encoding that is incomplete at the chunk end
    (HTML entity of any length, percent code, JSON escape) is withheld and
    decoded with the next chunk. On the decoded side an overlap of
    (longest variant − 1) bytes is then enough.

    `release(chunk)` returns only bytes that every view has already decoded and checked;
    the withheld remainder is released only by a later call or by `finalize()`.
    A writer therefore never gets unchecked bytes.
    """

    def __init__(self, register: "SecretRegister") -> None:
        self._register = register
        self._overlap = max(register.longest_variant - 1, 0)
        self._open = [b""] * len(_VIEWS)
        self._rest = [b""] * len(_VIEWS)
        self._withheld = b""
        self._reasons: set[str] = set()

    def _comparison(self) -> str | None:
        if len(self._reasons) == 2:
            return "variant_finding_and_encoding_boundary"
        return next(iter(self._reasons), None)

    def _view(self, i: int, payload: bytes, end: bool) -> bool:
        _, withhold, decode = _VIEWS[i]
        payload = self._open[i] + payload
        count = 0 if end else withhold(payload)
        if count > MAX_PENDING:
            self._reasons.add("open_encoding_boundary")
            return True
        done, self._open[i] = (payload[: len(payload) - count], payload[len(payload) - count:]) if count else (payload, b"")
        haystack = self._rest[i] + decode(done)
        self._rest[i] = haystack[-self._overlap:] if self._overlap else b""
        match = any(v in haystack for v in self._register._variants)
        if match:
            self._reasons.add("variant_finding")
        return match

    def check(self, chunk: bytes) -> bool:
        self._reasons.clear()
        if not self._register._variants:
            return False
        # Evaluate all views: keep decoder state and concurrent reasons.
        return any([self._view(i, bytes(chunk), False) for i in range(len(_VIEWS))])

    def finish(self) -> bool:
        self._reasons.clear()
        if not self._register._variants:
            return False
        return any([self._view(i, b"", True) for i in range(len(_VIEWS))])

    def release(self, chunk: bytes) -> bytes:
        """Checks the chunk and returns the checked bytes; raises `SecretInStream` on a match."""
        chunk = bytes(chunk)
        if self.check(chunk):
            raise SecretInStream(comparison=self._comparison())
        self._withheld += chunk
        hold = max(len(open) for open in self._open)
        free = self._withheld[: len(self._withheld) - hold]
        self._withheld = self._withheld[len(free):]
        return free

    def finalize(self) -> bytes:
        """Checks the withheld remainder at the stream end and returns it; raises `SecretInStream`."""
        if self.finish():
            raise SecretInStream(comparison=self._comparison())
        free, self._withheld = self._withheld, b""
        return free


class SecretRegister:
    def __init__(self) -> None:
        self._variants: set[bytes] = set()
        self._count = 0  # grows exactly when `_variants` grows; marks memo entries
        self._memo: dict[bytes, tuple[int, bool]] = {}
        self._memo_bytes = 0

    def remember(self, val: str | bytes) -> None:
        unparsed = val.encode("utf-8") if isinstance(val, str) else bytes(val)
        if not unparsed:
            return
        if len(unparsed) < MIN_LENGTH:
            raise SecretTooShort
        new = _variants(unparsed)
        if not new <= self._variants:
            self._variants |= new
            self._count += 1  # after the variants: no memo entry with an old result carries the new count

    def contains(self, payload: str | bytes) -> bool:
        if not self._variants:
            return False
        unparsed = payload.encode("utf-8", "surrogatepass") if isinstance(payload, str) else bytes(payload)
        count = self._count
        known = self._memo.get(unparsed)
        if known is not None and known[0] == count:
            return known[1]
        result = any(v in view for view in _views(unparsed) for v in self._variants)
        if len(self._memo) >= MEMO_ENTRIES or self._memo_bytes + len(unparsed) > MEMO_BYTES:
            self._memo.clear()
            self._memo_bytes = 0
        if len(unparsed) <= MEMO_BYTES:
            if unparsed not in self._memo:
                self._memo_bytes += len(unparsed)
            self._memo[unparsed] = (count, result)
        return result

    def contains_structure(self, val) -> bool:
        """Checks every key and value of a JSON-like structure before serialization."""
        if isinstance(val, (str, bytes)):
            return self.contains(val)
        if isinstance(val, bool) or val is None:
            return False
        if isinstance(val, (int, float)):
            return self.contains(str(val))
        if isinstance(val, dict):
            return any(self.contains_structure(k) or self.contains_structure(v) for k, v in val.items())
        if isinstance(val, (list, tuple)):
            return any(self.contains_structure(v) for v in val)
        return self.contains(str(val))

    @property
    def longest_variant(self) -> int:
        return max((len(v) for v in self._variants), default=0)

    def stream_checker(self) -> StreamChecker:
        return StreamChecker(self)

    def __len__(self) -> int:
        return self._count
