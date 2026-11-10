"""ViMP follow-up runs and proof-bound migration through the productive loader."""

import json
import secrets
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from helpers.media_routes import range_route
from helpers.policy_cases import V, V1_URL
from upb_sync_core.storage.storage import Storage, SecretInOutput
from upb_sync_core.storage.state import load, save
from upb_sync.media import Kind, MediaLink, process
from helpers.encoding_service import encode_jobs
from upb_sync_core.media.download import Loader, MediaError, _source_identity, sha256
from upb_sync_core.net.response import Reply
from upb_sync_core.net.client import PolicyRejected
from upb_sync_core.net.context import Origin, Role
from upb_sync.sources.base import Environment
from helpers.hash_oracle import hash_oracle  # noqa: F401  (DP2: digests written equal a fresh read)

pytestmark = pytest.mark.usefixtures("hash_oracle")


@pytest.fixture
def vimp(net, tmp_path, monkeypatch):
    a = Storage(tmp_path, net.register, net.log)
    key, token, new = (secrets.token_hex(16) for _ in range(3))
    for secret in (key, token, new):
        net.register.remember(secret)
    url = f'{V}/getMedium/{key}.mp4?format=mp4&token={token}'
    f = SimpleNamespace(n=net, a=a, url=url, token=token, new=new,
                        destination=tmp_path/'data/kurs/video.mp4', body=b'benign source bytes\0'*512,
                        was_read=0)
    original = Reply.stream

    def stream(reply, *args, **kwargs):
        for chunk in original(reply, *args, **kwargs):
            if reply.rule == 'V3':
                f.was_read += len(chunk)
            yield chunk

    monkeypatch.setattr(Reply, 'stream', stream)
    return f


def route(f, url=None, *, course=1, body=None, etag=None, last_modified='Mon, 26 Oct 2026 12:00:00 GMT'):
    url = url or f.url
    f.n.context.remember_link(url, Origin('V1', course))
    u = urlsplit(url)
    f.n.server.routes[('GET', u.hostname, u.path)] = range_route(
        f.body if body is None else body, etag=etag, last_modified=last_modified, **{'Content-Type':'video/mp4'})
    return url


def loader(f):
    return Loader(f.n.client, f.a, load(f.a))


def source(f, l, url=None, *, course=1, cmid=106):
    return l.load(url or f.url, course, f.destination, source_path=f'vimp/m{cmid}', resumption=False)


def confirmed(f):
    route(f)
    l = loader(f)
    r = source(f, l)
    f.a.write(f.destination, b'benign encoded result')
    l.enter(r, f.destination, sha256=sha256(f.destination), encoded=True)
    l.remove(r)
    f.was_read = 0
    return load(f.a).files[0]


def legacy_file(f):
    e = confirmed(f)
    state = load(f.a)
    state.files[0] = replace(e, source_identity=_source_identity(f.url))
    save(f.a, state)
    return state


def legacy_cache(f):
    route(f)
    l = loader(f)
    r = source(f, l)
    state = load(f.a)
    state.parts[r.entry_key]['source_identity'] = _source_identity(f.url)
    save(f.a, state)
    f.was_read = 0
    return r, state


def test_real_vimp_video_after_token_change_two_follow_up_runs_without_body_encoder(vimp, clips, monkeypatch):
    f = vimp
    f.body = clips['aac'].read_bytes()
    template = (Path(__file__).parents[1]/'fixtures/vimp/embed.html').read_text()
    link = MediaLink(Kind.VIMP, V1_URL, 1, f.destination.parent, 106)

    def page(token):
        url = f.url.replace(f.token, token)
        text = template.replace('__SOURCES__', json.dumps([{'src':url,'label':'720p'}]))
        text = text.replace('__PLAYERCOMM__', '/media/playercomm?action=mediaview&context=embeded&id=4711&token='+token)
        f.n.server.route('GET', 'videos.uni-paderborn.de', '/media/embed', body=text.encode())
        route(f, url)
        return url

    u = Environment(f.n.client, f.n.context, f.a, f.n.log, f.n.register)
    page(f.token)
    assert process([link], u).complete
    assert encode_jobs(f.a).files == {f.destination}
    before = f.destination.read_bytes(), f.destination.stat().st_mtime_ns
    for token in (f.new, secrets.token_hex(16)):
        url = page(token)
        f.was_read = 0
        state_now = f.n.state_now()
        new = replace(u)
        result = process([link], new)
        assert result.complete and result.files == {f.destination}
        assert f.was_read == 0 and load(f.a).encoding_jobs == {} and not result.pending
        assert f.n.state_now()[0] - state_now[0] == 3
        assert f.n.server.requests[-1].path == url.removeprefix(V)
        assert f.n.register.contains(token)
    assert (f.destination.read_bytes(), f.destination.stat().st_mtime_ns) == before
    for p in f.a.root.rglob('*'):
        if p.is_file():
            assert f.token.encode() not in p.read_bytes() and f.new.encode() not in p.read_bytes()
    assert f.token not in f.n.log._stderr.getvalue()


@pytest.mark.parametrize('case', ['key','path','format','leerform','unknown','zusaetzlich','reihenfolge','cmid','course'])
def test_address_differences_load_again_only_with_another_source_path(vimp, case):
    f = vimp
    old = confirmed(f)
    url = f.url.replace(f.token, f.new)
    course, cmid = 1, 106
    if case == 'key': url = url.replace('/getMedium/', '/getMedium/anderer-')
    if case == 'path': url = url.replace('.mp4?', '.andere.mp4?')
    if case == 'format': url = url.replace('format=mp4', 'format=source')
    if case == 'leerform': url = url.replace('format=mp4', 'format=')
    if case == 'unknown': url += '&selection=public-alpha'
    if case == 'zusaetzlich': url += '&flag'
    if case == 'reihenfolge': url = url.split('?')[0]+'?token='+f.new+'&format=mp4'
    if case == 'cmid': cmid = 107
    if case == 'course':
        course = 5
        f.n.context.set_role(course, Role.STUDENT)
    route(f, url, course=course)
    r = source(f, loader(f), url, course=course, cmid=cmid)
    assert r.source_identity != old.source_identity
    assert f.destination.read_bytes() == b'benign encoded result'
    if case == 'cmid':  # another source path stays another source
        assert not r.unchanged and f.was_read == len(f.body)
    else:  # D530 (user 2026-11-10): same source path, target and version decide, not the V3 address
        assert r.unchanged and f.was_read == 0 and load(f.a).files[0] == old


@pytest.mark.parametrize('query,rejected', [
    ('format=mp4&Token={t}', False), ('format=mp4&%74oken={t}', False),
    ('format=mp4&token={t}&token=second-token-value', True),
    ('format=mp4&token={t}&TOKEN=second-token-value', False),
    ('format=mp4&token={t}&%74oken=second-token-value', True),
    ('format=mp4&token={t}&x=first-value&x=second-value', True),
    ('format=mp4&opaque={t}', False), ('format=mp4&token=&opaque={t}', False),
    ('flag&&format=mp4&token={t}', True),
])
def test_ambiguous_or_missing_auth_role_stays_full_uri_bound(vimp, query, rejected):
    f = vimp
    f.url = f.url.split('?')[0]+'?'+query.format(t=f.token)
    if rejected:
        route(f)
        state_now = f.n.state_now()
        with pytest.raises(PolicyRejected): source(f, loader(f))
        assert f.n.state_now() == state_now and not (f.a.root/'state').exists()
        return
    confirmed(f)
    url = f.url.replace(f.token, f.new)
    route(f, url)
    r = source(f, loader(f), url)
    assert not r.unchanged and f.was_read == len(f.body)


@pytest.mark.parametrize('query', ['format&token={t}', 'format=&token={t}',
    'format=custom%2Flarge+profile&token={t}&unknown=public-value',
    'flag&format=mp4&token={t}&unknown=public-value'])
def test_token_change_on_unchanged_public_rawquery(vimp, query):
    f = vimp
    f.url = f.url.split('?')[0]+'?'+query.format(t=f.token)
    confirmed(f)
    url = f.url.replace(f.token, f.new)
    route(f, url)
    assert source(f, loader(f), url).unchanged and f.was_read == 0
    assert f.n.server.requests[-1].path == url.removeprefix(V)


def test_legacy_file_proof_lazy_upgrade_then_token_change(vimp):
    f = vimp
    before = legacy_file(f)
    r = source(f, loader(f))
    assert r.unchanged and f.was_read == 0
    updated = load(f.a).files[0]
    assert updated.source_identity != before.files[0].source_identity
    assert updated == replace(before.files[0], source_identity=r.source_identity)
    url = f.url.replace(f.token, f.new)
    route(f, url)
    assert source(f, loader(f), url).unchanged and f.was_read == 0


@pytest.mark.parametrize('case', ['token_geaendert','digest_fehlt','validator','lokal','kodiernachweis'])
def test_legacy_metadata_alone_allow_no_takeover(vimp, case):
    f = vimp
    state = legacy_file(f)
    url = f.url
    if case == 'token_geaendert': url = url.replace(f.token, f.new)
    if case == 'digest_fehlt': state.files[0].source_identity = None
    if case == 'kodiernachweis': state.files[0].encoded = False
    save(f.a, state)
    if case == 'lokal': f.destination.write_bytes(b'damaged')
    route(f, url, last_modified='Tue, 27 Oct 2026 12:00:00 GMT' if case=='validator' else 'Mon, 26 Oct 2026 12:00:00 GMT')
    r = source(f, loader(f), url)
    if case == 'kodiernachweis':
        assert not load(f.a).files[0].encoded
        assert load(f.a).files[0].source_identity == _source_identity(f.url)
    elif case in ('token_geaendert', 'digest_fehlt'):  # D530: the identity no longer decides for an encoded file
        assert r.unchanged and f.was_read == 0
    else:
        assert not r.unchanged and f.was_read == len(f.body)


def test_legacy_source_cache_saves_body_without_encoding_proof_and_is_migrated(vimp):
    f = vimp
    r, state = legacy_cache(f)
    result = source(f, loader(f))
    assert not result.unchanged and f.was_read == 0 and result.part.read_bytes() == f.body
    assert load(f.a).parts[r.entry_key]['source_identity'] == result.source_identity
    assert result.source_identity != state.parts[r.entry_key]['source_identity']
    url = f.url.replace(f.token, f.new)
    route(f, url)
    assert source(f, loader(f), url).part.read_bytes() == f.body and f.was_read == 0


@pytest.mark.parametrize('case', ['uri','hash','length','version','incomplete'])
def test_legacy_cache_requires_uri_length_hash_and_version(vimp, case):
    f = vimp
    r, state = legacy_cache(f)
    url = f.url
    if case == 'uri': url = url.replace(f.token, f.new)
    if case == 'hash': r.part.write_bytes(b'x'*len(f.body))
    if case == 'length': state.parts[r.entry_key]['length'] -= 1
    if case == 'version': state.parts[r.entry_key]['version']['last_modified'] = 'invalid old version'
    if case == 'incomplete': state.parts[r.entry_key]['complete'] = False
    save(f.a, state)
    route(f, url)
    result = source(f, loader(f), url)
    # D530: a complete waiting raw file with an equal, validated version serves even after an address change.
    assert not result.unchanged and f.was_read == (0 if case == 'uri' else len(f.body))
    assert result.part.read_bytes() == f.body


def test_legacy_cache_secret_check_before_migration(vimp):
    f = vimp
    r, state = legacy_cache(f)
    evil = (f.token.encode()+b'x'*len(f.body))[:len(f.body)]
    r.part.write_bytes(evil)
    state.parts[r.entry_key]['sha256'] = sha256(r.part)
    save(f.a, state)
    before = (f.a.root/'state/state.json').read_bytes()
    with pytest.raises(SecretInOutput): source(f, loader(f))
    assert not r.part.exists() and f.was_read == 0
    assert (f.a.root/'state/state.json').read_bytes() == before
    assert f.token not in f.n.log._stderr.getvalue()


@pytest.mark.parametrize('case', ['ambiguous','fremdes_ziel','fremder_quellpfad'])
def test_partial_proofs_are_not_false_assigned_or_deleted(vimp, case):
    f = vimp
    r, state = legacy_cache(f)
    if case == 'ambiguous':
        state.parts['f'*16] = dict(state.parts[r.entry_key])
        f.a.write_part(r.part.with_name('f'*16+'.part'), [f.body])
    if case == 'fremdes_ziel': state.parts[r.entry_key]['target'] = 'data/anderer-kurs/video.mp4'
    if case == 'fremder_quellpfad': state.parts[r.entry_key]['source_path'] = 'vimp/m107'
    save(f.a, state)
    before = {p:p.read_bytes() for p in (f.a.root/'state').rglob('*') if p.is_file()}
    with pytest.raises(MediaError): source(f, loader(f))
    assert all(p.read_bytes()==b for p,b in before.items())


@pytest.mark.parametrize('case', ['subsources','role','course','host','port','userinfo'])
def test_cache_replaces_no_real_policy_release(vimp, case):
    f = vimp
    confirmed(f)
    url, course = f.url, 1
    if case == 'subsources': f.n.context._links.clear()
    if case == 'role': f.n.context.set_role(1, Role.TEACHING)
    if case == 'course': course = 5
    if case == 'host': url = url.replace('videos.uni-paderborn.de', 'evil.example')
    if case == 'port': url = url.replace('videos.uni-paderborn.de', 'videos.uni-paderborn.de:444')
    if case == 'userinfo': url = url.replace('https://', 'https://user@')
    before = (f.a.root/'state/state.json').read_bytes()
    state_now = f.n.state_now()
    with pytest.raises(PolicyRejected): source(f, loader(f), url, course=course)
    assert f.n.state_now() == state_now and f.was_read == 0
    assert (f.a.root/'state/state.json').read_bytes() == before


def test_v3_proof_is_needed_not_only_matching_url(vimp, monkeypatch):
    f = vimp
    confirmed(f)
    original = f.n.client.send

    def different(*args, **kwargs):
        reply = original(*args, **kwargs)
        reply.rule = 'P7'
        return reply

    monkeypatch.setattr(f.n.client, 'send', different)
    before = (f.a.root/'state/state.json').read_bytes()
    with pytest.raises(MediaError): source(f, loader(f))
    assert f.was_read == 0 and (f.a.root/'state/state.json').read_bytes() == before


def test_default_port_and_request_form_on_token_change(vimp):
    f = vimp
    confirmed(f)
    url = f.url.replace(f.token, f.new).replace('videos.uni-paderborn.de', 'videos.uni-paderborn.de:443')
    route(f, url)
    assert source(f, loader(f), url).unchanged and f.was_read == 0


def test_changed_format_or_query_value_with_the_same_version_stays_unchanged(vimp):
    f = vimp
    f.url = f.url.replace('format=mp4', 'format&selection=first-value')
    confirmed(f)
    for url in (f.url.replace('format&', 'format=&'), f.url.replace('first-value', 'second-value')):
        route(f, url)
        f.was_read = 0
        # D530 (user 2026-11-10): with the same source path, target and version the encoded file stays unchanged; the
        # residual risk of new content under the same size and `Last-Modified` is accepted.
        assert source(f, loader(f), url).unchanged and f.was_read == 0
    route(f, url, last_modified='Tue, 27 Oct 2026 12:00:00 GMT')
    assert not source(f, loader(f), url).unchanged and f.was_read == len(f.body)


@pytest.mark.parametrize('legacy', [False, True])
def test_moved_vimp_cache_keeps_key_and_newer_adapterstate(vimp, legacy):
    f = vimp
    r, state = legacy_cache(f)
    if not legacy:
        # The first download already delivers the new proof before the fixture resets it.
        state.parts[r.entry_key]['source_identity'] = r.source_identity
    f.destination = f.destination.with_name('verschoben.mp4')
    state.parts[r.entry_key]['target'] = str(f.destination.relative_to(f.a.root))
    state.courses['1'] = {'semester':'WS2026-27'}
    state.fetches['panda-month-view'] = {'fetched':'2026-10-28T10:00:00Z'}
    save(f.a, state)
    url = f.url if legacy else f.url.replace(f.token, f.new)
    route(f, url)
    result = source(f, loader(f), url)
    assert result.entry_key == r.entry_key and result.part == r.part and f.was_read == 0
    afterwards = load(f.a)
    assert afterwards.courses == state.courses and afterwards.fetches == state.fetches
    assert afterwards.parts[r.entry_key]['target'] == state.parts[r.entry_key]['target']
