#!/usr/bin/env python3
"""Measure the secret check on synthetic data: stream throughput and state saves.

Usage:
  uv run --offline --no-sync --no-env-file python -B scripts/dev/time_secret_check.py [--mb 64] [--entries 100,1000,5000]

All secrets and payloads are generated from a fixed seed; nothing touches the network.
Prints MB/s of StreamChecker.release (random bytes and dense text, 64 KiB chunks, 12 secrets)
and the wall time of state.save for a first save and for later saves that each add one new file.
"""

import argparse
import io
import random
import string
import tempfile
import time
from pathlib import Path

from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.storage import state
from upb_sync_core.storage.storage import Storage

CHUNK = 64 * 1024
SEED = 20261105


def synthetic_register(rng: random.Random) -> SecretRegister:
    """12 synthetic secrets: cookie-like values, sesskeys, hex tokens and a password with `&`, `/` and space."""
    alnum = string.ascii_letters + string.digits

    def choose(alphabet, n):
        return "".join(rng.choice(alphabet) for _ in range(n))

    values = [choose(alnum, 26) for _ in range(4)]
    values += [choose("0123456789abcdef", 10) for _ in range(2)]
    values += [choose("0123456789abcdef", 32) for _ in range(3)]
    values += [choose("0123456789abcdef", 40) for _ in range(2)]
    values.append(choose(alnum, 6) + "&/ " + choose(alnum, 6))
    register = SecretRegister()
    for v in values:
        register.remember(v)
    return register


def stream_mb_per_second(register: SecretRegister, payload: bytes) -> float:
    checker = register.stream_checker()
    start = time.monotonic()
    for i in range(0, len(payload), CHUNK):
        checker.release(payload[i:i + CHUNK])
    checker.finalize()
    return len(payload) / 1e6 / (time.monotonic() - start)


def dense_text(rng: random.Random, size: int) -> bytes:
    words = [b"Text", b"&amp;", b"%41", b"&#65;", b"\\u0041", b"a+b", b"\\n", b"&lt;p&gt;", b"%2f", b"und"]
    out = bytearray()
    while len(out) < size:
        out += rng.choice(words) + b" "
    return bytes(out[:size])


def entry(n: int) -> state.FileEntry:
    return state.FileEntry(
        source_path=f"https://panda.example.org/pluginfile.php/{1000 + n}/mod_resource/content/1/Blatt-{n:05d}.pdf",
        etag=f'"{n:08x}-5f3a"', size=100_000 + n, last_modified="Wed, 05 Nov 2026 10:00:00 GMT",
        sha256=f"{n:064x}", local_path=f"data/Kurs-{n % 40:02d}/Uebung/Blatt-{n:05d}.pdf")


def save_times(register: SecretRegister, entries: int, added: int = 3) -> tuple[float, list[float]]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("data", "submissions", "state", "logs"):
            (root / name).mkdir()
        log = Log.open_in(root / "logs", register, strict=True, stderr=io.StringIO())
        try:
            storage = Storage(root, register, log)
            current = state.State(files=[entry(n) for n in range(entries)])
            start = time.monotonic()
            state.save(storage, current)
            first = time.monotonic() - start
            later = []
            for n in range(entries, entries + added):
                current.files.append(entry(n))
                start = time.monotonic()
                state.save(storage, current)
                later.append(time.monotonic() - start)
        finally:
            log.close()
    return first, later


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mb", type=int, default=64, help="size of the random payload in MB")
    parser.add_argument("--entries", default="100,1000,5000", help="state sizes, comma separated")
    args = parser.parse_args()
    rng = random.Random(SEED)
    register = synthetic_register(rng)
    print(f"secrets {len(register)}, variants {len(register._variants)}, longest {register.longest_variant}")
    random_bytes = random.Random(SEED).randbytes(args.mb * 1_000_000)
    print(f"stream random {args.mb} MB: {stream_mb_per_second(register, random_bytes):.1f} MB/s")
    text = dense_text(rng, 16 * 1_000_000)
    print(f"stream dense text 16 MB: {stream_mb_per_second(register, text):.1f} MB/s")
    print(f"stream random 16 MB, no secrets: {stream_mb_per_second(SecretRegister(), random_bytes[:16_000_000]):.1f} MB/s")
    for n in (int(x) for x in args.entries.split(",")):
        first, later = save_times(register, n)
        print(f"state.save {n} entries: first {first * 1000:.0f} ms, "
              f"next saves {', '.join(f'{w * 1000:.0f}' for w in later)} ms")


if __name__ == "__main__":
    main()
