"""Byte comparison confirms an existing encoding only after the source was read completely."""

import json
import hashlib
import secrets
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from helpers.encoding_service import encode_jobs
from helpers.media_routes import range_route
from helpers.policy_cases import V, V1_URL
from upb_sync_core.storage.storage import Storage
from upb_sync_core.storage.state import FileEntry, load, save
from upb_sync.media import Kind, MediaLink, process
from upb_sync_encode_videos import encoding_service
from upb_sync_core.media.download import sha256
from upb_sync_core.net.response import Reply
from upb_sync_core.net.context import Role
from upb_sync.sources.base import Environment
from helpers.hash_oracle import hash_oracle  # noqa: F401  (DP2: digests written equal a fresh read)

pytestmark = pytest.mark.usefixtures("hash_oracle")
LM2, LM3 = 'Tue, 27 Oct 2026 12:00:00 GMT', 'Wed, 28 Oct 2026 12:00:00 GMT'


@pytest.fixture
def film(net, tmp_path, clips, monkeypatch):
    key, token = (secrets.token_hex(16) for _ in range(2))
    f = SimpleNamespace(n=net, body=clips['aac'].read_bytes(), variant=clips['still'].read_bytes(),
        key=key, token=token, token_name='token', query='&1000=', lm='Mon, 26 Oct 2026 12:00:00 GMT',
        bytes=0, starts=0, hook=None, after_encoding=None, etag=None, format='mp4', destination=tmp_path/'data/kurs/video.mp4')
    f.a = Storage(tmp_path, net.register, net.log)
    f.link = MediaLink(Kind.VIMP, V1_URL, 1, f.destination.parent, 106)
    f.base = Environment(net.client, net.context, f.a, net.log, net.register)
    template = (Path(__file__).parents[1]/'fixtures/vimp/embed.html').read_text()
    stream, encode_video = Reply.stream, encoding_service.encode_stream

    def read(a, *args, **kwargs):
        for chunk in stream(a, *args, **kwargs):
            if a.rule == 'V3':
                f.bytes += len(chunk)
                if f.hook:
                    hook, f.hook = f.hook, None
                    hook()
            yield chunk

    @contextmanager
    def do_encode(*args, **kwargs):
        f.starts += 1
        with encode_video(*args, **kwargs) as output:
            if f.after_encoding:
                intervention, f.after_encoding = f.after_encoding, None
                intervention()
            yield output

    monkeypatch.setattr(Reply, 'stream', read)
    monkeypatch.setattr(encoding_service, 'encode_stream', do_encode)

    def download():
        f.url = f'{V}/getMedium/{f.key}.mp4?format={f.format}&{f.token_name}={f.token}'+f.query
        html = template.replace('__SOURCES__', json.dumps([{'src':f.url,'label':'720p'}]))
        html = html.replace('__PLAYERCOMM__', '/media/playercomm?action=mediaview&context=embeded&id=4711&token='+f.token)
        net.server.route('GET', 'videos.uni-paderborn.de', '/media/embed', body=html.encode())
        net.server.routes[('GET','videos.uni-paderborn.de',urlsplit(f.url).path)] = range_route(
            f.body, etag=f.etag, last_modified=f.lm, **{'Content-Type':'video/mp4'})
        f.bytes, f.starts = 0, 0
        f.u = replace(f.base)
        return process([f.link], f.u)

    def encode():
        """Encoding service after the sync; same shape as before: {} without a job, else {course: complete?}."""
        if not load(f.a).encoding_jobs:
            return {}
        encode_jobs(f.a)
        return {1: SimpleNamespace(complete=not load(f.a).encoding_jobs)}

    f.download = download
    f.encode = encode
    return f


def raw_file(f):
    (k,) = load(f.a).encoding_jobs
    return f.a.root/'state/parts'/f'{k}.part'


def first_run(f):
    assert f.download().complete
    assert f.encode()[1].complete and f.starts == 1
    return load(f.a).files[0]


def change_same_length(p):
    b = bytearray(p.read_bytes())
    b[-1] ^= 1
    p.write_bytes(b)


def test_real_encode_then_two_bound_address_change_and_validator(film):
    f = film
    e = first_run(f)
    assert e.source_content_sha256 == hashlib.sha256(f.body).hexdigest()
    original = f.destination.read_bytes(), f.destination.stat().st_mtime_ns
    f.query = '&1001='  # D530: an address change alone loads nothing
    assert f.download().files == {f.destination} and f.bytes == 0 and f.encode() == {}
    assert load(f.a).files[0] == e
    for query, lm in [('&1002=', LM2), ('&1003=&selection=public-value', LM3)]:
        f.query, f.lm = query, lm
        assert f.download().files == {f.destination}
        assert f.bytes == len(f.body) and f.starts == 0 and f.encode() == {}
        new = load(f.a).files[0]
        assert new.source_identity != e.source_identity and new.last_modified == lm
        assert new.source_content_sha256 == e.source_content_sha256
        assert (f.destination.read_bytes(), f.destination.stat().st_mtime_ns) == original
        assert not load(f.a).parts
        e = new
    f.token = secrets.token_hex(16)
    assert f.download().files == {f.destination} and f.bytes == 0 and f.encode() == {}
    assert f.n.register.contains(f.token)


@pytest.mark.parametrize('case', ['bytes','legacy','quellhash','lokal','lokal_waehrend_body','encoded'])
def test_no_wrong_byte_comparison_confirmation(film, case):
    f = film
    first_run(f)
    state = load(f.a)
    if case == 'legacy': state.files[0].source_content_sha256 = None
    if case == 'quellhash': state.files[0].source_content_sha256 = '0'*64
    if case == 'encoded':
        state.files[0].encoded = False
        state.files[0].source_content_sha256 = None
    save(f.a, state)
    if case == 'bytes': f.body = f.body[:-1] + bytes([f.body[-1] ^ 1])
    if case == 'lokal': change_same_length(f.destination)
    if case == 'lokal_waehrend_body': f.hook = lambda: change_same_length(f.destination)
    f.query, f.lm = '&1001=', LM2  # D530: only a new version loads again
    assert f.download().complete and f.bytes == len(f.body)
    assert f.encode()[1].complete and f.starts == 1
    assert load(f.a).files[0].source_content_sha256 is not None


@pytest.mark.parametrize('time_point', ['vor_encoder','vor_uebernahme'])
def test_mutated_input_gets_no_encoding_proof(film, monkeypatch, time_point):
    f = film
    old = first_run(f)
    original = f.destination.read_bytes(), f.destination.stat().st_mtime_ns
    f.query, f.body = '&1001=', f.variant
    assert f.download().complete
    part = raw_file(f)
    if time_point == 'vor_encoder':
        change_same_length(part)
    else:
        f.after_encoding = lambda: change_same_length(part)
    assert not f.encode()[1].complete
    assert f.starts == (0 if time_point == 'vor_encoder' else 1)
    assert (f.destination.read_bytes(), f.destination.stat().st_mtime_ns) == original
    assert load(f.a).files[0] == old


def test_outputmutation_after_replace_is_not_as_encode_confirmed(film, monkeypatch):
    f = film
    old = first_run(f)
    f.query, f.body = '&1001=', f.variant
    assert f.download().complete
    write = Storage.write_stream
    checked = []

    def after_replace(path, chunks, **kw):
        write(f.a, path, chunks, **kw)
        if path == f.destination:
            checked.append(sha256(f.destination))
            change_same_length(f.destination)

    with monkeypatch.context() as m:
        m.setattr(Storage, 'write_stream', lambda self, path, chunks, **kw: after_replace(path, chunks, **kw))
        assert f.encode()[1].complete
    new = load(f.a).files[0]
    assert new != old and sha256(f.destination) != new.sha256
    assert new.sha256 == checked[0]
    assert new.source_content_sha256 is not None
    assert f.download().complete and f.bytes == len(f.body)
    assert f.encode()[1].complete and f.starts == 1
    assert sha256(f.destination) == load(f.a).files[0].sha256


def cache_after_commit_error(f, monkeypatch):
    from upb_sync_core.media.download import Loader
    original = Loader._save

    def error(l, **kw):
        if kw.get('file') is not None:
            raise OSError('synthetic-private-commit-error')
        return original(l, **kw)

    f.query, f.lm = '&1001=', LM2  # D530: only a new version loads again
    with monkeypatch.context() as m:
        m.setattr(Loader, '_save', error)
        assert not f.download().complete and f.starts == 0
    assert f.bytes == len(f.body)
    (key,) = load(f.a).parts
    return key, f.a.root/'state/parts'/f'{key}.part'


@pytest.mark.parametrize('corrupt', [False, True])
def test_checked_cache_or_refetch_after_cache_corruption(film, monkeypatch, corrupt):
    f = film
    old = first_run(f)
    original = f.destination.read_bytes(), f.destination.stat().st_mtime_ns
    key, part = cache_after_commit_error(f, monkeypatch)
    assert load(f.a).files[0] == old
    if corrupt: change_same_length(part)
    assert f.download().files == {f.destination} and f.encode() == {}
    assert f.bytes == (len(f.body) if corrupt else 0)
    assert (f.destination.read_bytes(), f.destination.stat().st_mtime_ns) == original
    assert not part.exists() and key not in load(f.a).parts


@pytest.mark.parametrize('fraction', ['target','ambiguous','source','source_path'])
@pytest.mark.parametrize('token_name', ['token','%74oken'])
def test_source_cache_needs_unique_resource_binding(film, monkeypatch, fraction, token_name):
    f = film
    f.token_name = token_name
    first_run(f)
    key, part = cache_after_commit_error(f, monkeypatch)
    s = load(f.a)
    if fraction == 'target': s.parts[key]['target'] = 'data/fremd/video.mp4'
    if fraction == 'source': s.parts[key]['source_identity'] = '0'*64
    if fraction == 'source_path':
        s.parts[key]['source_path'] = 'vimp/m107'
        s.parts[key]['complete'] = False
    if fraction == 'ambiguous':
        s.parts['f'*16] = dict(s.parts[key])
        f.a.write_part(part.with_name('f'*16+'.part'), [f.body])
    save(f.a, s)
    if fraction == 'source':
        # D530: with a well-formed V3 address, a single complete raw file of this source path and target with an
        # equal, validated version is the source cache even under another identity; the encoded token stays bound.
        assert f.download().files == {f.destination}
        assert f.bytes == (0 if token_name == 'token' else len(f.body))
    else:
        before = part.read_bytes()
        assert not f.download().complete and f.bytes == 0
        assert part.read_bytes() == before


@pytest.mark.parametrize('after_replace', [False, True])
def test_encode_state_commit_error_has_no_wrong_confirmation(film, monkeypatch, after_replace):
    from upb_sync_core.storage import state as status
    f = film
    old = first_run(f)
    f.query, f.body = '&1001=', f.variant
    assert f.download().complete
    original_stream, original_state = Storage.write_stream, status.save

    def write_error(self, path, chunks, **kw):
        if path == f.destination and not after_replace:
            raise OSError('synthetic-private-replace')
        return original_stream(self, path, chunks, **kw)

    def commit_error(storage, s):
        if after_replace and not s.encoding_jobs:
            raise OSError('synthetic-private-state-commit')
        return original_state(storage, s)

    with monkeypatch.context() as m:
        m.setattr(Storage, 'write_stream', write_error)
        m.setattr(status, 'save', commit_error)
        assert not f.encode()[1].complete
    new = load(f.a).files[0]
    assert new == old and load(f.a).parts and load(f.a).encoding_jobs
    assert (sha256(f.destination) == new.sha256) == (not after_replace)
    # The open job is the cache: no body, the next takeover confirms.
    assert f.download().complete and f.bytes == 0
    assert f.encode()[1].complete
    assert sha256(f.destination) == load(f.a).files[0].sha256 != old.sha256
    assert 'synthetic-private' not in f.n.log._stderr.getvalue()


def test_cleanup_error_after_byte_comparison_commit_preserves_valid_proof(film, monkeypatch):
    f = film
    first_run(f)
    f.query, f.lm = '&1001=', LM2  # D530: only a new version loads again
    delete = f.a.delete_part

    def error(p):
        if p.exists(): raise OSError('synthetic-private-cleanup')
        return delete(p)

    monkeypatch.setattr(f.a, 'delete_part', error)
    assert not f.download().complete and f.starts == 0
    e = load(f.a).files[0]
    assert sha256(f.destination) == e.sha256 and e.source_content_sha256 is not None
    assert load(f.a).parts and 'synthetic-private' not in f.n.log._stderr.getvalue()


def test_foreign_adapterstate_and_moved_destination_stay_preserved(film):
    f = film
    first_run(f)
    f.query, f.lm = '&1001=', LM2  # D530: only a new version loads again

    def adapter():
        s = load(f.a)
        s.fetches['panda-month-view'] = {'fetched':'2026-10-28T10:00:00Z'}
        s.courses['2'] = {'semester':'WS2026-27'}
        save(f.a, s)

    f.hook = adapter
    assert f.download().files == {f.destination}
    s = load(f.a)
    assert s.fetches and s.courses['2'] == {'semester':'WS2026-27'}
    dir = f.destination.parent.with_name('umbenannter-kurs')
    f.destination.parent.rename(dir)
    f.destination = dir/'video.mp4'
    f.link = replace(f.link, dir=dir)
    s.files[0].local_path = str(f.destination.relative_to(f.a.root))
    save(f.a, s)
    f.query, f.lm = '&1002=', LM3
    assert f.download().files == {f.destination} and f.encode() == {}
    assert f.bytes == len(f.body) and sha256(f.destination) == s.files[0].sha256


@pytest.mark.parametrize('fraction', ['role','subsources'])
def test_source_hash_replaces_no_current_policy(film, fraction):
    f = film
    old = first_run(f)
    f.query = '&1001='
    if fraction == 'role': f.n.context.set_role(1, Role.TEACHING)
    else: f.n.context._links.clear()
    assert not f.download().complete and f.bytes == 0 and f.starts == 0
    assert load(f.a).files[0] == old


@pytest.mark.parametrize('channel', ['body','cache'])
def test_sourcehash_bypasses_no_secret_protection(film, monkeypatch, channel):
    f = film
    old = first_run(f)
    if channel == 'body':
        f.query, f.lm = '&1001=', LM2  # D530: only a new version loads again
        f.body = (f.token.encode() + f.body)[:len(f.body)]
    else:
        key, part = cache_after_commit_error(f, monkeypatch)
        part.write_bytes((f.token.encode()+f.body)[:len(f.body)])
        s = load(f.a)
        s.parts[key]['sha256'] = sha256(part)
        s.files[0].source_content_sha256 = sha256(part)
        save(f.a, s)
    assert not f.download().complete and f.starts == 0
    assert sha256(f.destination) == old.sha256
    assert f.token not in f.n.log._stderr.getvalue()
    for p in (f.a.root/'logs').glob('*'):
        assert f.token.encode() not in p.read_bytes()


@pytest.mark.parametrize('mutation', ['keine','headers','kopie','kopie_fehler'])
def test_confirmed_raw_inventory_stays_bound_to_old_hash(film, monkeypatch, mutation):
    f = film
    # Valid old V3 inventory that has no encoding proof yet.
    assert f.download().complete
    s = load(f.a)
    ((k, job),) = s.encoding_jobs.items()
    f.a.write(f.destination, f.body)
    s.files.append(FileEntry('vimp/m106', **job['version'], sha256=hashlib.sha256(f.body).hexdigest(),
                                  local_path=str(f.destination.relative_to(f.a.root)),
                                  source_identity=job['source_identity']))
    s.encoding_jobs, s.parts = {}, {}
    save(f.a, s)
    f.a.delete_part(f.a.root/'state/parts'/f'{k}.part')
    old = load(f.a).files[0]
    assert not old.encoded and old.sha256 == hashlib.sha256(f.body).hexdigest()

    with monkeypatch.context() as m:
        if mutation == 'headers':
            send = f.n.client.send
            def head(*args, **kw):
                a = send(*args, **kw)
                if a.rule == 'V3': change_same_length(f.destination)
                return a
            m.setattr(f.n.client, 'send', head)
        elif mutation in ('kopie','kopie_fehler'):
            write = f.a.write_part
            def copy(path, chunks, **kw):
                def pieces():
                    for i, chunk in enumerate(chunks):
                        yield chunk
                        if i == 0:
                            if mutation == 'kopie_fehler':
                                raise OSError('synthetic-private-rawcopy')
                            # After the first copied chunk, before reading the last chunk.
                            change_same_length(f.destination)
                return write(path, pieces(), **kw)
            m.setattr(f.a, 'write_part', copy)
        result = f.download()

    assert f.bytes == 0
    if mutation == 'keine':
        assert result.complete and f.encode()[1].complete and f.starts == 1
    else:
        assert not result.complete and f.encode() == {} and f.starts == 0
        assert load(f.a).files[0] == old and not load(f.a).parts
        assert not list((f.a.root/'state/parts').glob('*.part'))
        # Without a new copy mutation only the proven raw inventory or a real refetch may serve.
        assert f.download().complete
        assert f.bytes == (0 if mutation == 'kopie_fehler' else len(f.body))
        assert f.encode()[1].complete and f.starts == 1
    new = load(f.a).files[0]
    assert new.encoded and new.source_content_sha256 == old.sha256
    assert sha256(f.destination) == new.sha256 and not load(f.a).parts
    assert 'synthetic-private-rawcopy' not in f.n.log._stderr.getvalue()


def part_files(f):
    return sorted(p.name for p in (f.a.root/'state/parts').glob('*.part'))


def pending_first_run(f):
    """Download without an encoder run: one open job, its raw file waits (D58, plan pending-video-refetch)."""
    assert f.download().complete and f.bytes == len(f.body) and f.starts == 0
    s = load(f.a)
    assert len(s.encoding_jobs) == 1
    return s.encoding_jobs, s.parts, part_files(f)


@pytest.mark.parametrize('rotate', ['number', 'number_and_token'])
def test_open_job_is_not_fetched_again_when_only_the_v3_query_changes(film, rotate):
    """D530: the number in the V3 query changes with every embed; an open job with the same source path, target and
    validators needs no body again, whether or not the encoder runs."""
    f = film
    jobs, parts, files = pending_first_run(f)
    for n in (1001, 1002):
        f.query = f'&{n}='
        if rotate == 'number_and_token':
            f.token = secrets.token_hex(16)
        r = f.download()
        assert r.complete and r.pending == {f.destination} and not r.files
        assert f.bytes == 0
        assert load(f.a).encoding_jobs == jobs and load(f.a).parts == parts and part_files(f) == files
    assert f.encode()[1].complete and f.starts == 1
    assert load(f.a).files[0].source_content_sha256 == hashlib.sha256(f.body).hexdigest()


@pytest.mark.parametrize('change', ['size', 'last_modified'])
def test_open_job_with_changed_validator_is_fetched_again(film, change):
    """A changed size or `Last-Modified` stays a change (spec §5.2); same bytes keep the job including `since`."""
    f = film
    jobs, _, _ = pending_first_run(f)
    f.query = '&1001='
    if change == 'size':
        f.body = f.variant
    else:
        f.lm = 'Tue, 27 Oct 2026 12:00:00 GMT'
    r = f.download()
    assert r.complete and r.pending == {f.destination} and f.bytes == len(f.body)
    (k, job), = load(f.a).encoding_jobs.items()
    if change == 'size':
        assert job['source_content_sha256'] == hashlib.sha256(f.variant).hexdigest()
    else:
        assert load(f.a).encoding_jobs == jobs


def test_open_job_without_validator_is_fetched_again(film):
    """Without `ETag` and `Last-Modified` the run loads every time (spec §5.2); no skip by size alone."""
    f = film
    f.lm = None
    pending_first_run(f)
    f.query = '&1001='
    assert f.download().pending == {f.destination} and f.bytes == len(f.body)


def test_waiting_complete_raw_file_without_job_is_not_fetched_again(film, monkeypatch):
    """A complete raw file whose job was not stored (error between download and queue) serves as source cache."""
    from upb_sync_core.media import encoding
    f = film
    with monkeypatch.context() as m:
        m.setattr(encoding, 'enqueue', lambda *a, **kw: (_ for _ in ()).throw(OSError('synthetic-enqueue-error')))
        assert not f.download().complete and f.bytes == len(f.body)
    (key, before), = load(f.a).parts.items()
    assert before['complete'] and not load(f.a).encoding_jobs
    f.query = '&1001='
    r = f.download()
    assert r.complete and r.pending == {f.destination} and f.bytes == 0
    (k, job), = load(f.a).encoding_jobs.items()
    assert job['inputs'] == [key] and job['source_content_sha256'] == before['sha256']
    assert load(f.a).parts[key]['source_identity'] == job['source_identity']
    assert f.encode()[1].complete and f.starts == 1


@pytest.mark.parametrize('rotate', ['number', 'number_and_token'])
def test_encoded_file_is_not_fetched_again_when_only_the_v3_query_changes(film, rotate):
    """D530 (user 2026-11-10): an encoded ViMP file with the same source path, target and validators stays without a
    body; target bytes and mtime stay."""
    f = film
    first = first_run(f)
    original = f.destination.read_bytes(), f.destination.stat().st_mtime_ns
    for n in (1001, 1002):
        f.query = f'&{n}='
        if rotate == 'number_and_token':
            f.token = secrets.token_hex(16)
        r = f.download()
        assert r.complete and r.files == {f.destination} and not r.pending
        assert f.bytes == 0 and f.encode() == {}
        assert load(f.a).files[0] == first and not load(f.a).parts
        assert (f.destination.read_bytes(), f.destination.stat().st_mtime_ns) == original


@pytest.mark.parametrize('change', ['size', 'last_modified', 'etag', 'no_validator'])
def test_encoded_file_with_changed_or_missing_validator_is_fetched_again(film, change):
    """A changed size, `Last-Modified` or strong `ETag` stays a change; without a naming version the run loads every
    time (spec §5.2)."""
    f = film
    if change == 'etag':
        f.etag = '"v1"'
    if change == 'no_validator':
        f.lm = None
    first_run(f)
    f.query = '&1001='
    if change == 'size':
        f.body = f.variant
    elif change == 'last_modified':
        f.lm = 'Tue, 27 Oct 2026 12:00:00 GMT'
    elif change == 'etag':
        f.etag = '"v2"'
    r = f.download()
    assert r.complete and f.bytes == len(f.body)
    if change == 'size':
        assert r.pending == {f.destination} and f.encode()[1].complete and f.starts == 1
    else:
        assert r.files == {f.destination} and f.encode() == {}  # same bytes: byte comparison keeps the encoding


@pytest.mark.parametrize('resource', ['key', 'format'])
@pytest.mark.parametrize('contradiction', ['size', 'last_modified'])
def test_equal_strong_etag_does_not_override_another_size_or_date(film, resource, contradiction):
    """Review PVR-R1: without the address binding an equal strong `ETag` of another resource must not hide a changed
    size or `Last-Modified`; the file is loaded again."""
    f = film
    f.etag = '"v1"'
    first_run(f)
    if resource == 'key':
        f.key = secrets.token_hex(16)
    else:
        f.format = 'source'
    if contradiction == 'size':
        f.body = f.variant
    else:
        f.lm = LM2
    r = f.download()
    assert r.complete and f.bytes == len(f.body)
    if contradiction == 'size':
        assert r.pending == {f.destination} and f.encode()[1].complete and f.starts == 1
    else:
        assert r.files == {f.destination} and f.encode() == {}


def test_two_waiting_raw_files_of_foreign_identities_give_no_cache(film, monkeypatch):
    """Review PVR-R2: two complete waiting raw files of this source and target under other identities are ambiguous;
    neither serves as cache, the body is loaded again."""
    f = film
    first_run(f)
    key, part = cache_after_commit_error(f, monkeypatch)
    s = load(f.a)
    s.parts[key]['source_identity'] = 'a'*64
    s.parts['f'*16] = {**s.parts[key], 'source_identity': 'b'*64}
    f.a.write_part(part.with_name('f'*16+'.part'), [f.body])
    save(f.a, s)
    f.query = '&1002='
    r = f.download()
    assert r.complete and r.files == {f.destination} and f.bytes == len(f.body)
