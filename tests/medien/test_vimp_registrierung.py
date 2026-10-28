"""Öffentliche ViMP-Metadaten dürfen keine Secretfilter aktivieren."""

import json
from urllib.parse import urlencode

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
    (f'{V}/getMedium/{KEY}.mp4?format=abc', 'vimp_reg_format'),
    (f'{V}/other?format=mp4', 'vimp_reg_query'),
    (f'https://other.example/getMedium/{KEY}.mp4?format=mp4', 'vimp_reg_query'),
    (f'{V}:444/getMedium/{KEY}.mp4?format=mp4', 'vimp_reg_query'),
    (f'https://synthetic-user@videos.uni-paderborn.de:443/getMedium/{KEY}.mp4?format=mp4', 'vimp_reg_query'),
    (f'{V}:443/getMedium/{KEY}.mp4?format=abc', 'vimp_reg_format'),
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


@pytest.mark.parametrize('position', ['medienkey', 'token', 'unbekannt', 'format', 'id'])
def test_echte_secrets_weiter_vor_plattenschreiben_geschuetzt(netz, tmp_path, position):
    secret = 'SyntheticPrivateSecretToProtect'
    if position == 'medienkey':
        url = f'{V}/getMedium/{secret}.mp4?format=mp4'
    elif position == 'id':
        url = f'{V}/media/playercomm?' + urlencode({'id':secret, 'token':TOKEN})
    else:
        name = {'token':'token', 'unbekannt':'unknown', 'format':'format'}[position]
        url = f'{V}/getMedium/{KEY}.mp4?' + urlencode({name:secret})
    _registriere(url, netz.register)
    assert netz.register.enthaelt(secret)
    a = Ablage(tmp_path, netz.register, netz.log)
    with Scanner(tmp_path, _varianten(secret)) as scanner:
        with pytest.raises(SecretInAusgabe):
            a.schreibe(tmp_path/'data/protected.txt', secret)
    assert scanner.treffer == []
    assert secret not in netz.log._stderr.getvalue()
    assert not list(tmp_path.rglob('.tmp-*'))


def test_metadatenausnahme_entfernt_keine_bekannten_secrets(netz, tmp_path):
    netz.register.merke('embeded')  # Derselbe Text kann an anderer Stelle ein echtes Secret sein.
    _registriere(f'{V}/media/playercomm?action=mediaview&context=embeded&id=1&token={TOKEN}', netz.register)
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
