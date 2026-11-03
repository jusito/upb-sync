"""Rohdatei-Invariante und Teilschlüssel beim Neuabruf (Plan Medien-zweistufig §4.4; M4)."""

import builtins
import hashlib
import io
import os
import secrets
from dataclasses import replace
from urllib.parse import urlsplit

import pytest

from helpers.media_routes import range_route
from helpers.policy_cases import P7_URL
from panda_sync.storage import state as status
from panda_sync.storage.storage import Storage
from panda_sync.storage.state import load, save
from panda_sync.output.errors import ErrorCode
from panda_sync.media import Kind, MediaLink, process
from panda_sync.media.download import Loader, MediaError, _source_identity
from panda_sync.net.response import Reply
from panda_sync.sources.base import Environment

REL = "data/kurs/Blatt 1.mp4"
K0 = hashlib.sha256(REL.encode()).hexdigest()[:16]
K1 = hashlib.sha256((REL + "#2").encode()).hexdigest()[:16]


@pytest.fixture
def environment(net, tmp_path, monkeypatch):
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log), net.log, net.register, False)
    original = Storage.delete_part
    referenced = []

    def spy(self, path):
        jobs = load(self).kodierung if (self.root / "state/state.json").exists() else {}
        if path.stem in {e for a in jobs.values() for e in a["eingaben"]}:
            referenced.append(path.stem)
        return original(self, path)

    monkeypatch.setattr(Storage, "delete_part", spy)
    yield u
    assert referenced == [], "loesche_teil auf einem referenzierten Schlüssel"


def route(net, payload, **kw):
    u = urlsplit(P7_URL)
    net.server.routes[("GET", u.hostname, u.path)] = range_route(payload, **kw)


def link(u):
    return MediaLink(Kind.VIDEO, P7_URL, 1, u.storage.root / "data/kurs")


def run(u):
    return process([link(u)], replace(u))


def job(u):
    (k, a), = load(u.storage).kodierung.items()
    return k, a


def part(u, k):
    return u.storage.root / "state/teile" / f"{k}.teil"


def part_files(u):
    return sorted(p.stem for p in (u.storage.root / "state/teile").glob("*.teil"))


def body_counter(monkeypatch):
    was_read = []
    stream = Reply.stream

    def count(self, *a, **kw):
        for chunk in stream(self, *a, **kw):
            was_read.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Reply, "stream", count)
    return was_read


@pytest.fixture
def with_job(net, environment):
    route(net, b"erste fassung " * 100)
    assert run(environment).complete
    k, a = job(environment)
    assert k == K0 and part_files(environment) == [K0]
    return k, a, part(environment, k).read_bytes(), part(environment, k).stat().st_mtime_ns


def test_aborted_refetch_does_not_change_job(net, environment, with_job):
    k, a, unparsed, mtime = with_job
    route(net, b"zweite fassung " * 100, etag='"v2"', abort_after=50)
    assert not run(environment).complete
    assert job(environment) == (k, a)
    assert part(environment, k).read_bytes() == unparsed and part(environment, k).stat().st_mtime_ns == mtime


def test_same_content_job_stays_including_since(net, environment, with_job, monkeypatch):
    k, a, unparsed, mtime = with_job
    was_read = body_counter(monkeypatch)
    route(net, b"erste fassung " * 100, etag='"v2"')  # neue Version, gleiche Bytes
    r = run(environment)
    assert r.complete and r.pending == {environment.storage.root / REL}
    assert sum(was_read) == len(unparsed)  # neu geladen ...
    assert job(environment) == (k, a)  # ... aber Auftrag, ID und seit bleiben
    assert part_files(environment) == [K0] and part(environment, k).stat().st_mtime_ns == mtime
    assert set(load(environment.storage).teile) == {K0}


def test_other_content_a_commit_new_id_old_raw_file_afterwards_away(net, environment, with_job, monkeypatch):
    k, a, unparsed, _ = with_job
    commits = []
    original = status.save

    def spy(storage, s):
        commits.append((set(s.kodierung), set(s.teile), part(environment, K0).exists()))
        return original(storage, s)

    monkeypatch.setattr(status, "save", spy)
    route(net, b"zweite fassung " * 100, etag='"v2"')
    assert run(environment).complete
    new_k, new_a = job(environment)
    assert new_k == K1 and new_a["quellinhalt_sha256"] != a["quellinhalt_sha256"]
    switch = [c for c in commits if K1 in c[0]]
    assert switch[0] == ({K1}, {K1}, True)  # alter Auftrag und alte teile im selben Commit weg
    assert part_files(environment) == [K1]
    # Und umgekehrt: Auftrag auf K1 → der nächste Neuabruf schreibt nach K0.
    route(net, b"dritte fassung " * 100, etag='"v3"')
    assert run(environment).complete
    assert job(environment)[0] == K0 and part_files(environment) == [K0]


def test_missing_input_refetch_and_switch(net, environment, with_job, monkeypatch):
    k, a, unparsed, _ = with_job
    part(environment, k).unlink()
    was_read = body_counter(monkeypatch)
    r = run(environment)
    assert r.complete and sum(was_read) == len(unparsed)
    new_k, new_a = job(environment)
    assert new_k == K1 and new_a["quellinhalt_sha256"] == a["quellinhalt_sha256"]
    assert part_files(environment) == [K1]


def test_open_job_with_matching_cache_no_fetch_only_reading(net, environment, with_job, monkeypatch):
    k, a, unparsed, mtime = with_job
    was_read = body_counter(monkeypatch)
    writing = []
    original_open, original_os_open = builtins.open, os.open

    def spy_open(file, mode="r", *args, **kwargs):
        if str(file).endswith(".teil") and any(z in mode for z in "wax+"):
            writing.append(("open", mode))
        return original_open(file, mode, *args, **kwargs)

    def spy_os_open(path, flags, *args, **kwargs):
        if str(path).endswith(".teil") and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC):
            writing.append(("os.open", flags))
        return original_os_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(io, "open", spy_open)
    monkeypatch.setattr(os, "open", spy_os_open)
    r = run(environment)
    assert r.complete and r.pending == {environment.storage.root / REL}
    assert sum(was_read) == 0 and writing == []
    assert job(environment) == (k, a) and part(environment, k).stat().st_mtime_ns == mtime


def test_secret_on_cache_check_job_and_parts_in_a_commit_then_delete(net, environment, monkeypatch):
    secret = "SyntheticGeheim" + secrets.token_hex(8)
    route(net, b"anfang " * 50 + secret.encode() + b" ende")
    assert run(environment).complete
    k, _ = job(environment)
    net.register.remember(secret)  # erst später bekannt: Prüfung bei der Wiederverwendung
    commits = []
    original = status.save

    def spy(storage, s):
        commits.append((dict(s.kodierung), set(s.teile), part(environment, k).exists()))
        return original(storage, s)

    monkeypatch.setattr(status, "save", spy)
    r = run(environment)
    assert not r.complete and r.error == (ErrorCode.SECRET_IN_OUTPUT,) and not r.pending
    assert commits == [({}, set(), True)]
    assert load(environment.storage).kodierung == {} and part_files(environment) == []
    assert any(z.get("fehler") == "secret_in_ausgabe" and z.get("schritt") == "secret_teil_resume"
               for z in net.log_lines())


def test_two_unreferenced_match_stay_error(net, environment):
    route(net, b"daten")
    ident = _source_identity(P7_URL)
    s = load(environment.storage)
    for k in ("a" * 16, "b" * 16):
        s.teile[k] = {"quellidentitaet": ident, "quellpfad": urlsplit(P7_URL).path, "ziel": REL}
    save(environment.storage, s)
    l = Loader(net.client, environment.storage, load(environment.storage))
    with pytest.raises(MediaError) as error:
        l.load(P7_URL, 1, environment.storage.root / REL, destination_choose=None)
    assert error.value.error == ErrorCode.DOWNLOAD_INCOMPLETE
    # Ein referenzierter Schlüssel zählt nicht als Treffer.
    s = load(environment.storage)
    s.kodierung["a" * 16] = {
        "eingaben": ["a" * 16], "quellinhalt_sha256": "1" * 64, "quellpfad": urlsplit(P7_URL).path,
        "version": {"etag": None, "groesse": 1, "last_modified": None}, "quellidentitaet": ident, "spuren": [],
        "audio": None, "dauer": None, "kurs": 1, "cmid": None, "kopien": [], "seit": "2026-11-03T09:00:00.000000Z"}
    save(environment.storage, s)
    l = Loader(net.client, environment.storage, load(environment.storage))
    r = l.load(P7_URL, 1, environment.storage.root / REL)
    assert r.entry_key == "b" * 16
