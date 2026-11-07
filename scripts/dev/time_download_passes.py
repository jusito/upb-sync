#!/usr/bin/env python3
"""Measure the passes over the bytes of a download on synthetic data (plan download-passes §10).

Usage:
  uv run --offline --no-sync --no-env-file python -B scripts/dev/time_download_passes.py [--mb 256]

All secrets and payloads come from a fixed seed; nothing touches the network: an in-process stand-in for the
client answers `Loader.load` with a 200 and the payload, then `Loader.confirm` takes the part over into data/.
Prints, with the 12 synthetic secrets of `time_secret_check.py`:

1. one new file of `--mb` MB random bytes: MB/s and CPU-s/GB for `load` (write_part), `confirm` and both; stream
   checkers that see the file bytes and full SHA-256 read passes over the file (counters);
2. 20 new files of 100 KB beside 1000 and 5000 file entries: ms per file and state saves per file;
3. start scan plus reconciliation over 8 unchanged files of 32 MB: hashed bytes per byte of the storage;
4. `reserve()` through the media run beside 1000 and 5000 occupied paths in 40 folders: ms per link.
"""

import argparse
import io
import os
import random
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

from time_secret_check import SEED, entry, synthetic_register  # noqa: E402

from upb_sync_core.media import download  # noqa: E402
from upb_sync_core.output.log import Log  # noqa: E402
from upb_sync_core.secret.register import SecretRegister, StreamChecker  # noqa: E402
from upb_sync_core.storage import state  # noqa: E402
from upb_sync_core.storage.storage import Storage  # noqa: E402

CHUNK = 64 * 1024
URL = "https://panda.uni-paderborn.de/pluginfile.php/{n}/mod_resource/content/1/Blatt-{n}.pdf"


class _Reply:
    """What `Loader.load` reads of a reply: status, lower-case head, rule, the body in chunks."""

    def __init__(self, url: str, payload: bytes) -> None:
        self.url, self.status, self.rule = url, 200, "P7"
        self.head = {"content-type": "application/pdf", "content-length": str(len(payload)),
                     "etag": '"%08x"' % (len(payload) & 0xFFFFFFFF)}
        self._payload = payload

    def stream(self):
        view = memoryview(self._payload)
        for i in range(0, len(view), CHUNK):
            yield bytes(view[i:i + CHUNK])

    def close(self) -> None:
        pass


class _Client:
    def __init__(self) -> None:
        self.bodies: dict[str, bytes] = {}

    @contextmanager
    def send(self, method, url, **kw):
        yield _Reply(url, self.bodies[url])


class _Counters:
    """Stream checkers that see a given payload, full SHA-256 passes and state saves."""

    def __init__(self) -> None:
        self.inputs: dict[int, list[int]] = {}
        self.hashed: list[int] = []
        self.saves = 0

    @contextmanager
    def active(self):
        release, sha256, save = StreamChecker.release, download.sha256, download.save
        counters = self

        def counted_release(checker, chunk):
            counters.inputs.setdefault(id(checker), [0])[0] += len(chunk)
            return release(checker, chunk)

        def counted_sha256(path):
            counters.hashed.append(os.stat(path).st_size)
            return sha256(path)

        def counted_save(*a, **kw):
            counters.saves += 1
            return save(*a, **kw)

        StreamChecker.release = counted_release
        download.sha256 = counted_sha256
        download.save = counted_save  # the name the Loader saves through
        try:
            yield self
        finally:
            StreamChecker.release, download.sha256, download.save = release, sha256, save

    def checkers_over(self, size: int) -> int:
        return sum(1 for (n,) in self.inputs.values() if n >= size)


@contextmanager
def _storage(register: SecretRegister):
    with tempfile.TemporaryDirectory(dir=os.environ.get("TIME_DOWNLOAD_DIR")) as tmp:
        root = Path(tmp)
        for name in ("data", "state", "logs"):
            (root / name).mkdir()
        log = Log.open_in(root / "logs", register, strict=True, stderr=io.StringIO())
        try:
            yield Storage(root, register, log)
        finally:
            log.close()


def _cpu() -> float:
    usage = os.times()
    return usage.user + usage.system


def large_file(register: SecretRegister, mb: int) -> None:
    payload = random.Random(SEED).randbytes(mb * 1_000_000)
    with _storage(register) as storage:
        client = _Client()
        url = URL.format(n=1)
        client.bodies[url] = payload
        loader = download.Loader(client, storage, state.State())
        destination = storage.root / "data/Kurs/Blatt-1.pdf"
        with _Counters().active() as counters:
            w0, c0 = time.monotonic(), _cpu()
            r = loader.load(url, 1, destination)
            w1, c1 = time.monotonic(), _cpu()
            loader.confirm(r, destination)
            w2, c2 = time.monotonic(), _cpu()
        assert destination.read_bytes() == payload
    gb = len(payload) / 1e9
    for label, wall, cpu in (("load", w1 - w0, c1 - c0), ("confirm", w2 - w1, c2 - c1), ("together", w2 - w0, c2 - c0)):
        print(f"file {mb} MB {label}: {len(payload) / 1e6 / wall:.1f} MB/s, {cpu / gb:.1f} CPU-s/GB")
    full = sum(1 for n in counters.hashed if n == len(payload))
    print(f"file {mb} MB: checkers over the file bytes {counters.checkers_over(len(payload))}, "
          f"full SHA-256 read passes {full}")


def small_files(register: SecretRegister, entries: int, count: int = 20) -> None:
    rng = random.Random(SEED + entries)
    with _storage(register) as storage:
        state.save(storage, state.State(files=[entry(n) for n in range(entries)]))
        client = _Client()
        loader = download.Loader(client, storage, state.load(storage))
        jobs = []
        for n in range(count):
            url = URL.format(n=100_000 + n)
            client.bodies[url] = rng.randbytes(100_000)
            jobs.append((url, storage.root / f"data/Neu/Blatt-{n}.pdf"))
        with _Counters().active() as counters:
            start = time.monotonic()
            for url, destination in jobs:
                r = loader.load(url, 1, destination)
                loader.confirm(r, destination)
            wall = time.monotonic() - start
    print(f"{count} files of 100 KB beside {entries} entries: {wall / count * 1000:.0f} ms per file, "
          f"{counters.saves / count:.1f} state saves per file")


def scan_and_reconcile(register: SecretRegister, files: int = 8, mb: int = 32) -> None:
    from upb_sync.media.sync import _Run

    rng = random.Random(SEED + 1)
    with _storage(register) as storage:
        client = _Client()
        loader = download.Loader(client, storage, state.State())
        jobs = []
        for n in range(files):
            url = URL.format(n=200_000 + n)
            client.bodies[url] = rng.randbytes(mb * 1_000_000)
            destination = storage.root / f"data/Ablage/Datei-{n}.pdf"
            loader.confirm(loader.load(url, 1, destination), destination)
            jobs.append((url, destination))
        time.sleep(2.1)  # older than the "racy" window of the integrity memo (D181)
        stored = sum(d.stat().st_size for _, d in jobs)
        with _Counters().active() as counters:
            run = _Run(SimpleNamespace(client=client, storage=storage))
            for url, destination in jobs:
                assert run.loader.load(url, 1, destination).unchanged
    print(f"start scan and reconciliation, {files} files of {mb} MB: "
          f"{sum(counters.hashed) / stored:.2f} hashed bytes per stored byte")


def reserve_links(entries: int, links: int = 200) -> None:
    from upb_sync.media import folders
    from upb_sync.media.sync import _reserve

    occupied_type = getattr(folders, "Occupied", dict)
    base = Path("/r/data")
    run = SimpleNamespace(occupied=occupied_type(), held=occupied_type())
    for n in range(entries):
        run.occupied[base / f"Kurs-{n % 40:02d}" / f"Blatt-{n:05d}.pdf"] = f"/pluginfile.php/{n}/x/Blatt-{n:05d}.pdf"
    for n in range(40):
        run.held[base / f"Kurs-{n:02d}" / "instructions.md"] = f"manifest:activities:{n}"
    start = time.monotonic()
    for n in range(links):
        name = f"Blatt-{n * 7 % entries:05d}.pdf"
        _reserve(run, base / f"Kurs-{n % 40:02d}" / name, f"/pluginfile.php/neu-{n}/{name}", None, base)
    wall = time.monotonic() - start
    print(f"reserve() beside {entries} occupied paths: {wall / links * 1000:.3f} ms per link")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mb", type=int, default=256, help="size of the large random file in MB")
    args = parser.parse_args()
    register = synthetic_register(random.Random(SEED))
    print(f"secrets {len(register)}, variants {len(register._variants)}")
    large_file(register, args.mb)
    for n in (1000, 5000):
        small_files(register, n)
    scan_and_reconcile(register)
    for n in (1000, 5000):
        reserve_links(n)


if __name__ == "__main__":
    main()
