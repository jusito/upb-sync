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
import threading
import weakref
from collections.abc import Callable
from contextlib import contextmanager
from typing import NamedTuple
from urllib.parse import quote_from_bytes, unquote_to_bytes

MIN_LENGTH = 4
MEMO_ENTRIES = 100_000  # bound of the `contains` memo; it is emptied when full
MEMO_BYTES = 32 * 1024 * 1024  # bound of the remembered payload bytes; a payload above 1/32 of it is not remembered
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


# An escaped surrogate pair (D800-DBFF directly followed by DC00-DFFF, any case of the hex digits) is one
# character, like `json.loads`; any other surrogate escape still decodes on its own with `surrogatepass`
# (plan json-surrogate-check).
_JSON_ESCAPE = re.compile(rb'\\(u[dD][89abAB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}'
                          rb'|u[0-9a-fA-F]{4}|["\\/bfnrt])')
_JSON_SIMPLE = {b'"': b'"', b"\\": b"\\", b"/": b"/", b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r",
                 b"t": b"\t"}
_HTML_OPEN = re.compile(rb"&(?:#[0-9]*|#[xX][0-9a-fA-F]*|[A-Za-z][A-Za-z0-9]{0,31})?")
_JSON_OPEN = re.compile(rb"\\(?:u[0-9a-fA-F]{0,3})?\Z")
_JSON_PAIR_START = re.compile(rb"\\u[dD][89abAB][0-9a-fA-F]{2}\Z")
MAX_PENDING = 64 * 1024  # longer incomplete encoding at the chunk end: fail closed
STREAM_REASONS = frozenset(("variant_finding", "open_encoding_boundary", "variant_finding_and_encoding_boundary"))


def _json_replacement(part: bytes) -> bytes:
    if len(part) > 5:  # surrogate pair: `u`, D800-DBFF, backslash, `u`, DC00-DFFF
        first, second = int(part[1:5], 16), int(part[7:], 16)
        return chr(0x10000 + ((first - 0xD800) << 10) + (second - 0xDC00)).encode("utf-8")
    if part.startswith(b"u"):
        return chr(int(part[1:], 16)).encode("utf-8", "surrogatepass")
    return _JSON_SIMPLE[part]


def _json_decoded(payload: bytes) -> bytes:
    return _JSON_ESCAPE.sub(lambda m: _json_replacement(m.group(1)), payload)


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


def _escape_at(payload: bytes, match: re.Match | None) -> bool:
    """The match starts a JSON escape: an even number of backslashes precedes it."""
    if match is None:
        return False
    return (match.start() - len(payload[: match.start()].rstrip(b"\\"))) % 2 == 0


def _open_json(payload: bytes) -> int:
    """An incomplete escape at the end, together with a complete D800-DBFF escape right before it (or at the end),
    so that a surrogate pair split across chunks is decoded as one character."""
    match = _JSON_OPEN.search(payload)
    count = len(payload) - match.start() if _escape_at(payload, match) else 0
    end = len(payload) - count
    return count + 6 if _escape_at(payload, _JSON_PAIR_START.search(payload, max(0, end - 6), end)) else count


# Site decoders: the same result as the view's decoding plus the spans of the decoded output that differ from
# the input bytes. Outside the spans the output is the input, byte for byte and in order.

_HTML_CANDIDATE = re.compile(rb"&(?:#[0-9]|#[xX][0-9a-fA-F]|[A-Za-z]{2})")


def _sites_percent_normalized(done: bytes) -> tuple[bytes, list[tuple[int, int]]]:
    out, spans, last = [], [], 0
    for m in _PERCENT_CODE.finditer(done):
        code = m.group()
        if code.upper() != code:
            out += (done[last:m.start()], code.upper())
            spans.append((m.start(), m.end()))
            last = m.end()
    if not spans:
        return done, spans
    out.append(done[last:])
    return b"".join(out), spans


def _sites_percent(done: bytes) -> tuple[bytes, list[tuple[int, int]]]:
    out, spans, last, pos = [], [], 0, 0
    for m in _PERCENT_CODE.finditer(done):
        start = m.start()
        out += (done[last:start], bytes.fromhex(m.group()[1:].decode("ascii")))
        pos += start - last
        spans.append((pos, pos + 1))
        pos += 1
        last = m.end()
    if not spans:
        return done, spans
    out.append(done[last:])
    return b"".join(out), spans


def _sites_html(done: bytes) -> tuple[bytes, list[tuple[int, int]]]:
    """`html.unescape` replaces only matches that start at `&` and contain no further `&`, and every entity name
    starts with two ASCII letters: decoding the segments from such a candidate to the next `&` is enough."""
    out, spans, last, pos = [], [], 0, 0
    for m in _HTML_CANDIDATE.finditer(done):
        start = m.start()
        end = done.find(b"&", start + 1)
        end = len(done) if end < 0 else end
        segment = done[start:end]
        decoded = _html_decoded(segment)
        if decoded == segment:
            continue
        out += (done[last:start], decoded)
        pos += start - last
        spans.append((pos, pos + len(decoded)))
        pos += len(decoded)
        last = end
    if not spans:
        return done, spans
    out.append(done[last:])
    return b"".join(out), spans


def _sites_json(done: bytes) -> tuple[bytes, list[tuple[int, int]]]:
    out, spans, last, pos = [], [], 0, 0
    for m in _JSON_ESCAPE.finditer(done):
        start = m.start()
        decoded = _json_replacement(m.group(1))
        out += (done[last:start], decoded)
        pos += start - last
        spans.append((pos, pos + len(decoded)))
        pos += len(decoded)
        last = m.end()
    if not spans:
        return done, spans
    out.append(done[last:])
    return b"".join(out), spans


DENSE = 128  # more than one trigger per DENSE bytes: search the whole view, cheaper than many windows

# How StreamChecker searches a view (plan secret-check-speed, A)
SEARCH_ALL = "all"  # the whole view for every variant (raw: the reference for every unchanged byte)
SEARCH_SPACED = "spaced"  # the whole view for variants with a space (percent_plus: percent apart from `+` → space)
SEARCH_WINDOWS = "windows"  # only around bytes the decoding changed, found by `sites`; starts with `trigger`


class _View(NamedTuple):
    name: str
    withhold: Callable[[bytes], int]  # bytes to withhold at the chunk end
    decode: Callable[[bytes], bytes]
    search: str = SEARCH_WINDOWS
    sites: Callable[[bytes], tuple[bytes, list[tuple[int, int]]]] | None = None
    trigger: bytes = b""


# Views of the data
_VIEWS = (
    _View("raw", lambda d: 0, lambda d: d, SEARCH_ALL),
    _View("percent_normalized", _open_percent, lambda d: _PERCENT_CODE.sub(lambda m: m.group(0).upper(), d),
          sites=_sites_percent_normalized, trigger=b"%"),
    _View("percent", _open_percent, unquote_to_bytes, sites=_sites_percent, trigger=b"%"),
    _View("percent_plus", _open_percent, lambda d: unquote_to_bytes(d.replace(b"+", b" ")), SEARCH_SPACED),
    _View("html", _open_html, _html_decoded, sites=_sites_html, trigger=b"&"),
    _View("json", _open_json, _json_decoded, sites=_sites_json, trigger=b"\\"),
)


def _views(payload: bytes) -> list[bytes]:
    return [view.decode(payload) for view in _VIEWS]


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

    Search (plan secret-check-speed, A): a decoded view differs from the stream only where its decoding
    changed bytes. A finding that touches no changed byte consists of stream bytes that the raw view has
    searched in the same or an earlier call, under the same variants, and reported there. So the decoded
    views search only windows of ± (longest variant − 1) bytes around changed bytes (and the changed prefix
    of the overlap); percent_plus differs from percent only by `+` → space and searches the variants with a
    space. This gives the same result per call as a full search of every view, as long as the register has
    not grown since the checker was created and no call has found anything yet. Otherwise, and for dense
    encodings, every view is searched fully as before. Withheld bytes, overlap, results and reasons are
    unchanged.

    Precondition of the windowed search: it uses the variant set the checker was created with. The register
    replaces that set when it grows and never changes it in place, so its identity shows a growth even before
    the register's count follows. A call that starts with another set searches fully, from then on. A call
    whose set changes before its end (`remember()` in another thread) searches every view of that call again
    with the set at its end and searches fully from then on; it then finds at least what the previous checker
    finds in that call (fail closed). A set that changes only after that end counts as a growth before the
    next call.
    """

    def __init__(self, register: "SecretRegister") -> None:
        self._register = register
        self._variants = register._variants  # the set the windowed search relies on (replaced on growth)
        self._overlap = max(max((len(v) for v in self._variants), default=0) - 1, 0)
        self._open = [b""] * len(_VIEWS)
        self._rest = [b""] * len(_VIEWS)
        self._withheld = b""
        self._reasons: set[str] = set()
        self._full = False  # search every view fully from now on
        self._changed = [0] * len(_VIEWS)  # length of the overlap prefix that may differ from the stream
        self._spaced = [v for v in self._variants if b" " in v]
        self._searched: list[bytes] = []  # views searched by windows in the current call

    def _comparison(self) -> str | None:
        if len(self._reasons) == 2:
            return "variant_finding_and_encoding_boundary"
        return next(iter(self._reasons), None)

    def _view(self, i: int, payload: bytes, end: bool) -> bool:
        view = _VIEWS[i]
        payload = self._open[i] + payload
        count = 0 if end else view.withhold(payload)
        if count > MAX_PENDING:
            self._reasons.add("open_encoding_boundary")
            return True
        done, self._open[i] = (payload[: len(payload) - count], payload[len(payload) - count:]) if count else (payload, b"")
        if self._full:
            haystack = self._rest[i] + view.decode(done)
            match = any(v in haystack for v in self._register._variants)
        else:
            haystack, match = self._search(i, view, done)
            self._searched.append(haystack)
        self._rest[i] = haystack[-self._overlap:] if self._overlap else b""
        if match:
            self._reasons.add("variant_finding")
        return match

    def _search(self, i: int, view: _View, done: bytes) -> tuple[bytes, bool]:
        """Windowed search of one view; also tracks the changed prefix of the next overlap."""
        variants = self._variants
        rest = self._rest[i]
        changed_end = 0
        if view.search == SEARCH_ALL:
            haystack = rest + view.decode(done)
            match = any(v in haystack for v in variants)
        elif view.search == SEARCH_SPACED:
            haystack = rest + view.decode(done)
            match = any(v in haystack for v in self._spaced)
        elif done.count(view.trigger) * DENSE > len(done) + DENSE:
            haystack = rest + view.decode(done)
            match = any(v in haystack for v in variants)
            changed_end = len(haystack)
        else:
            decoded, spans = view.sites(done)
            haystack = rest + decoded
            margin, windows = self._overlap, []
            for a, b in [(0, self._changed[i])] + [(a + len(rest), b + len(rest)) for a, b in spans]:
                if b <= 0:
                    continue
                changed_end = b
                a, b = max(0, a - margin), min(len(haystack), b + margin)
                if windows and a <= windows[-1][1]:
                    windows[-1][1] = max(windows[-1][1], b)
                else:
                    windows.append([a, b])
            match = any(v in haystack[a:b] for a, b in windows for v in variants)
        kept = min(self._overlap, len(haystack))
        self._changed[i] = max(0, changed_end - (len(haystack) - kept))
        return haystack, match

    def _run(self, chunk: bytes, end: bool) -> bool:
        self._reasons.clear()
        if not self._register._variants:
            return False
        if self._register._variants is not self._variants:
            self._full = True  # bytes the raw view searched earlier were not searched for the new variants
        self._searched = []
        # Evaluate all views: keep decoder state and concurrent reasons.
        match = any([self._view(i, chunk, end) for i in range(len(_VIEWS))])
        variants = self._register._variants
        if self._searched and variants is not self._variants:
            # the register grew during this call: search its views again under the current variants
            self._full = True
            if any(v in haystack for haystack in self._searched for v in variants):
                self._reasons.add("variant_finding")
                match = True
        self._searched = []
        if match:
            self._full = True  # the raw view will not report its earlier findings again
        return match

    def check(self, chunk: bytes) -> bool:
        return self._run(bytes(chunk), False)

    def finish(self) -> bool:
        return self._run(b"", True)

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

    def unchanged(self) -> bool:
        """The register has not grown since this checker was created: everything it released is checked under the
        current variants (plan download-passes §3.1, D180)."""
        return self._register._variants is self._variants

    @contextmanager
    def held(self):
        """`unchanged()` under the register lock, which `remember()` takes to replace the set: while the block runs,
        no secret can be added. Hold it only for one write or one rename, never call `remember()` inside."""
        with self._register._lock:
            yield self.unchanged()


class SecretRegister:
    def __init__(self) -> None:
        self._variants: set[bytes] = set()
        self._count = 0  # learned secrets with new variants (`len`)
        # payload → (weak reference to the variant set the result belongs to, result). The set is replaced on
        # growth, never changed; a weak reference keeps no old set alive and never points to a later one.
        self._memo: dict[bytes, tuple[weakref.ref, bool]] = {}
        self._memo_bytes = 0
        self._lock = threading.Lock()  # remember() and memo writes; readers take a reference to `_variants`

    def remember(self, val: str | bytes) -> None:
        """Learns a secret given as str (UTF-8) or bytes; anything else raises TypeError without a value.

        Bytes are for byte secrets only: one that is not UTF-8 is not found in an escaped surrogate pair of the
        json view (plan json-surrogate-check). All callers outside the tests pass str.
        """
        if not isinstance(val, (str, bytes)):
            raise TypeError("secret must be str or bytes")
        unparsed = val.encode("utf-8") if isinstance(val, str) else val
        if not unparsed:
            return
        if len(unparsed) < MIN_LENGTH:
            raise SecretTooShort
        new = _variants(unparsed)
        with self._lock:
            if not new <= self._variants:
                # a new set, never changed in place: a reader keeps iterating its own reference, and the identity
                # of the set marks the register state (memo, StreamChecker)
                self._variants = self._variants | new
                self._memo.clear()  # entries of the old set no longer count
                self._memo_bytes = 0
                self._count += 1

    def contains(self, payload: str | bytes) -> bool:
        if not self._variants:
            return False
        unparsed = payload.encode("utf-8", "surrogatepass") if isinstance(payload, str) else bytes(payload)
        known = self._memo.get(unparsed)
        variants = self._variants
        if known is not None and known[0]() is variants:
            return known[1]
        views = _views(unparsed)
        while True:
            result = any(v in view for view in views for v in variants)
            if self._variants is variants:
                break
            if result:
                return True  # a later set contains the earlier one
            variants = self._variants  # the register grew during the check: check again with the new set
        if len(unparsed) * 32 > MEMO_BYTES or not self._lock.acquire(blocking=False):
            return result  # too large to remember, or a writer holds the lock: do not wait for it
        try:
            if self._variants is not variants:
                return result  # grown since the check: the result belongs to an old set
            if len(self._memo) >= MEMO_ENTRIES or self._memo_bytes + len(unparsed) > MEMO_BYTES:
                self._memo.clear()
                self._memo_bytes = 0
            if unparsed not in self._memo:
                self._memo_bytes += len(unparsed)
            self._memo[unparsed] = (weakref.ref(variants), result)
        finally:
            self._lock.release()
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
