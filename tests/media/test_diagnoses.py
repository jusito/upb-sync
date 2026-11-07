"""Diagnoses distinguish real errors without emitting source values."""

import json

import httpx
import pytest

from helpers.policy_cases import P7_URL, V1_URL, V
from upb_sync_core.storage.storage import Storage, SecretInOutput
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.secret.register import MAX_PENDING
from upb_sync.media import Kind, MediaLink, process
from upb_sync_core.media.download import MediaError
from upb_sync.media.vimp import prepare
from upb_sync_core.net.response import NetError
from upb_sync.sources.base import Environment


def _environment(net, tmp_path):
    return Environment(net.client, net.context, Storage(tmp_path, net.register, net.log),
                    net.log, net.register)


def _channels(net):
    return json.dumps(net.log_lines()) + net.log._stderr.getvalue()


def _without_chain(exc):
    assert exc.__cause__ is None and exc.__context__ is None


@pytest.mark.parametrize(('change', 'step'), [
    ('sources', 'vimp_sources'), ('json', 'vimp_sources'),
    ('registrierung', 'vimp_reg_query'), ('auswahl', 'vimp_source_choice'),
    ('path', 'vimp_media_path'), ('playercomm', 'vimp_playercomm'),
    ('duration', 'vimp_duration'), ('embed_status', 'vimp_embed_status'),
    ('playercomm_status', 'vimp_playercomm_status'),
])
def test_vimp_structure_error_show_the_step(net, tmp_path, change, step):
    secret = 'synthetic-vimp-source-secret'
    token = 'synthetic-vimp-query-secret'
    src = f'{V}/getMedium/{secret}.mp4?format&token={token}'
    sources = [{'src': src, 'height': 720}]
    if change == 'registrierung':
        sources[0]['src'] += '&other=abc'
    if change == 'auswahl':
        sources[0].pop('height')
    if change == 'path':
        sources[0]['src'] = f'{V}/private-{secret}?token={token}'
    text = f'sources: {json.dumps(sources)}; jQuery.get("/media/playercomm?action=mediaview&context=embeded&id=4711&token={token}"); videoDuration: 3;'
    if change == 'sources':
        text = text.replace('sources:', f'private-{secret}:')
    if change == 'json':
        text = f'sources: ["{secret}", broken'
    if change == 'playercomm':
        text = text.replace('jQuery.get', 'privateCall')
    if change == 'duration':
        text = text.replace('videoDuration', 'privateDuration')
    net.server.route('GET', 'videos.uni-paderborn.de', '/media/embed',
                      status=503 if change == 'embed_status' else 200, body=text.encode())
    net.server.route('GET', 'videos.uni-paderborn.de', '/media/playercomm',
                      status=503 if change == 'playercomm_status' else 200)
    link = MediaLink(Kind.VIMP, V1_URL, 1, tmp_path / f'data/private-{secret}', 106)
    with pytest.raises(MediaError) as info:
        prepare(link, net)
    assert info.value.error == ErrorCode.VIMP_STRUCTURE
    assert info.value.step == step
    _without_chain(info.value)
    r = process([link], _environment(net, tmp_path))
    assert r.error == (ErrorCode.VIMP_STRUCTURE,)
    z = net.log_lines()[-1]
    assert z['step'] == step and z['ids'] == [1, 106]
    assert secret not in _channels(net) and token not in _channels(net)


@pytest.mark.parametrize(('kind', 'step'), [
    ('path', 'secret_path'), ('json', 'secret_json'),
    ('strom', 'secret_stream'), ('abschluss', 'secret_stream_completion'),
    ('part', 'secret_part_stream'), ('teilabschluss', 'secret_part_completion'),
    ('resume', 'secret_part_resume'),
])
def test_secret_protection_shows_location_without_secret(net, tmp_path, kind, step):
    secret = 'synthetic-write-secret'
    net.register.remember(secret)
    a = Storage(tmp_path, net.register, net.log)
    destination = tmp_path / ('state/parts/0123456789abcdef.part' if kind in ('part', 'teilabschluss', 'resume') else 'data/safe.txt')
    encoded = ''.join(f'&#{ord(c)};' for c in secret)[:-1].encode()
    if kind == 'resume':
        destination.parent.mkdir(parents=True)
        destination.write_bytes(secret.encode())  # Old inventory is checked again before resumption.
    with pytest.raises(SecretInOutput) as info:
        if kind == 'path':
            a.write(destination.with_name(secret), b'safe')
        elif kind == 'json':
            a.write_json(destination, {'private': secret})
        elif kind in ('part', 'teilabschluss', 'resume'):
            a.write_part(destination, [] if kind == 'resume' else [encoded if kind == 'teilabschluss' else secret.encode()],
                           append=kind == 'resume')
        else:
            a.write_stream(destination, [encoded if kind == 'abschluss' else secret.encode()])
    assert info.value.step == step
    assert net.log_lines()[-1]['step'] == step
    comparison = 'variant_finding' if kind in ('strom', 'abschluss', 'part', 'teilabschluss', 'resume') else None
    assert info.value.comparison == comparison
    assert net.log_lines()[-1].get('comparison') == comparison
    assert secret not in _channels(net)
    assert not destination.exists() and not list(tmp_path.rglob('.tmp-*'))


@pytest.mark.parametrize(('phase', 'type', 'klass'), [
    ('kopf', httpx.ConnectError, 'connect_error'),
    ('kopf', httpx.ReadTimeout, 'read_timeout'),
    ('kopf', httpx.PoolTimeout, 'pool_timeout'),
    ('kopf', httpx.WriteTimeout, 'write_timeout'),
    ('kopf', httpx.ConnectTimeout, 'connect_timeout'),
    ('kopf', httpx.ProxyError, 'proxy_error'),
    ('kopf', httpx.TransportError, 'transport_error'),
    ('body', httpx.ReadError, 'read_error'),
    ('body', httpx.RemoteProtocolError, 'remote_protocol_error'),
    ('body', httpx.ReadTimeout, 'read_timeout'),
    ('body', httpx.TimeoutException, 'timeout'),
    ('body', httpx.TransportError, 'transport_error'),
])
def test_net_phase_class_and_request_counter(net, tmp_path, monkeypatch, phase, type, klass):
    secret = 'synthetic-private-exception-url-and-title'

    class Stream(httpx.SyncByteStream):
        def __iter__(self):
            yield b'safe'
            raise type(f'https://private.example/{secret}?token={secret}')

    def send(_):
        if phase == 'kopf':
            raise type(f'https://private.example/{secret}?token={secret}')
        return httpx.Response(200, stream=Stream())

    monkeypatch.setattr(net.client._transport, 'send', send)
    with pytest.raises(NetError) as info:
        with net.client.send('GET', P7_URL, course=1) as reply:
            reply.content(1000)
    _without_chain(info.value)
    assert info.value.kind == ('timeout' if issubclass(type, httpx.TimeoutException) else 'net')
    diagnosis = [z for z in net.log_lines() if z.get('step') == {'kopf': 'net_head', 'body': 'net_body'}[phase]]
    assert len(diagnosis) == 1 and diagnosis[0]['comparison'] == klass
    assert diagnosis[0]['ids'] == [1]
    net.log.net_completion('panda')  # A client without a source counts in the None bucket.
    assert sum('method' in z for z in net.log_lines()) == 1
    assert net.log._net[(None, 'sent')] == 1
    assert secret not in _channels(net)
    assert secret not in repr(info.value.args)


def test_secret_in_file_entry_prevents_replace(net, tmp_path):
    from upb_sync_core.storage.state import State
    from upb_sync_core.media.download import Download, Loader

    u = _environment(net, tmp_path)
    destination = tmp_path / 'data/safe.txt'
    u.storage.write(destination, b'alt')
    secret = 'synthetic-metadata-secret'
    net.register.remember(secret)
    r = Download(None, '', '/safe', {'etag': secret, 'size': 3, 'last_modified': None})
    loader = Loader(net.client, u.storage, State())
    with pytest.raises(SecretInOutput) as info:
        u.storage.write_stream(destination, [b'neu'], before_replace=lambda temp, digest: loader.check_entry(r, destination, digest))
    assert info.value.step == 'secret_file_entry'
    assert destination.read_bytes() == b'alt'
    assert not list(tmp_path.rglob('.tmp-*'))
    assert secret not in _channels(net)


def test_media_secret_error_stays_with_cmid_correlated(net, tmp_path):
    from helpers.media_routes import range_route
    from urllib.parse import urlsplit

    secret = 'synthetic-stream-secret'
    net.register.remember(secret)
    url = urlsplit(P7_URL)
    net.server.routes[('GET', url.hostname, url.path)] = range_route(secret.encode())
    u = _environment(net, tmp_path)
    r = process([MediaLink(Kind.FILE, P7_URL, 1, tmp_path/'data/kurs', 106)], u)
    assert r.error == (ErrorCode.SECRET_IN_OUTPUT,)
    assert net.log_lines()[-1]['step'] == 'secret_part_stream'
    assert net.log_lines()[-1]['ids'] == [1, 106]
    assert secret not in _channels(net)
    assert not list((tmp_path/'state').rglob('*.part'))


def test_media_boundaries_correlate_download_and_late_encoding(net, tmp_path, monkeypatch):
    from contextlib import contextmanager
    from helpers.media_routes import range_route
    from urllib.parse import urlsplit
    from upb_sync_encode_videos import encoding_service
    from upb_sync_core.net.subprocesses import FfmpegError

    url = urlsplit(P7_URL)
    net.server.routes[('GET', url.hostname, url.path)] = range_route(b'video')
    u = _environment(net, tmp_path)
    link = MediaLink(Kind.VIDEO, P7_URL, 1, tmp_path / 'data/kurs', 106)
    assert process([link], u).complete

    @contextmanager
    def error(*args, **kw):
        raise FfmpegError(ErrorCode.FFMPEG_ERROR)
        yield

    monkeypatch.setattr(encoding_service, 'encode_stream', error)
    service = encoding_service.Service(tmp_path, net.log, wait=lambda s: None)
    service.start(heartbeat=False)
    try:
        service.tick()
    finally:
        service.terminate()
    assert any(z.get('step') == 'media_start' and z['ids'] == [1, 106] for z in net.log_lines())
    (start,) = [z for z in net.log_lines() if z.get('step') == 'job_start']
    (discarded,) = [z for z in net.log_lines() if z.get('step') == 'job_discarded']
    assert start['ids'] == discarded['ids'] == [1, 106] and discarded['error'] == 'ffmpeg_error'


def test_youtube_version_diagnosis_preserved_until_log(net, tmp_path, clips):
    from helpers.media_routes import youtube_replay, range_route
    from helpers.policy_cases import YT_LINK

    youtube_replay(net, clips)
    normal = range_route(clips['video'].read_bytes())

    def false(req):
        r = normal(req)
        r.header['Content-Range'] = 'synthetic-private-response-text'
        return r

    net.server.routes[('GET', 'rr1---sn-test.googlevideo.com', '/videoplayback')] = false
    u = _environment(net, tmp_path)
    r = process([MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path/'data/kurs', 106)], u)
    assert r.error == (ErrorCode.YOUTUBE_VERSION,)
    z = net.log_lines()[-1]
    assert z['step'] == 'youtube_first_head' and z['ids'] == [1, 106]
    assert 'synthetic-private' not in _channels(net)
    assert not list((tmp_path/'state').rglob('*.part'))


@pytest.mark.parametrize(('kind', 'comparison'), [
    ('muster', 'variant_finding'),
    ('grenze', 'open_encoding_boundary'),
    ('beide', 'variant_finding_and_encoding_boundary'),
])
def test_secret_reasons_reach_jsonl_and_stderr_with_cmid(net, tmp_path, kind, comparison):
    from helpers.media_routes import range_route
    from urllib.parse import urlsplit

    secret = b'deadbeefcafebabe'
    net.register.remember(secret)
    boundary = b'&#x' + b'0' * (MAX_PENDING - 3)
    payload = {'muster': secret, 'grenze': boundary + b'0', 'beide': boundary + secret}[kind]
    assert net.register.contains(payload) is (kind != 'grenze')
    url = urlsplit(P7_URL)
    net.server.routes[('GET', url.hostname, url.path)] = range_route(payload)
    u = _environment(net, tmp_path)
    r = process([MediaLink(Kind.FILE, P7_URL, 1, tmp_path/'data/kurs', 106)], u)
    assert r.error == (ErrorCode.SECRET_IN_OUTPUT,)
    lines = net.log_lines()
    diagnosis = [z for z in lines if z.get('step') == 'secret_part_stream']
    assert len(diagnosis) == 2  # Storage and the subsequent correlated media message.
    assert all(z['comparison'] == comparison and z['error'] == 'secret_in_output' for z in diagnosis)
    assert diagnosis[-1]['ids'] == [1, 106]
    stderr = net.log._stderr.getvalue()
    correlated = [z for z in stderr.splitlines() if 'step=secret_part_stream' in z and 'ids=[1, 106]' in z]
    assert len(correlated) == 1 and f'comparison={comparison}' in correlated[0]
    assert secret.decode() not in _channels(net)
    assert len([z for z in lines if 'method' in z]) == sum(net.log._net.values())
    assert not list((tmp_path/'state').rglob('*.part'))


@pytest.mark.parametrize('comparison', [None, 'synthetic-private-diagnostic-text'])
def test_legacy_secret_error_without_free_diagnosis_pass_on(net, tmp_path, monkeypatch, comparison):
    from upb_sync_core.media.download import Loader

    def error(*args, **kwargs):
        if comparison is None:
            raise SecretInOutput('secret_part_stream')
        raise SecretInOutput('secret_part_stream', comparison=comparison)

    monkeypatch.setattr(Loader, 'load', error)
    r = process([MediaLink(Kind.FILE, P7_URL, 1, tmp_path/'data/kurs', 106)], _environment(net, tmp_path))
    assert r.error == (ErrorCode.SECRET_IN_OUTPUT,)
    line = net.log_lines()[-1]
    assert line['step'] == 'secret_part_stream' and line['ids'] == [1, 106]
    assert 'comparison' not in line
    assert 'synthetic-private' not in _channels(net)


# Plan ops-diagnostics OD11, OD13 (D66, D74): cause class and file class in the error line, no source values.

def _state_text(tmp_path):
    path = tmp_path / 'state/state.json'
    return path.read_text() if path.exists() else ''


@pytest.mark.parametrize('location,klass', [
    ('/login/index.php?token=synthetic-location-query-secret', 'login_redirect'),
    ('/synthetic-location-path-secret/x.pdf?token=synthetic-location-query-secret', 'redirect'),
])
def test_redirect_cause_without_location_or_status_in_the_error_line(net, tmp_path, location, klass):
    from urllib.parse import urlsplit

    u = urlsplit(P7_URL)
    net.server.route('GET', u.hostname, u.path, status=303, header={'Location': location})
    dir = tmp_path / 'data/kurs'
    r = process([MediaLink(Kind.FILE, P7_URL, 1, dir, 77)], _environment(net, tmp_path))
    assert r.error == (ErrorCode.DOWNLOAD_REPLY,)
    lines = net.log_lines()
    (error,) = [z for z in lines if z.get('error') == 'download_reply']
    assert (error['comparison'], error['file_class'], error['ids']) == (klass, 'pdf', [1, 77])
    assert 'status' not in error and error['step'] == 'media_download'
    (request,) = [z for z in lines if z.get('rule') == 'P7']
    assert request['status'] == 303
    for secret in ('synthetic-location-path-secret', 'synthetic-location-query-secret'):
        assert secret not in _channels(net) and secret not in _state_text(tmp_path)
    assert len([a for a in net.server.requests if a.path.startswith('/login')]) == 0


@pytest.mark.parametrize('kind,klass', [(Kind.FILE, 'office'), (Kind.VIDEO, 'video')])
def test_file_class_instead_of_a_secret_name(net, tmp_path, kind, klass):
    from helpers.policy_cases import P
    from urllib.parse import urlsplit
    from upb_sync_core.net.context import Origin

    name = 'synthetic-file-name-secret'
    url = P + f'/pluginfile.php/55/mod_resource/content/0/{name}.' + ('docx' if kind == Kind.FILE else 'mp4')
    net.context.remember_link(url, Origin('P5', 1))
    u = urlsplit(url)
    net.server.route('GET', u.hostname, u.path, status=500)
    r = process([MediaLink(kind, url, 1, tmp_path / 'data/kurs', 78)], _environment(net, tmp_path))
    assert r.error == (ErrorCode.DOWNLOAD_REPLY,)
    (error,) = [z for z in net.log_lines() if z.get('error') == 'download_reply']
    assert (error['comparison'], error['file_class']) == ('status', klass)
    assert name not in _channels(net) and name not in _state_text(tmp_path)


def test_error_before_a_known_target_has_no_file_class(net, tmp_path):
    """ViMP structure errors happen before the target is known: no `file_class`."""
    net.server.route('GET', 'videos.uni-paderborn.de', '/media/embed', status=503)
    link = MediaLink(Kind.VIMP, V1_URL, 1, tmp_path / 'data/kurs/vimp', 106)
    process([link], _environment(net, tmp_path))
    (error,) = [z for z in net.log_lines() if z.get('error') == 'vimp_structure']
    assert 'file_class' not in error


def test_moodle_page_in_a_folder_is_an_incomplete_area_without_a_file(net, tmp_path):
    """OD15: `moodle_page` with `file_class=html`, no part and no file; the old file stays."""
    from helpers.policy_cases import P
    from urllib.parse import urlsplit
    from upb_sync_core.net.context import Origin
    from upb_sync_core.storage.state import load

    url = P + '/pluginfile.php/9600005/mod_folder/content/0/index.html'
    net.context.remember_link(url, Origin('P5', 1))
    net.server.route('GET', 'panda.uni-paderborn.de', urlsplit(url).path,
                     body=b'<html><body id="page-login-index"></body></html>', header={'Content-Type': 'text/html'})
    u = _environment(net, tmp_path)
    dir = tmp_path / 'data/kurs/ordner'
    u.storage.write(dir / 'index.html', b'alt')
    r = process([MediaLink(Kind.FILE, url, 1, dir, 3536172)], u)
    assert not r.complete and r.error == (ErrorCode.DOWNLOAD_REPLY,)
    (error,) = [z for z in net.log_lines() if z.get('error') == 'download_reply']
    assert (error['comparison'], error['file_class'], error['ids']) == ('moodle_page', 'html', [1, 3536172])
    assert (dir / 'index.html').read_bytes() == b'alt'
    assert not list((tmp_path / 'state').rglob('*.part')) and load(u.storage).parts == {}


def test_html_from_y3_is_html_type_on_the_youtube_path(net, tmp_path, clips):
    """Code review round 1 (OD-R2): plan §5 and OD15, HTML from Y3 is `download_reply` with `html_type`."""
    from helpers.media_routes import range_route, youtube_replay
    from helpers.policy_cases import YT_LINK

    youtube_replay(net, clips)

    def media(req):
        return range_route(clips['video'].read_bytes(), **{'Content-Type': 'text/html'})(req)

    net.server.routes[('GET', 'rr1---sn-test.googlevideo.com', '/videoplayback')] = media
    r = process([MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path / 'data/kurs', 81)], _environment(net, tmp_path))
    assert r.error == (ErrorCode.DOWNLOAD_REPLY,)
    (error,) = [z for z in net.log_lines() if z.get('level') == 'error']
    assert (error['error'], error['comparison'], error['file_class']) == ('download_reply', 'html_type', 'video')
    assert not list((tmp_path / 'state').rglob('*.part')) and not (tmp_path / 'data/kurs').exists()


def test_other_y3_head_errors_stay_youtube_version(net, tmp_path, clips):
    from helpers.media_routes import range_route, youtube_replay
    from helpers.policy_cases import YT_LINK

    youtube_replay(net, clips)

    def media(req):
        return range_route(clips['video'].read_bytes(), **{'Content-Encoding': 'gzip'})(req)

    net.server.routes[('GET', 'rr1---sn-test.googlevideo.com', '/videoplayback')] = media
    r = process([MediaLink(Kind.YOUTUBE, YT_LINK, 1, tmp_path / 'data/kurs', 81)], _environment(net, tmp_path))
    assert r.error == (ErrorCode.YOUTUBE_VERSION,)
    (error,) = [z for z in net.log_lines() if z.get('level') == 'error']
    assert error['step'] == 'youtube_encoding' and 'comparison' not in error


@pytest.mark.parametrize('head,error,step,comparison', [
    ({'content-range': 'bytes 0-0/10', 'content-type': 'text/html'}, ErrorCode.DOWNLOAD_REPLY, None, 'html_type'),
    ({'content-range': 'bytes x', 'content-type': 'video/mp4'}, ErrorCode.YOUTUBE_VERSION, 'youtube_first_head', None),
    ({'content-range': 'bytes 0-0/10', 'content-type': 'video/mp4', 'content-length': '5'}, ErrorCode.YOUTUBE_VERSION,
     'youtube_first_head', None),
])
def test_y3_piece_check_passes_only_html_type_through(net, tmp_path, head, error, step, comparison):
    from types import SimpleNamespace
    from upb_sync_core.media.download import Loader
    from upb_sync_core.storage.state import State

    loader = Loader(net.client, Storage(tmp_path, net.register, net.log), State())
    with pytest.raises(MediaError) as info:
        loader._check_piece(SimpleNamespace(status=206, head=head), 0, 0, 10)
    assert (info.value.error, info.value.step, info.value.comparison) == (error, step, comparison)
