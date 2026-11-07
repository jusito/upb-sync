"""One integrity hash per file and run (plan download-passes §5, D181; DP11–DP13).

The start scan reads every stored file; later checks of the same run reuse its digest while `lstat` is unchanged and
the change time lies at least 2 s before the read began. `intact` without the memo (a fresh `sha256`) is the oracle.
"""

import errno
import os
import random
import time
from dataclasses import replace
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from helpers.encoding_service import encode_jobs
from helpers.media_routes import youtube_replay
from helpers.policy_cases import P, YT_LINK
from upb_sync.media import Kind, MediaLink, process
from upb_sync.sources.base import Environment
from upb_sync_core.media import download
from upb_sync_core.net.context import Origin
from upb_sync_core.storage.state import FileEntry, State, load, save
from upb_sync_core.storage.storage import PathInvalid, Storage


@pytest.fixture
def environment(net, tmp_path):
    return Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register)


@pytest.fixture
def later(monkeypatch):
    """The clock of the memo 3 s ahead: files written by the test count as settled (not "racy")."""
    monkeypatch.setattr(download, "time", SimpleNamespace(time_ns=lambda: time.time_ns() + 3_000_000_000),
                        raising=False)


def _passes(monkeypatch, root):
    """Full read passes per file below data/ (the SHA-256 function `intact` and the memo use)."""
    counted = {}
    sha256 = download.sha256

    def spy(path):
        rel = os.path.relpath(path, root)
        if rel.startswith("data/"):
            counted[rel] = counted.get(rel, 0) + 1
        return sha256(path)

    monkeypatch.setattr(download, "sha256", spy)
    return counted


def _files(net, environment, n):
    links = []
    for i in range(n):
        url = P + f"/pluginfile.php/{70 + i}/mod_resource/content/0/f{i}.pdf"
        net.context.remember_link(url, Origin("P5", 1))
        u = urlsplit(url)
        net.server.route("GET", u.hostname, u.path, header={"ETag": f'"v{i}"'}, body=f"Datei {i}".encode() * 1000)
        links.append(MediaLink(Kind.FILE, url, 1, environment.storage.root / "data/kurs"))
    assert process(links, environment).complete
    return links


# DP11


def test_one_read_pass_per_unchanged_file_and_run_dp11(net, environment, monkeypatch, later):
    links = _files(net, environment, 4)
    counted = _passes(monkeypatch, environment.storage.root)
    r = process(links, replace(environment))
    assert r.complete and len(r.files) == 4
    assert counted == {f"data/kurs/f{i}.pdf": 1 for i in range(4)}  # start scan; load reuses it


def test_one_read_pass_through_load_youtube_and_encoding_dp11(net, environment, clips, fake_ffmpeg, monkeypatch,
                                                             later):
    def signed(nr):
        def change(player):
            for s in player["streamingData"]["adaptiveFormats"]:
                s["url"] += f"&sig=synthetic{nr}"
        youtube_replay(net, clips, change=change)

    signed(1)
    link = MediaLink(Kind.YOUTUBE, YT_LINK, 1, environment.storage.root / "data/kurs")
    assert process([link], environment).complete
    destination = environment.storage.root / "data/kurs/video.mp4"
    assert encode_jobs(environment.storage).files == {destination}
    signed(2)  # new signed URIs, same bytes: load_youtube and confirm_byte_identical check the target
    counted = _passes(monkeypatch, environment.storage.root)
    r = process([link], replace(environment))
    assert r.complete and r.files == {destination}
    assert counted == {"data/kurs/video.mp4": 1}


# DP12


def _entry(root, path):
    return FileEntry("/pluginfile.php/1/x.pdf", None, None, None, download.sha256(path), str(path.relative_to(root)))


@pytest.mark.parametrize("seed", range(8))
def test_memo_agrees_with_a_fresh_hash_after_random_changes_dp12(net, tmp_path, monkeypatch, later, seed):
    rng = random.Random(seed)
    storage = Storage(tmp_path, net.register, net.log)
    loader = download.Loader(None, storage, State())
    folder = tmp_path / "data" / "k"
    folder.mkdir(parents=True)
    paths = [folder / f"{n}.pdf" for n in range(3)]
    for p in paths:
        p.write_bytes(rng.randbytes(5000))
    entries = {p: _entry(tmp_path, p) for p in paths}

    def oracle(p):
        return p.is_file() and download.sha256(p) == entries[p].sha256

    for _ in range(30):
        p = rng.choice(paths)
        action = rng.choice(["same_size", "replace", "rename", "truncate", "chmod", "nothing", "restore"])
        # The clock of the memo runs 3 s ahead, so every read counts as settled. In a real run a change after a
        # settled read lies at least 2 s after the remembered change time; here a short pause moves the coarse
        # file system clock on, so the change gets a later change time as well.
        time.sleep(0.02)
        if p.exists():
            if action == "same_size" and p.stat().st_size:
                stat = os.lstat(p)
                data = bytearray(p.read_bytes())
                data[rng.randrange(len(data))] ^= 0x01
                p.write_bytes(bytes(data))
                os.utime(p, ns=(stat.st_atime_ns, stat.st_mtime_ns))  # mtime back, ctime moves on
            elif action == "replace":
                other = p.with_name("neu")
                other.write_bytes(p.read_bytes() if rng.random() < 0.5 else rng.randbytes(5000))
                os.replace(other, p)
            elif action == "rename":
                p.rename(p.with_name("weg"))
                if rng.random() < 0.7:
                    p.with_name("weg").rename(p)
            elif action == "truncate":
                with open(p, "r+b") as f:
                    f.truncate(rng.randrange(5001))
            elif action == "chmod":
                os.chmod(p, rng.choice([0o600, 0o644]))
        if action == "restore" or not p.exists():
            p.with_name("weg").unlink(missing_ok=True)
            p.write_bytes(rng.randbytes(5000))
            entries[p] = _entry(tmp_path, p)
        for q in paths:
            assert loader.intact(q, entries[q]) == oracle(q), (seed, action, q.name)


def test_racy_file_is_read_again_dp12(net, tmp_path, monkeypatch):
    storage = Storage(tmp_path, net.register, net.log)
    loader = download.Loader(None, storage, State())
    path = tmp_path / "data" / "k" / "x.pdf"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"jetzt geschrieben")
    e = _entry(tmp_path, path)
    counted = _passes(monkeypatch, tmp_path)
    assert loader.intact(path, e) and loader.intact(path, e)
    assert counted == {"data/k/x.pdf": 2}  # changed less than 2 s before the read: no memo


def test_file_changed_while_it_is_read_is_not_remembered_dp12(net, tmp_path, monkeypatch, later):
    storage = Storage(tmp_path, net.register, net.log)
    loader = download.Loader(None, storage, State())
    path = tmp_path / "data" / "k" / "x.pdf"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"Inhalt")
    e = _entry(tmp_path, path)
    sha256, calls = download.sha256, []

    def changing(p):
        calls.append(p)
        digest = sha256(p)
        if len(calls) == 1:
            with open(p, "ab") as f:
                f.write(b"!")  # lstat after the read differs from lstat before
        return digest

    monkeypatch.setattr(download, "sha256", changing)
    loader.intact(path, e)
    assert not loader.intact(path, e) and len(calls) == 2


# DP13: the start scan still aborts before the first request


@pytest.mark.parametrize("fault", ["symlink", "eacces", "eio"])
def test_start_scan_aborts_before_the_first_request_dp13(net, environment, tmp_path, monkeypatch, fault):
    root = environment.storage.root
    other = root / "data" / "anderer-kurs" / "a.pdf"
    environment.storage.write(other, b"Datei eines anderen Kurses")
    entry = _entry(root, other)
    save(environment.storage, State(files=[entry]))
    if fault == "symlink":
        outside = tmp_path / "draussen"
        outside.mkdir()
        (outside / "a.pdf").write_bytes(b"Datei eines anderen Kurses")
        os.rename(root / "data" / "anderer-kurs", tmp_path / "weg")
        (root / "data" / "anderer-kurs").symlink_to(outside)
        expected = PathInvalid
    elif fault == "eacces":
        os.chmod(other, 0)
        expected = PermissionError
    else:
        read = download.read

        def failing(path):
            if os.path.samefile(path, other):
                raise OSError(errno.EIO, "injected")
            return read(path)

        monkeypatch.setattr(download, "read", failing)
        expected = OSError
    url = P + "/pluginfile.php/71/mod_resource/content/0/neu.pdf"
    net.context.remember_link(url, Origin("P5", 1))
    u = urlsplit(url)
    net.server.route("GET", u.hostname, u.path, body=b"neu")
    try:
        with pytest.raises(expected):
            process([MediaLink(Kind.FILE, url, 1, root / "data" / "kurs")], environment)
    finally:
        if fault == "eacces":
            os.chmod(other, 0o644)
    assert net.server.requests == []
    assert load(environment.storage).files == [entry]
