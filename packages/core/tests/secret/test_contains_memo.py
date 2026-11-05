"""SecretRegister.contains remembers results until the register learns a new variant (plan secret-check-speed, C)."""

import gc
import inspect
import random
import sys
import threading
import weakref

import pytest

from upb_sync_core.secret import register as module
from upb_sync_core.secret.register import SecretRegister

SECRET = "synthetic-memo-secret-&/ ä"
LATER = "later-learned-value-42"


def _reference(register: SecretRegister, payload) -> bool:
    """`contains` before the memo: every view against every variant."""
    if not register._variants:
        return False
    unparsed = payload.encode("utf-8", "surrogatepass") if isinstance(payload, str) else bytes(payload)
    return any(v in view for view in module._views(unparsed) for v in register._variants)


@pytest.fixture
def decodes(monkeypatch):
    calls = []
    views = module._views

    def counting(payload):
        calls.append(payload)
        return views(payload)

    monkeypatch.setattr(module, "_views", counting)
    return calls


def _register(*values) -> SecretRegister:
    r = SecretRegister()
    for v in values:
        r.remember(v)
    return r


def test_same_payload_is_decoded_once(decodes):
    r = _register(SECRET)
    assert r.contains("harmless value") is False
    assert r.contains("harmless value") is False
    assert r.contains(b"harmless value") is False
    assert r.contains("x " + SECRET) is True
    assert r.contains("x " + SECRET) is True
    assert len(decodes) == 2


def test_structure_save_twice_decodes_each_string_once(decodes):
    r = _register(SECRET)
    payload = {"files": [{"path": f"data/k/{n}.pdf", "size": n} for n in range(50)]}
    assert r.contains_structure(payload) is False
    first = len(decodes)
    assert r.contains_structure(payload) is False
    assert len(decodes) == first


def test_new_secret_invalidates_cached_negative(decodes):
    r = _register(SECRET)
    payload = {"name": "prefix " + LATER + " suffix"}
    assert r.contains_structure(payload) is False
    assert r.contains("prefix " + LATER + " suffix") is False
    r.remember(LATER)
    assert r.contains_structure(payload) is True
    assert r.contains("prefix " + LATER + " suffix") is True


def test_known_secret_again_keeps_the_memo(decodes):
    r = _register(SECRET)
    assert r.contains("harmless value") is False
    r.remember(SECRET)  # no new variant
    assert r.contains("harmless value") is False
    assert len(decodes) == 1


def test_memo_is_bounded(monkeypatch):
    monkeypatch.setattr(module, "MEMO_ENTRIES", 10)
    monkeypatch.setattr(module, "MEMO_BYTES", 1000)
    r = _register(SECRET)
    for n in range(100):
        assert r.contains(f"value {n}") is False
        assert len(r._memo) <= 10
    for n in range(20):
        assert r.contains(str(n) * 200) is False
        assert sum(len(k) for k in r._memo) <= 1000


def test_same_results_as_without_memo():
    rng = random.Random(4711)
    secrets_ = [f"memo-{rng.getrandbits(64):016x}", "Pass wort&/+%ä", "1234567890", LATER]
    pool = []
    for s in secrets_:
        b = s.encode()
        pool += [s, b.hex(), "%" + "%".join(f"{c:02x}" for c in b), "".join(f"&#{c};" for c in s), s[:-1], s[1:]]
    pool += ["harmless", "data/Kurs/Blatt 1.pdf", "&amp;", "%2F", "\\u0041", ""]
    r = SecretRegister()
    checked = found = 0
    for step in range(3000):
        if step % 600 == 599 and step // 600 < len(secrets_):
            r.remember(secrets_[step // 600])
        parts = [rng.choice(pool) for _ in range(rng.randint(1, 3))]
        payload = rng.choice(["", " ", "x"]).join(parts)
        if rng.random() < 0.3:
            payload = payload.encode()
        result = r.contains(payload)
        assert result is _reference(r, payload), payload
        checked += 1
        found += result
    assert checked == 3000
    assert 300 < found < 2700


def test_oversized_payload_keeps_the_memo(monkeypatch, decodes):
    """Review round 1, SCS-R3: a payload too large for the memo is checked without emptying the memo."""
    monkeypatch.setattr(module, "MEMO_BYTES", 1000)
    r = _register(SECRET)
    for n in range(5):
        assert r.contains(f"value {n}") is False
    assert r.contains("x" * 2000) is False
    assert r.contains("x" * 2000) is False
    first = len(decodes)
    for n in range(5):
        assert r.contains(f"value {n}") is False
    assert len(decodes) == first
    assert sum(len(k) for k in r._memo) == r._memo_bytes


class _GrowingView:
    """A view whose comparisons let the register learn LATER, as a concurrent `remember()` would."""

    def __init__(self, register, view):
        self.register, self.view = register, view

    def __contains__(self, variant):
        self.register.remember(LATER)
        return variant in self.view


def test_contains_while_the_register_grows(monkeypatch):
    """Review round 1, SCS-R4: no "Set changed size during iteration"; review round 3, SCS-R8: a secret learned
    during the check is found, as by the previous `contains`."""
    r = _register(SECRET)
    views = module._views
    monkeypatch.setattr(module, "_views", lambda payload: [_GrowingView(r, v) for v in views(payload)])
    payload = "x " + LATER + " y"
    assert r.contains(payload) is True
    monkeypatch.setattr(module, "_views", views)
    assert r.contains(payload) is True


def test_contains_under_concurrent_remember_stress():
    """Readers in three threads, one writer: no exception, and a secret is found once remember() returned."""
    switch = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    errors, stale = [], []
    try:
        for round_ in range(30):
            r = _register(SECRET)
            values = [f"late-{round_}-{i}-{random.Random(round_ * 100 + i).getrandbits(40):x}" for i in range(15)]
            payloads = [("pad " * (i * 37 % 400) + v + " tail").encode() for i, v in enumerate(values)]
            learned = [threading.Event() for _ in values]
            stop = threading.Event()

            def reader():
                while not stop.is_set():
                    for i, p in enumerate(payloads):
                        known = learned[i].is_set()
                        try:
                            found = r.contains(p)
                        except RuntimeError as e:
                            errors.append(str(e))
                            continue
                        if known and not found:
                            stale.append(i)

            def writer():
                for i, v in enumerate(values):
                    r.remember(v)
                    learned[i].set()

            readers = [threading.Thread(target=reader) for _ in range(3)]
            for t in readers:
                t.start()
            w = threading.Thread(target=writer)
            w.start()
            w.join()
            stop.set()
            for t in readers:
                t.join()
            stale += [i for i, p in enumerate(payloads) if not r.contains(p)]
    finally:
        sys.setswitchinterval(switch)
    assert errors == []
    assert stale == []


# Review round 3 (SCS-R7, SCS-R8): a writer thread and a reader thread, ordered by events (deterministic).


def _pause_remember_after_publishing(published: threading.Event, resume: threading.Event):
    """Trace function that stops `remember()` after it replaced the variant set, before it counts it."""
    lines, first = inspect.getsourcelines(SecretRegister.remember)
    count_line = first + next(n for n, line in enumerate(lines) if "self._count += 1" in line)

    def tracer(frame, event, arg):
        if frame.f_code is SecretRegister.remember.__code__ and event == "line" and frame.f_lineno == count_line:
            published.set()
            assert resume.wait(10)
        return tracer

    return tracer


def test_cached_negative_is_not_used_while_remember_is_paused():
    """SCS-R7: the new variants are published, the count not yet; a cached False must not hide the secret."""
    r = _register(SECRET)
    payload = "prefix " + LATER + " suffix"
    assert r.contains(payload) is False  # now in the memo
    published, resume = threading.Event(), threading.Event()
    tracer = _pause_remember_after_publishing(published, resume)

    def writer():
        sys.settrace(tracer)
        r.remember(LATER)

    t = threading.Thread(target=writer)
    t.start()
    try:
        assert published.wait(10)
        assert LATER.encode() in r._variants
        assert r.contains(payload) is True
        assert _reference(r, payload) is True
    finally:
        resume.set()
        t.join()
    assert r.contains(payload) is True


@pytest.mark.parametrize("oversized", [False, True], ids=["memo", "oversized"])
def test_secret_learned_during_decoding_is_found(monkeypatch, oversized):
    """SCS-R8: remember() of a contained secret completes in another thread while the payload is decoded."""
    if oversized:
        monkeypatch.setattr(module, "MEMO_BYTES", 32)
    r = _register(SECRET)
    payload = "prefix " + LATER + " suffix"
    views = module._views
    entered, done = threading.Event(), threading.Event()

    def decoding(unparsed):
        entered.set()
        assert done.wait(10)
        return views(unparsed)

    def writer():
        assert entered.wait(10)
        r.remember(LATER)
        done.set()

    monkeypatch.setattr(module, "_views", decoding)
    t = threading.Thread(target=writer)
    t.start()
    try:
        assert r.contains(payload) is True
    finally:
        done.set()
        t.join()
    monkeypatch.setattr(module, "_views", views)
    assert r.contains(payload) is True


def test_repeated_growth_keeps_no_old_variant_sets():
    """Review round 4, SCS-R9: memo entries keep no historical variant set alive."""
    r = SecretRegister()
    published = []
    for i in range(300):
        r.remember(f"synthetic-token-{i:08d}-abcdefghijklmnop")
        published.append(weakref.ref(r._variants))
        assert r.contains(f"safe-payload-{i:08d}") is False
        assert r.contains(f"x synthetic-token-{i:08d}-abcdefghijklmnop") is True
    gc.collect()
    assert sum(ref() is not None for ref in published) == 1  # only the current set


def test_growth_removes_the_memo_entries():
    """Review round 4, SCS-R9: entries of an older register state are dropped when the register grows."""
    r = _register(SECRET)
    assert r.contains("harmless value") is False
    assert len(r._memo) == 1
    r.remember(SECRET)  # no new variant: the memo stays
    assert len(r._memo) == 1
    r.remember(LATER)
    assert r._memo == {}
    assert r._memo_bytes == 0
