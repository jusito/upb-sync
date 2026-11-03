"""Öffentliche ViMP-Metadaten dürfen keine Secretfilter aktivieren."""

import json
import secrets
from urllib.parse import urlencode, urlsplit

import pytest

from helpers.policy_cases import V, V1_URL
from panda_sync.storage.storage import Storage, SecretInOutput
from panda_sync.output.errors import ErrorCode
from panda_sync.secret.register import SecretRegister
from panda_sync.media import Kind, MediaLink
from panda_sync.media.download import MediaError
from panda_sync.media.vimp import _register, prepare
from panda_sync.net.client import PolicyRejected
from tests.secret.test_channels import Scanner, _variants

KEY = 'synthetic-medium-key-protected'
TOKEN = 'synthetic-token-protected'


def _embed(net, *, source=None, playercomm=None):
    source = source or f'{V}/getMedium/{KEY}.mp4?format=mp4&token={TOKEN}'
    playercomm = playercomm or f'/media/playercomm?action=mediaview&context=embeded&id=1&token={TOKEN}'
    text = f'sources: {json.dumps([{"src":source,"height":720}])}; jQuery.get("{playercomm}"); videoDuration: 3;'
    net.server.route('GET', 'videos.uni-paderborn.de', '/media/embed', body=text.encode())
    return source


@pytest.mark.parametrize(('host', 'site'), [
    (V, 'source'), (V.replace('videos', 'VIDEOS'), 'source'), (V+':443', 'source'),
    (V, 'playercomm'), (V+':443', 'playercomm'),
])
def test_format_mp4_and_short_public_id_are_no_secrets(net, tmp_path, host, site):
    url = (f'{host}/getMedium/{KEY}.mp4?format=mp4&token={TOKEN}' if site == 'source'
           else f'{host}/media/playercomm?action=mediaview&context=embeded&id=1&token={TOKEN}')
    source = _embed(net, **{site:url})
    link = MediaLink(Kind.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106)
    assert prepare(link, net) == (source, 3)
    assert len(net.server.requests) == 2
    assert net.register.contains(KEY) and net.register.contains(TOKEN)
    destination = tmp_path/'data/public.txt'
    text = 'Normales mp4: mediaview embeded 1'
    Storage(tmp_path, net.register, net.log).write(destination, text)
    assert destination.read_text() == text


@pytest.mark.parametrize('host', [V, V+':443'])
@pytest.mark.parametrize('format_value', ['q', 'z7', None], ids=['kurz_q', 'kurz_z7', 'dynamisch_lang'])
def test_format_from_player_page_unchanged_until_v3_without_secret_registration(net, tmp_path, host, format_value):
    format_value = format_value if format_value is not None else 'synthetic-format-' + secrets.token_hex(12) + '/+'
    query = urlencode({'token': TOKEN, 'format': format_value})
    source = _embed(net, source=f'{host}/getMedium/{KEY}.mp4?{query}')
    link = MediaLink(Kind.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106)
    assert prepare(link, net) == (source, 3)
    assert net.register.contains(KEY) and net.register.contains(TOKEN)
    assert not net.register.contains(format_value)
    with net.client.send('GET', source, kurs=1) as reply:
        assert reply.status == 200
    assert [urlsplit(a.path).path for a in net.server.requests] == [
        '/media/embed', '/media/playercomm', f'/getMedium/{KEY}.mp4',
    ]
    assert net.server.requests[-1].path == f'/getMedium/{KEY}.mp4?{query}'
    destination = tmp_path/'data/public.txt'
    Storage(tmp_path, net.register, net.log).write(destination, format_value)
    assert destination.read_text() == format_value


@pytest.mark.parametrize('format_value', ['mp4', 'q'])
def test_format_role_does_not_widen_authority_policy(net, tmp_path, format_value):
    source = _embed(net, source=f'{V.replace("videos", "VIDEOS")}/getMedium/{KEY}.mp4?format={format_value}&token={TOKEN}')
    link = MediaLink(Kind.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106)
    assert prepare(link, net)[0] == source
    assert not net.register.contains(format_value)
    state_now = net.state_now()
    with pytest.raises(PolicyRejected) as info:
        net.client.send('GET', source, kurs=1)
    assert info.value.error == ErrorCode.POLICY_URL
    assert net.state_now() == state_now


def test_public_playercomm_words_poison_filter_not(net, tmp_path):
    _register(f'{V}/media/playercomm?action=mediaview&context=embeded&id=4711&token={TOKEN}', net.register)
    destination = tmp_path/'data/public.txt'
    Storage(tmp_path, net.register, net.log).write(destination, 'mediaview embeded 4711')
    assert destination.read_text() == 'mediaview embeded 4711'


@pytest.mark.parametrize(('url', 'step'), [
    (f'{V}/getMedium/abc.mp4?format=mp4&token={TOKEN}', 'vimp_reg_medienkey'),
    (f'{V}/getMedium/.mp4?format=mp4&token={TOKEN}', 'vimp_reg_medienkey'),
    (f'{V}/getMedium/{KEY}.mp4?format=mp4&token=abc', 'vimp_reg_token'),
    (f'{V}/getMedium/{KEY}.mp4?format=mp4&token=', 'vimp_reg_token'),
    (f'{V}/getMedium/{KEY}.mp4?format=mp4&extra=abc', 'vimp_reg_query'),
    (f'{V}/getMedium/{KEY}.mp4?format=q&key=abc', 'vimp_reg_token'),
    (f'{V}/getMedium/{KEY}.mp4?format=q&key=', 'vimp_reg_token'),
    (f'{V}/getMedium/{KEY}.mp4?format=q&token=q', 'vimp_reg_token'),
    (f'{V}/getMedium/{KEY}.mp4?token=z7&format=z7', 'vimp_reg_token'),
    (f'{V}/getMedium/{KEY}.mp4?format=q&extra=q', 'vimp_reg_query'),
    (f'{V}/getMedium/{KEY}.mp4?Format=q', 'vimp_reg_query'),
    (f'{V}/other?format=q', 'vimp_reg_query'),
    (f'{V}/getMedium/{KEY}.webm?format=q', 'vimp_reg_query'),
    (f'{V}/getMedium/{KEY}.mp4/extra?format=q', 'vimp_reg_query'),
    (f'https://other.example/getMedium/{KEY}.mp4?format=q', 'vimp_reg_query'),
    (f'https://videos.uni-paderborn.de.evil.example/getMedium/{KEY}.mp4?format=q', 'vimp_reg_query'),
    (f'http://videos.uni-paderborn.de/getMedium/{KEY}.mp4?format=q', 'vimp_reg_query'),
    (f'{V}:444/getMedium/{KEY}.mp4?format=q', 'vimp_reg_query'),
    (f'https://synthetic-user@videos.uni-paderborn.de:443/getMedium/{KEY}.mp4?format=q', 'vimp_reg_query'),
    (f'{V}:443/getMedium/{KEY}.mp4?format=mp4&extra=abc', 'vimp_reg_query'),
    (f'{V}:443/getMedium/{KEY}.mp4?format=mp4&token=abc', 'vimp_reg_token'),
    (f'{V}/media/playercomm?action=abc', 'vimp_reg_query'),
    (f'{V}/media/playercomm?id=abc', 'vimp_reg_query'),
])
def test_short_secrets_and_unknown_values_stay_closed(url, step):
    with pytest.raises(MediaError) as info:
        _register(url, SecretRegister())
    assert info.value.error == ErrorCode.VIMP_STRUCTURE
    assert info.value.step == step
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert url not in repr(info.value.args)


@pytest.mark.parametrize('position', ['medienkey', 'key', 'token', 'unbekannt', 'id'])
def test_real_secrets_also_equal_format_further_before_disk_write_protected(net, tmp_path, position):
    secret = 'SyntheticPrivateSecretToProtect'
    if position == 'medienkey':
        url = f'{V}/getMedium/{secret}.mp4?' + urlencode({'format': secret})
    elif position == 'id':
        url = f'{V}/media/playercomm?' + urlencode({'id':secret, 'token':TOKEN})
    else:
        name = {'key':'key', 'token':'token', 'unbekannt':'unknown'}[position]
        url = f'{V}/getMedium/{KEY}.mp4?' + urlencode({'format': secret, name:secret})
    _register(url, net.register)
    assert net.register.contains(secret)
    a = Storage(tmp_path, net.register, net.log)
    with Scanner(tmp_path, _variants(secret)) as scanner:
        with pytest.raises(SecretInOutput):
            a.write(tmp_path/'data/protected.txt', secret)
    assert scanner.match == []
    assert secret not in net.log._stderr.getvalue()
    assert not list(tmp_path.rglob('.tmp-*'))


@pytest.mark.parametrize('site', ['playercomm', 'format'])
def test_metadata_exception_removed_no_known_secrets(net, tmp_path, site):
    net.register.remember('embeded')  # Derselbe Text kann an anderer Stelle ein echtes Secret sein.
    url = (f'{V}/getMedium/{KEY}.mp4?format=embeded&token={TOKEN}' if site == 'format'
           else f'{V}/media/playercomm?action=mediaview&context=embeded&id=1&token={TOKEN}')
    _register(url, net.register)
    with pytest.raises(SecretInOutput):
        Storage(tmp_path, net.register, net.log).write(tmp_path/'data/safe.txt', 'embeded')


def test_no_new_token_requirement_for_previously_admissible_v3(net, tmp_path):
    source = _embed(net, source=f'{V}/getMedium/{KEY}.mp4?format=mp4')
    assert prepare(MediaLink(Kind.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106), net)[0] == source


def test_v2_without_required_token_stays_before_request_rejected(net, tmp_path):
    _embed(net, playercomm='/media/playercomm?action=mediaview&context=embeded&id=1')
    with pytest.raises(PolicyRejected):
        prepare(MediaLink(Kind.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106), net)
    assert len(net.server.requests) == 1
