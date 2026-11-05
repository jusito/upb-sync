"""The fast StreamChecker returns the same results as the previous one (plan secret-check-speed, A).

`ReferenceStreamChecker` is the StreamChecker of main 6529f6d, kept here unchanged as the oracle. Every test
drives both checkers with the same register, chunks and register growth and compares the complete trace:
`release` returns, `finalize`, exceptions with `comparison`, and the `check`/`finish` results (also after a hit).
"""

import base64
import html
import html.entities
import json
import random
import re
from urllib.parse import quote, quote_plus

import pytest

from upb_sync_core.secret import register as module
from upb_sync_core.secret.register import MAX_PENDING, SecretInStream, SecretRegister


class ReferenceStreamChecker:
    """StreamChecker of main 6529f6d (oracle), unchanged apart from the name and the named `_VIEWS` fields."""

    def __init__(self, register: "SecretRegister") -> None:
        self._register = register
        self._overlap = max(register.longest_variant - 1, 0)
        self._open = [b""] * len(module._VIEWS)
        self._rest = [b""] * len(module._VIEWS)
        self._withheld = b""
        self._reasons: set[str] = set()

    def _comparison(self) -> str | None:
        if len(self._reasons) == 2:
            return "variant_finding_and_encoding_boundary"
        return next(iter(self._reasons), None)

    def _view(self, i: int, payload: bytes, end: bool) -> bool:
        withhold, decode = module._VIEWS[i].withhold, module._VIEWS[i].decode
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
        return any([self._view(i, bytes(chunk), False) for i in range(len(module._VIEWS))])

    def finish(self) -> bool:
        self._reasons.clear()
        if not self._register._variants:
            return False
        return any([self._view(i, b"", True) for i in range(len(module._VIEWS))])

    def release(self, chunk: bytes) -> bytes:
        chunk = bytes(chunk)
        if self.check(chunk):
            raise SecretInStream(comparison=self._comparison())
        self._withheld += chunk
        hold = max(len(open) for open in self._open)
        free = self._withheld[: len(self._withheld) - hold]
        self._withheld = self._withheld[len(free):]
        return free

    def finalize(self) -> bytes:
        if self.finish():
            raise SecretInStream(comparison=self._comparison())
        free, self._withheld = self._withheld, b""
        return free


# Driving both checkers


def _register(secrets_) -> SecretRegister:
    r = SecretRegister()
    for s in secrets_:
        r.remember(s)
    return r


def _release_trace(make, secrets_, chunks, growth):
    """`release` per chunk, then `finalize`; growth maps a chunk index to secrets learned before that chunk."""
    register = _register(secrets_)
    checker = make(register)
    trace = []
    try:
        for n, chunk in enumerate(chunks):
            for s in growth.get(n, ()):
                register.remember(s)
            trace.append(("release", checker.release(chunk)))
        for s in growth.get(len(chunks), ()):
            register.remember(s)
        trace.append(("finalize", checker.finalize()))
    except SecretInStream as e:
        trace.append(("raise", e.comparison))
    return trace


def _check_trace(make, secrets_, chunks, growth):
    """`check` per chunk and `finish`, continued after a hit, with the reason of each call."""
    register = _register(secrets_)
    checker = make(register)
    trace = []
    for n, chunk in enumerate(chunks):
        for s in growth.get(n, ()):
            register.remember(s)
        trace.append((checker.check(chunk), checker._comparison()))
    for s in growth.get(len(chunks), ()):
        register.remember(s)
    trace.append((checker.finish(), checker._comparison()))
    return trace


def _fast(register):
    return register.stream_checker()


def _same(secrets_, chunks, growth=None):
    growth = growth or {}
    expected = _release_trace(ReferenceStreamChecker, secrets_, chunks, growth)
    assert _release_trace(_fast, secrets_, chunks, growth) == expected
    assert _check_trace(_fast, secrets_, chunks, growth) == _check_trace(ReferenceStreamChecker, secrets_, chunks, growth)
    return expected


def _hit(trace) -> bool:
    return trace[-1][0] == "raise"


# Encodings of a secret as they can appear in a stream


def _encodings(secret: str) -> dict[str, bytes]:
    b = secret.encode()
    return {
        "raw": b,
        "percent_upper": quote(secret, safe="").encode(),
        "percent_lower": "".join(f"%{c:02x}" for c in b).encode(),
        "percent_all_mixed": "".join(f"%{c:02x}" if i % 2 else f"%{c:02X}" for i, c in enumerate(b)).encode(),
        "percent_plus": quote_plus(secret).encode(),
        "html_escape": html.escape(secret).encode(),
        "html_decimal_padded": "".join(f"&#{ord(z):07d};" for z in secret).encode(),
        "html_hex_no_semicolon": "".join(f"&#x{ord(z):X}" for z in secret).encode() + b" ",
        "html_named": secret.replace("&", "&amp;").replace("<", "&lt").encode(),
        "json_ascii": json.dumps(secret)[1:-1].encode(),
        # characters outside the BMP stay literal: see test_non_bmp_json_surrogate_pair_is_unchanged
        "json_unicode_all": "".join(f"\\u{ord(z):04x}" if ord(z) < 0x10000 else z for z in secret).encode(),
        "json_slash": json.dumps(secret, ensure_ascii=False)[1:-1].replace("/", "\\/").encode(),
        "hex": b.hex().encode(),
        "base64": base64.b64encode(b"xy" + b + b"z"),
        "base64_url": base64.urlsafe_b64encode(b"q" + b),
    }


SECRETS = ["k9Lp2-Qx_v7RtZ0aBcDeFgHiJk", "Pass wort&/+%ä<", "0123456789", "Grüße-ß€😀-x", 'q"\\/<&>+ %ä-y']


def _all_splits(payload: bytes):
    for cut in range(1, len(payload)):
        yield [b"before " + payload[:cut], payload[cut:] + b" after"]


@pytest.mark.parametrize("secret", SECRETS)
@pytest.mark.parametrize("kind", list(_encodings("x")))
def test_every_split_of_every_encoding(secret, kind):
    encoded = _encodings(secret)[kind]
    hits = 0
    for parts in _all_splits(encoded):
        hits += _hit(_same([secret], parts))
    single = [encoded[i:i + 1] for i in range(len(encoded))]
    hits += _hit(_same([secret], single))
    assert hits == len(encoded)  # every split and the byte-wise stream are detected


@pytest.mark.parametrize("kind", list(_encodings("x")))
def test_encoding_inside_large_binary_chunks(kind):
    rng = random.Random(7)
    noise = rng.randbytes(200_000)
    encoded = _encodings(SECRETS[1])[kind]
    stream = noise[:131_000] + encoded + noise[131_000:]
    chunks = [stream[i:i + 65536] for i in range(0, len(stream), 65536)]
    assert _hit(_same(SECRETS[:2], chunks))


def test_overlapping_secrets():
    a, b = "abcdefghij", "fghijklmnop"
    for stream in (b"xx abcdefghijklmnop yy", b"abcdefghi%6Aklmnop", b"&#97;bcdefghij", b"fghijklmno&#112;"):
        for parts in _all_splits(stream):
            assert _hit(_same([a, b], parts)), (stream, parts)


def test_unicode_secret_split_inside_characters():
    secret = SECRETS[3]
    for kind in ("raw", "percent_lower", "html_decimal_padded", "json_unicode_all"):
        encoded = _encodings(secret)[kind]
        for size in (1, 2, 3, 5, 7):
            chunks = [encoded[i:i + size] for i in range(0, len(encoded), size)]
            assert _hit(_same([secret], chunks)), (kind, size)


def test_non_bmp_json_surrogate_pair_is_unchanged():
    """Existing limit of main 6529f6d, kept as is: the json view decodes `\\ud83d\\ude00` per half (surrogatepass),
    so a secret whose non-BMP character appears only as an escaped surrogate pair next to other escaped
    characters is not found. Same result in both checkers."""
    secret = SECRETS[3]
    encoded = "".join(json.dumps(z)[1:-1] if ord(z) >= 0x10000 else f"\\u{ord(z):04x}" for z in secret).encode()
    assert not _hit(_same([secret], [encoded]))


def test_dense_text_without_secret():
    text = b"Text mit &amp; und %41 und &#65; und \\u0041 und a+b " * 3000
    chunks = [text[i:i + 4096] for i in range(0, len(text), 4096)]
    assert not _hit(_same(SECRETS, chunks))


def test_open_encoding_boundary_and_both_reasons():
    boundary = b"&#x" + b"0" * (MAX_PENDING - 3)
    assert _same([SECRETS[0]], [boundary, b"0"])[-1] == ("raise", "open_encoding_boundary")
    both = SECRETS[0].encode() + b" " + boundary + b"0"
    assert _same([SECRETS[0]], [both])[-1] == ("raise", "variant_finding_and_encoding_boundary")


# Register growth mid-stream


def test_longer_secret_learned_mid_stream_present_in_stream():
    short, long_ = "abcd", "a-much-longer-synthetic-secret-value-0123456789"
    for kind in ("raw", "percent_lower", "html_decimal_padded", "json_unicode_all", "base64"):
        encoded = _encodings(long_)[kind]
        for at in range(0, len(encoded) + 1, 3):
            stream = b"head " + encoded[:at], encoded[at:] + b" tail", b"more " + encoded
            for when in range(4):
                _same([short], list(stream), {when: [long_]})


# A short first secret keeps the raw overlap small (longest variant: its hex form, 20 bytes), so a withheld
# `&name` candidate (up to 33 bytes) pushes earlier bytes out of the raw view's overlap.
FIRST = "0123456789"
LATER = "TOKN"  # variants not longer than those of FIRST


def test_shorter_secret_learned_mid_stream_inside_withheld_entity_name():
    """The new variant sits verbatim in a withheld `&name` candidate the raw view has already passed."""
    stream = [b"head &q" + LATER.encode() + b"A" * 25, b"!" + b"y" * 50]
    trace = _same([FIRST], stream, {1: [LATER]})
    assert _hit(trace)


def test_shorter_secret_learned_mid_stream_in_decoded_overlap():
    """The new variant sits in the html view's overlap; the raw view's overlap holds only the withheld candidate."""
    stream = [b"pre " + LATER.encode() + b"&" + b"b" * 30, b"!" + b"z" * 10]
    assert _hit(_same([FIRST], stream, {1: [LATER]}))


def test_check_continued_after_a_hit_reports_the_same():
    """After a hit the html view finds the same bytes again in its overlap, the raw view no longer does."""
    trace = _check_trace(_fast, [LATER], [LATER.encode() + b"&" + b"b" * 25, b"!"], {})
    assert trace == _check_trace(ReferenceStreamChecker, [LATER], [LATER.encode() + b"&" + b"b" * 25, b"!"], {})
    assert [t[0] for t in trace] == [True, True, False]


def _one_byte_encoded(v: bytes, k: int) -> list[bytes]:
    """v with byte k encoded in each decoded view's syntax (only where the view decodes it back to v)."""
    forms = [b"%%%02X" % v[k], b"%%%02x" % v[k]]
    if v[k] < 0x80:
        forms += [b"&#%d;" % v[k], b"\\u%04x" % v[k]]
    return [v[:k] + f + v[k + 1:] for f in forms]


def test_every_variant_with_one_encoded_byte_at_the_window_edges():
    """A finding that touches a changed byte only with its first or last byte, for every variant incl. the longest."""
    rng = random.Random(11)
    register = _register([FIRST, SECRETS[1]])
    variants = sorted(register._variants, key=len)
    noise = bytes(b for b in rng.randbytes(3000) if b not in b"%&\\")
    hits = 0
    for v in variants:
        for k in sorted({0, 1, len(v) // 2, len(v) - 2, len(v) - 1}):
            for encoded in _one_byte_encoded(v, k):
                hits += _hit(_same([FIRST, SECRETS[1]], [noise[:1500] + encoded + noise[1500:]]))
    assert hits > 5 * len(variants)


def test_secret_learned_before_the_first_chunk_and_on_an_empty_register():
    chunks = [b"abc " + SECRETS[2].encode(), b" tail"]
    assert _hit(_same([SECRETS[0]], chunks, {0: [SECRETS[2]]}))
    assert _hit(_same([], chunks, {1: [SECRETS[2]]})) is False  # bytes before the first variant are not rechecked


# Decoding pieces of the fast checker


def test_all_html5_entity_names_start_with_two_ascii_letters():
    assert all(re.match(r"[A-Za-z]{2}", name) for name in html.entities.html5)


@pytest.mark.parametrize("i", [1, 2, 4, 5])
def test_site_decoding_equals_view_decoding(i):
    rng = random.Random(100 + i)
    alphabet = b"&#;%xX0123456789aAfFltgampnbsp\\u\"/bnrt+ \xc3\xa4\xff\x80"
    sites = module._VIEWS[i].sites
    for _ in range(20_000):
        payload = bytes(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        decoded, spans = sites(payload)
        assert decoded == module._VIEWS[i].decode(payload), payload
        changed = [False] * len(decoded)
        for a, b in spans:
            assert 0 <= a <= b <= len(decoded)
            changed[a:b] = [True] * (b - a)
        # outside the spans the decoded bytes are the raw bytes in order
        assert bytes(c for c, f in zip(decoded, changed) if not f) in _subsequences_of(payload)


def _subsequences_of(payload: bytes):
    class Contains:
        def __contains__(self, part):
            it = iter(payload)
            return all(c in it for c in part)
    return Contains()


def test_html_view_decodes_only_entity_segments(monkeypatch):
    lengths = []
    decoded = module._html_decoded

    def spy(payload):
        lengths.append(len(payload))
        return decoded(payload)

    monkeypatch.setattr(module, "_html_decoded", spy)
    payload = b"x" * 60_000 + b"&amp;" + b"y" * 5_000
    checker = _register([SECRETS[0]]).stream_checker()
    assert checker.release(payload) + checker.finalize() == payload
    assert lengths and max(lengths) < 6_000


# Differential fuzz


def _fragment(rng: random.Random, secrets_) -> bytes:
    roll = rng.random()
    if roll < 0.35:
        return rng.randbytes(rng.choice([1, 5, 50, 500, 5000]))
    if roll < 0.55:
        return bytes(rng.choice(b"&#%;\\u0041xXamplt+ /\"") for _ in range(rng.randint(1, 40)))
    secret = rng.choice(secrets_)
    encoded = rng.choice(list(_encodings(secret).values()))
    if roll < 0.7:  # near miss: one byte dropped or changed
        cut = rng.randrange(len(encoded))
        return encoded[:cut] + (b"" if rng.random() < 0.5 else b"\x00") + encoded[cut + 1:]
    return encoded


def _secret(rng: random.Random) -> str:
    alphabet = rng.choice(["abcdefghijklmnopqrstuvwxyz0123456789", "0123456789abcdef", "äöü€😀ßAb&/ +%<\"\\",
                           "ABCxyz-_.~&;#"])
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(4, 30)))


def _chunks(rng: random.Random, stream: bytes) -> list[bytes]:
    chunks, i = [], 0
    while i < len(stream):
        size = rng.choice([1, 2, 3, 7, 16, 64, 333, 4096, 65536])
        chunks.append(stream[i:i + size])
        i += size
    return chunks


FUZZ_SEEDS = range(1, 9)
FUZZ_ROUNDS = 400


@pytest.mark.parametrize("seed", FUZZ_SEEDS)
def test_differential_fuzz(seed):
    rng = random.Random(seed)
    hits = grown = grown_hits = 0
    for _ in range(FUZZ_ROUNDS):
        secrets_ = [_secret(rng) for _ in range(rng.randint(1, 4))]
        late = [_secret(rng)] if rng.random() < 0.35 else []
        pool = secrets_ + late
        absent = rng.random() < 0.35
        stream = b"".join(_fragment(rng, pool) if not absent else rng.randbytes(rng.randint(1, 300))
                          for _ in range(rng.randint(1, 8)))
        chunks = _chunks(rng, stream)
        growth = {rng.randint(0, len(chunks)): late} if late else {}
        trace = _same(secrets_, chunks, growth)
        hits += _hit(trace)
        grown += bool(late)
        grown_hits += bool(late) and _hit(trace)
    assert hits > FUZZ_ROUNDS // 5
    assert grown_hits > 10
    print(f"seed {seed}: {FUZZ_ROUNDS} rounds, {hits} with a hit, {grown} with growth ({grown_hits} hits), 0 mismatches")


# The register grows during a call (review round 1, SCS-R1): another thread may call remember() between views.

FIRST_ = "first-secret-abcdef"
LATE_ = "late-learned-token-123"


def _grow_between_views(make, view_index, chunks, paused=False):
    """Release the chunks; just before view `view_index` of the first call the register learns LATE_.

    paused: `remember()` is preempted between replacing the variant set and counting it (review round 2, SCS-R6);
    the count follows only after the call has returned.
    """
    register = _register([FIRST_])
    checker = make(register)
    original = checker._view

    def view(i, payload, end):
        if i == view_index and LATE_.encode() not in register._variants:
            if paused:
                register._variants = register._variants | module._variants(LATE_.encode())
            else:
                register.remember(LATE_)
        return original(i, payload, end)

    checker._view = view
    released = b""
    try:
        for chunk in chunks:
            released += checker.release(chunk)
            if paused and len(register) == 1 and LATE_.encode() in register._variants:
                register._count += 1  # second half of remember()
        released += checker.finalize()
    except SecretInStream as e:
        return released, e.comparison
    return released, None


@pytest.mark.parametrize("paused", [False, True], ids=["remember", "paused_remember"])
@pytest.mark.parametrize("view_index", range(6))
@pytest.mark.parametrize("encoded", [LATE_.encode(), "".join(f"%{b:02x}" for b in LATE_.encode()).encode(),
                                     "".join(f"&#{b};" for b in LATE_.encode()).encode(),
                                     "".join(f"\\u{b:04x}" for b in LATE_.encode()).encode()],
                         ids=["raw", "percent", "html", "json"])
def test_growth_between_views_is_caught_at_least_like_before(view_index, encoded, paused):
    """Fail closed: the fast checker finds everything the previous one finds, wherever the growth lands."""
    noise = bytes(b for b in random.Random(1).randbytes(3000) if b not in b"%&\\+")
    chunks = [b"head " + noise + encoded + b" tail"]
    before = _grow_between_views(ReferenceStreamChecker, view_index, chunks, paused)
    after = _grow_between_views(_fast, view_index, chunks, paused)
    assert after == (b"", "variant_finding")  # caught in the call during which the register grew
    assert len(before[0]) >= len(after[0])  # the previous checker releases at least as much (here: later views only)


def test_set_changed_between_calls_without_count_is_caught_like_before():
    """SCS-R6 across calls: the set changed, the count has not followed yet; the next call must search fully."""
    stream = [b"pre " + LATER.encode() + b"&" + b"b" * 30, b"!" + b"z" * 10]
    results = []
    for make in (ReferenceStreamChecker, _fast):
        register = _register([FIRST])
        checker = make(register)
        trace = [checker.release(stream[0])]
        register._variants = register._variants | module._variants(LATER.encode())  # first half of remember()
        try:
            trace.append(checker.release(stream[1]))
        except SecretInStream as e:
            trace.append(e.comparison)
        results.append(trace)
    assert results[0] == results[1]
    assert results[1][-1] == "variant_finding"
