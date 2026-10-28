"""Öffentliche ViMP-Metadaten dürfen keine Secretfilter aktivieren."""

import json
import secrets
from urllib.parse import urlencode, urlsplit

import pytest

from hilfen.policy_faelle import V, V1_URL
from panda_sync.ablage.ablage import Ablage, SecretInAusgabe
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.geheim.register import SecretRegister
from panda_sync.medien import Art, MedienLink
from panda_sync.medien.download import MedienFehler
from panda_sync.medien.vimp import _registriere, bereite_vor
from panda_sync.netz.client import PolicyAbgelehnt
from tests.geheim.test_kanaele import Scanner, _varianten

KEY = 'synthetic-medium-key-protected'
TOKEN = 'synthetic-token-protected'


def _embed(netz, *, source=None, playercomm=None):
    source = source or f'{V}/getMedium/{KEY}.mp4?format=mp4&token={TOKEN}'
    playercomm = playercomm or f'/media/playercomm?action=mediaview&context=embeded&id=1&token={TOKEN}'
    text = f'sources: {json.dumps([{"src":source,"height":720}])}; jQuery.get("{playercomm}"); videoDuration: 3;'
    netz.server.route('GET', 'videos.uni-paderborn.de', '/media/embed', body=text.encode())
    return source


@pytest.mark.parametrize(('host', 'stelle'), [
    (V, 'source'), (V.replace('videos', 'VIDEOS'), 'source'), (V+':443', 'source'),
    (V, 'playercomm'), (V+':443', 'playercomm'),
])
def test_format_mp4_und_kurze_oeffentliche_id_sind_keine_secrets(netz, tmp_path, host, stelle):
    url = (f'{host}/getMedium/{KEY}.mp4?format=mp4&token={TOKEN}' if stelle == 'source'
           else f'{host}/media/playercomm?action=mediaview&context=embeded&id=1&token={TOKEN}')
    source = _embed(netz, **{stelle:url})
    link = MedienLink(Art.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106)
    assert bereite_vor(link, netz) == (source, 3)
    assert len(netz.server.anfragen) == 2
    assert netz.register.enthaelt(KEY) and netz.register.enthaelt(TOKEN)
    ziel = tmp_path/'data/public.txt'
    text = 'Normales mp4: mediaview embeded 1'
    Ablage(tmp_path, netz.register, netz.log).schreibe(ziel, text)
    assert ziel.read_text() == text


@pytest.mark.parametrize('host', [V, V+':443'])
@pytest.mark.parametrize('formatwert', ['q', 'z7', None], ids=['kurz_q', 'kurz_z7', 'dynamisch_lang'])
def test_format_aus_playerseite_unveraendert_bis_v3_ohne_secretregistrierung(netz, tmp_path, host, formatwert):
    formatwert = formatwert if formatwert is not None else 'synthetic-format-' + secrets.token_hex(12) + '/+'
    query = urlencode({'token': TOKEN, 'format': formatwert})
    source = _embed(netz, source=f'{host}/getMedium/{KEY}.mp4?{query}')
    link = MedienLink(Art.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106)
    assert bereite_vor(link, netz) == (source, 3)
    assert netz.register.enthaelt(KEY) and netz.register.enthaelt(TOKEN)
    assert not netz.register.enthaelt(formatwert)
    with netz.client.senden('GET', source, kurs=1) as antwort:
        assert antwort.status == 200
    assert [urlsplit(a.pfad).path for a in netz.server.anfragen] == [
        '/media/embed', '/media/playercomm', f'/getMedium/{KEY}.mp4',
    ]
    assert netz.server.anfragen[-1].pfad == f'/getMedium/{KEY}.mp4?{query}'
    ziel = tmp_path/'data/public.txt'
    Ablage(tmp_path, netz.register, netz.log).schreibe(ziel, formatwert)
    assert ziel.read_text() == formatwert


@pytest.mark.parametrize('formatwert', ['mp4', 'q'])
def test_formatrolle_weitet_authority_policy_nicht_aus(netz, tmp_path, formatwert):
    source = _embed(netz, source=f'{V.replace("videos", "VIDEOS")}/getMedium/{KEY}.mp4?format={formatwert}&token={TOKEN}')
    link = MedienLink(Art.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106)
    assert bereite_vor(link, netz)[0] == source
    assert not netz.register.enthaelt(formatwert)
    stand = netz.stand()
    with pytest.raises(PolicyAbgelehnt) as info:
        netz.client.senden('GET', source, kurs=1)
    assert info.value.fehler == Fehler.POLICY_URL
    assert netz.stand() == stand


def test_oeffentliche_playercomm_woerter_vergiften_filter_nicht(netz, tmp_path):
    _registriere(f'{V}/media/playercomm?action=mediaview&context=embeded&id=4711&token={TOKEN}', netz.register)
    ziel = tmp_path/'data/public.txt'
    Ablage(tmp_path, netz.register, netz.log).schreibe(ziel, 'mediaview embeded 4711')
    assert ziel.read_text() == 'mediaview embeded 4711'


@pytest.mark.parametrize(('url', 'schritt'), [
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
def test_kurze_secrets_und_unbekannte_werte_bleiben_geschlossen(url, schritt):
    with pytest.raises(MedienFehler) as info:
        _registriere(url, SecretRegister())
    assert info.value.fehler == Fehler.VIMP_STRUKTUR
    assert info.value.schritt == schritt
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert url not in repr(info.value.args)


@pytest.mark.parametrize('position', ['medienkey', 'key', 'token', 'unbekannt', 'id'])
def test_echte_secrets_auch_gleich_format_weiter_vor_plattenschreiben_geschuetzt(netz, tmp_path, position):
    secret = 'SyntheticPrivateSecretToProtect'
    if position == 'medienkey':
        url = f'{V}/getMedium/{secret}.mp4?' + urlencode({'format': secret})
    elif position == 'id':
        url = f'{V}/media/playercomm?' + urlencode({'id':secret, 'token':TOKEN})
    else:
        name = {'key':'key', 'token':'token', 'unbekannt':'unknown'}[position]
        url = f'{V}/getMedium/{KEY}.mp4?' + urlencode({'format': secret, name:secret})
    _registriere(url, netz.register)
    assert netz.register.enthaelt(secret)
    a = Ablage(tmp_path, netz.register, netz.log)
    with Scanner(tmp_path, _varianten(secret)) as scanner:
        with pytest.raises(SecretInAusgabe):
            a.schreibe(tmp_path/'data/protected.txt', secret)
    assert scanner.treffer == []
    assert secret not in netz.log._stderr.getvalue()
    assert not list(tmp_path.rglob('.tmp-*'))


@pytest.mark.parametrize('stelle', ['playercomm', 'format'])
def test_metadatenausnahme_entfernt_keine_bekannten_secrets(netz, tmp_path, stelle):
    netz.register.merke('embeded')  # Derselbe Text kann an anderer Stelle ein echtes Secret sein.
    url = (f'{V}/getMedium/{KEY}.mp4?format=embeded&token={TOKEN}' if stelle == 'format'
           else f'{V}/media/playercomm?action=mediaview&context=embeded&id=1&token={TOKEN}')
    _registriere(url, netz.register)
    with pytest.raises(SecretInAusgabe):
        Ablage(tmp_path, netz.register, netz.log).schreibe(tmp_path/'data/safe.txt', 'embeded')


def test_keine_neue_tokenpflicht_fuer_bisher_zulaessiges_v3(netz, tmp_path):
    source = _embed(netz, source=f'{V}/getMedium/{KEY}.mp4?format=mp4')
    assert bereite_vor(MedienLink(Art.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106), netz)[0] == source


def test_v2_ohne_pflichttoken_bleibt_vor_request_abgelehnt(netz, tmp_path):
    _embed(netz, playercomm='/media/playercomm?action=mediaview&context=embeded&id=1')
    with pytest.raises(PolicyAbgelehnt):
        bereite_vor(MedienLink(Art.VIMP, V1_URL, 1, tmp_path/'data/kurs', 106), netz)
    assert len(netz.server.anfragen) == 1
