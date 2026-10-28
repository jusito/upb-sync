"""ViMP-Folgeläufe und beweisgebundene Migration durch den produktiven Lader."""

import json
import secrets
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from hilfen.medien_routen import range_route
from hilfen.policy_faelle import V, V1_URL
from panda_sync.ablage.ablage import Ablage, SecretInAusgabe
from panda_sync.ablage.state import lade, speichere
from panda_sync.medien import Art, MedienLink, verarbeite, kodiere_ausstehende
from panda_sync.medien.download import Lader, MedienFehler, _quellidentitaet, sha256
from panda_sync.netz.antwort import Antwort
from panda_sync.netz.client import PolicyAbgelehnt
from panda_sync.netz.kontext import Herkunft, Rolle
from panda_sync.quellen.basis import Umgebung


@pytest.fixture
def vimp(netz, tmp_path, monkeypatch):
    a = Ablage(tmp_path, netz.register, netz.log)
    key, token, neu = (secrets.token_hex(16) for _ in range(3))
    for secret in (key, token, neu):
        netz.register.merke(secret)
    url = f'{V}/getMedium/{key}.mp4?format=mp4&token={token}'
    f = SimpleNamespace(n=netz, a=a, url=url, token=token, neu=neu,
                        ziel=tmp_path/'data/kurs/video.mp4', body=b'benign source bytes\0'*512,
                        gelesen=0)
    original = Antwort.strom

    def strom(antwort, *args, **kwargs):
        for chunk in original(antwort, *args, **kwargs):
            if antwort.regel == 'V3':
                f.gelesen += len(chunk)
            yield chunk

    monkeypatch.setattr(Antwort, 'strom', strom)
    return f


def route(f, url=None, *, kurs=1, body=None, etag=None, last_modified='Mon, 26 Oct 2026 12:00:00 GMT'):
    url = url or f.url
    f.n.kontext.merke_link(url, Herkunft('V1', kurs))
    u = urlsplit(url)
    f.n.server.routen[('GET', u.hostname, u.path)] = range_route(
        f.body if body is None else body, etag=etag, last_modified=last_modified, **{'Content-Type':'video/mp4'})
    return url


def lader(f, *, dry_run=False):
    f.a.dry_run = dry_run
    return Lader(f.n.client, f.a, lade(f.a))


def quelle(f, l, url=None, *, kurs=1, cmid=106):
    return l.lade(url or f.url, kurs, f.ziel, quellpfad=f'vimp/m{cmid}', wiederaufnahme=False)


def bestaetigt(f):
    route(f)
    l = lader(f)
    r = quelle(f, l)
    f.a.schreibe(f.ziel, b'benign encoded result')
    l.trage_ein(r, f.ziel, kodiert=True)
    l.entferne(r)
    f.gelesen = 0
    return lade(f.a).dateien[0]


def legacy_datei(f):
    e = bestaetigt(f)
    state = lade(f.a)
    state.dateien[0] = replace(e, quellidentitaet=_quellidentitaet(f.url))
    speichere(f.a, state)
    return state


def legacy_cache(f):
    route(f)
    l = lader(f)
    r = quelle(f, l)
    state = lade(f.a)
    state.teile[r.schluessel]['quellidentitaet'] = _quellidentitaet(f.url)
    speichere(f.a, state)
    f.gelesen = 0
    return r, state


def test_echtes_vimp_video_nach_tokenwechsel_zwei_folgelaufe_ohne_body_encoder(vimp, clips, monkeypatch):
    f = vimp
    f.body = clips['aac'].read_bytes()
    vorlage = (Path(__file__).parents[1]/'fixtures/vimp/embed.html').read_text()
    link = MedienLink(Art.VIMP, V1_URL, 1, f.ziel.parent, 106)

    def seite(token):
        url = f.url.replace(f.token, token)
        text = vorlage.replace('__SOURCES__', json.dumps([{'src':url,'label':'720p'}]))
        text = text.replace('__PLAYERCOMM__', '/media/playercomm?action=mediaview&context=embeded&id=4711&token='+token)
        f.n.server.route('GET', 'videos.uni-paderborn.de', '/media/embed', body=text.encode())
        route(f, url)
        return url

    u = Umgebung(f.n.client, f.n.kontext, f.a, f.n.log, f.n.register, False)
    seite(f.token)
    assert verarbeite([link], u).vollstaendig
    assert kodiere_ausstehende(u)[1].vollstaendig
    vorher = f.ziel.read_bytes(), f.ziel.stat().st_mtime_ns
    from panda_sync.medien import sync

    def verboten(*args, **kwargs):
        raise AssertionError('Unveränderte Quelle erneut kodiert')

    monkeypatch.setattr(sync, 'kodiere', verboten)
    for token in (f.neu, secrets.token_hex(16)):
        url = seite(token)
        f.gelesen = 0
        stand = f.n.stand()
        neu = replace(u)
        result = verarbeite([link], neu)
        assert result.vollstaendig and result.dateien == {f.ziel}
        assert f.gelesen == 0 and kodiere_ausstehende(neu) == {}
        assert f.n.stand()[0] - stand[0] == 3
        assert f.n.server.anfragen[-1].pfad == url.removeprefix(V)
        assert f.n.register.enthaelt(token)
    assert (f.ziel.read_bytes(), f.ziel.stat().st_mtime_ns) == vorher
    for p in f.a.wurzel.rglob('*'):
        if p.is_file():
            assert f.token.encode() not in p.read_bytes() and f.neu.encode() not in p.read_bytes()
    assert f.token not in f.n.log._stderr.getvalue()


@pytest.mark.parametrize('fall', ['key','pfad','format','leerform','unknown','zusaetzlich','reihenfolge','cmid','kurs'])
def test_tokenausnahme_bewahrt_alle_anderen_ressourcenunterschiede(vimp, fall):
    f = vimp
    alt = bestaetigt(f)
    url = f.url.replace(f.token, f.neu)
    kurs, cmid = 1, 106
    if fall == 'key': url = url.replace('/getMedium/', '/getMedium/anderer-')
    if fall == 'pfad': url = url.replace('.mp4?', '.andere.mp4?')
    if fall == 'format': url = url.replace('format=mp4', 'format=source')
    if fall == 'leerform': url = url.replace('format=mp4', 'format=')
    if fall == 'unknown': url += '&selection=public-alpha'
    if fall == 'zusaetzlich': url += '&flag'
    if fall == 'reihenfolge': url = url.split('?')[0]+'?token='+f.neu+'&format=mp4'
    if fall == 'cmid': cmid = 107
    if fall == 'kurs':
        kurs = 5
        f.n.kontext.setze_rolle(kurs, Rolle.STUDIEREND)
    route(f, url, kurs=kurs)
    r = quelle(f, lader(f), url, kurs=kurs, cmid=cmid)
    assert not r.unveraendert and f.gelesen == len(f.body)
    assert r.quellidentitaet != alt.quellidentitaet
    assert f.ziel.read_bytes() == b'benign encoded result'


@pytest.mark.parametrize('query,abgelehnt', [
    ('format=mp4&Token={t}', False), ('format=mp4&%74oken={t}', False),
    ('format=mp4&token={t}&token=second-token-value', True),
    ('format=mp4&token={t}&TOKEN=second-token-value', False),
    ('format=mp4&token={t}&%74oken=second-token-value', True),
    ('format=mp4&token={t}&x=first-value&x=second-value', True),
    ('format=mp4&opaque={t}', False), ('format=mp4&token=&opaque={t}', False),
    ('flag&&format=mp4&token={t}', True),
])
def test_mehrdeutige_oder_fehlende_authrolle_bleibt_voll_uri_gebunden(vimp, query, abgelehnt):
    f = vimp
    f.url = f.url.split('?')[0]+'?'+query.format(t=f.token)
    if abgelehnt:
        route(f)
        stand = f.n.stand()
        with pytest.raises(PolicyAbgelehnt): quelle(f, lader(f))
        assert f.n.stand() == stand and not (f.a.wurzel/'state').exists()
        return
    bestaetigt(f)
    url = f.url.replace(f.token, f.neu)
    route(f, url)
    r = quelle(f, lader(f), url)
    assert not r.unveraendert and f.gelesen == len(f.body)


@pytest.mark.parametrize('query', ['format&token={t}', 'format=&token={t}',
    'format=custom%2Flarge+profile&token={t}&unknown=public-value',
    'flag&format=mp4&token={t}&unknown=public-value'])
def test_tokenwechsel_bei_unveraenderter_oeffentlicher_rawquery(vimp, query):
    f = vimp
    f.url = f.url.split('?')[0]+'?'+query.format(t=f.token)
    bestaetigt(f)
    url = f.url.replace(f.token, f.neu)
    route(f, url)
    assert quelle(f, lader(f), url).unveraendert and f.gelesen == 0
    assert f.n.server.anfragen[-1].pfad == url.removeprefix(V)


def test_legacy_dateinachweis_lazy_upgrade_dann_tokenwechsel(vimp):
    f = vimp
    vorher = legacy_datei(f)
    r = quelle(f, lader(f))
    assert r.unveraendert and f.gelesen == 0
    aktualisiert = lade(f.a).dateien[0]
    assert aktualisiert.quellidentitaet != vorher.dateien[0].quellidentitaet
    assert aktualisiert == replace(vorher.dateien[0], quellidentitaet=r.quellidentitaet)
    url = f.url.replace(f.token, f.neu)
    route(f, url)
    assert quelle(f, lader(f), url).unveraendert and f.gelesen == 0


@pytest.mark.parametrize('fall', ['token_geaendert','digest_fehlt','validator','lokal','kodiernachweis'])
def test_legacy_metadaten_allein_erlauben_keine_uebernahme(vimp, fall):
    f = vimp
    state = legacy_datei(f)
    url = f.url
    if fall == 'token_geaendert': url = url.replace(f.token, f.neu)
    if fall == 'digest_fehlt': state.dateien[0].quellidentitaet = None
    if fall == 'kodiernachweis': state.dateien[0].kodiert = False
    speichere(f.a, state)
    if fall == 'lokal': f.ziel.write_bytes(b'damaged')
    route(f, url, last_modified='Tue, 27 Oct 2026 12:00:00 GMT' if fall=='validator' else 'Mon, 26 Oct 2026 12:00:00 GMT')
    r = quelle(f, lader(f), url)
    if fall == 'kodiernachweis':
        assert not lade(f.a).dateien[0].kodiert
        assert lade(f.a).dateien[0].quellidentitaet == _quellidentitaet(f.url)
    else:
        assert not r.unveraendert and f.gelesen == len(f.body)


def test_dryrun_migriert_keinen_legacy_bestand(vimp):
    f = vimp
    legacy_datei(f)
    vor = {p:p.read_bytes() for p in f.a.wurzel.rglob('*') if p.is_file() and 'logs' not in p.parts}
    assert quelle(f, lader(f, dry_run=True)).unveraendert
    assert f.gelesen == 0 and all(p.read_bytes()==b for p,b in vor.items())


def test_legacy_quellcache_spart_body_ohne_kodiernachweis_und_wird_ueberfuehrt(vimp):
    f = vimp
    r, state = legacy_cache(f)
    result = quelle(f, lader(f))
    assert not result.unveraendert and f.gelesen == 0 and result.teil.read_bytes() == f.body
    assert lade(f.a).teile[r.schluessel]['quellidentitaet'] == result.quellidentitaet
    assert result.quellidentitaet != state.teile[r.schluessel]['quellidentitaet']
    url = f.url.replace(f.token, f.neu)
    route(f, url)
    assert quelle(f, lader(f), url).teil.read_bytes() == f.body and f.gelesen == 0


@pytest.mark.parametrize('fall', ['uri','hash','laenge','version','unvollstaendig'])
def test_legacy_cache_erfordert_uri_laenge_hash_und_version(vimp, fall):
    f = vimp
    r, state = legacy_cache(f)
    url = f.url
    if fall == 'uri': url = url.replace(f.token, f.neu)
    if fall == 'hash': r.teil.write_bytes(b'x'*len(f.body))
    if fall == 'laenge': state.teile[r.schluessel]['laenge'] -= 1
    if fall == 'version': state.teile[r.schluessel]['version']['last_modified'] = 'invalid old version'
    if fall == 'unvollstaendig': state.teile[r.schluessel]['vollstaendig'] = False
    speichere(f.a, state)
    route(f, url)
    result = quelle(f, lader(f), url)
    assert not result.unveraendert and f.gelesen == len(f.body)
    assert result.teil.read_bytes() == f.body


def test_legacy_cache_secretpruefung_vor_migration(vimp):
    f = vimp
    r, state = legacy_cache(f)
    boese = (f.token.encode()+b'x'*len(f.body))[:len(f.body)]
    r.teil.write_bytes(boese)
    state.teile[r.schluessel]['sha256'] = sha256(r.teil)
    speichere(f.a, state)
    vorher = (f.a.wurzel/'state/state.json').read_bytes()
    with pytest.raises(SecretInAusgabe): quelle(f, lader(f))
    assert not r.teil.exists() and f.gelesen == 0
    assert (f.a.wurzel/'state/state.json').read_bytes() == vorher
    assert f.token not in f.n.log._stderr.getvalue()


@pytest.mark.parametrize('fall', ['mehrdeutig','fremdes_ziel','fremder_quellpfad'])
def test_teilnachweise_werden_nicht_falsch_zugeordnet_oder_geloescht(vimp, fall):
    f = vimp
    r, state = legacy_cache(f)
    if fall == 'mehrdeutig':
        state.teile['f'*16] = dict(state.teile[r.schluessel])
        f.a.schreibe_teil(r.teil.with_name('f'*16+'.teil'), [f.body])
    if fall == 'fremdes_ziel': state.teile[r.schluessel]['ziel'] = 'data/anderer-kurs/video.mp4'
    if fall == 'fremder_quellpfad': state.teile[r.schluessel]['quellpfad'] = 'vimp/m107'
    speichere(f.a, state)
    vorher = {p:p.read_bytes() for p in (f.a.wurzel/'state').rglob('*') if p.is_file()}
    with pytest.raises(MedienFehler): quelle(f, lader(f))
    assert all(p.read_bytes()==b for p,b in vorher.items())


@pytest.mark.parametrize('fall', ['herkunft','rolle','kurs','host','port','userinfo'])
def test_cache_ersetzt_keine_reale_policyfreigabe(vimp, fall):
    f = vimp
    bestaetigt(f)
    url, kurs = f.url, 1
    if fall == 'herkunft': f.n.kontext._links.clear()
    if fall == 'rolle': f.n.kontext.setze_rolle(1, Rolle.LEHREND)
    if fall == 'kurs': kurs = 5
    if fall == 'host': url = url.replace('videos.uni-paderborn.de', 'evil.example')
    if fall == 'port': url = url.replace('videos.uni-paderborn.de', 'videos.uni-paderborn.de:444')
    if fall == 'userinfo': url = url.replace('https://', 'https://user@')
    vorher = (f.a.wurzel/'state/state.json').read_bytes()
    stand = f.n.stand()
    with pytest.raises(PolicyAbgelehnt): quelle(f, lader(f), url, kurs=kurs)
    assert f.n.stand() == stand and f.gelesen == 0
    assert (f.a.wurzel/'state/state.json').read_bytes() == vorher


def test_v3_nachweis_ist_noetig_nicht_nur_passende_url(vimp, monkeypatch):
    f = vimp
    bestaetigt(f)
    original = f.n.client.senden

    def anders(*args, **kwargs):
        antwort = original(*args, **kwargs)
        antwort.regel = 'P7'
        return antwort

    monkeypatch.setattr(f.n.client, 'senden', anders)
    vorher = (f.a.wurzel/'state/state.json').read_bytes()
    with pytest.raises(MedienFehler): quelle(f, lader(f))
    assert f.gelesen == 0 and (f.a.wurzel/'state/state.json').read_bytes() == vorher


def test_standardport_und_requestform_bei_tokenwechsel(vimp):
    f = vimp
    bestaetigt(f)
    url = f.url.replace(f.token, f.neu).replace('videos.uni-paderborn.de', 'videos.uni-paderborn.de:443')
    route(f, url)
    assert quelle(f, lader(f), url).unveraendert and f.gelesen == 0


def test_geaenderter_format_leerwert_oder_unbekannter_wert_bleibt_gebunden(vimp):
    f = vimp
    f.url = f.url.replace('format=mp4', 'format&selection=first-value')
    bestaetigt(f)
    for url in (f.url.replace('format&', 'format=&'), f.url.replace('first-value', 'second-value')):
        route(f, url)
        f.gelesen = 0
        assert not quelle(f, lader(f), url).unveraendert and f.gelesen == len(f.body)


@pytest.mark.parametrize('legacy', [False, True])
def test_bewegter_vimp_cache_erhaelt_schluessel_und_neueren_adapterstate(vimp, legacy):
    f = vimp
    r, state = legacy_cache(f)
    if not legacy:
        # Der erste Download liefert bereits den neuen Nachweis, bevor die Fixture ihn zurücksetzt.
        state.teile[r.schluessel]['quellidentitaet'] = r.quellidentitaet
    f.ziel = f.ziel.with_name('verschoben.mp4')
    state.teile[r.schluessel]['ziel'] = str(f.ziel.relative_to(f.a.wurzel))
    state.kurse['1'] = {'semester':'WS2026-27'}
    state.abrufe['panda-monatsansicht'] = {'abgerufen':'2026-10-28T10:00:00Z'}
    speichere(f.a, state)
    url = f.url if legacy else f.url.replace(f.token, f.neu)
    route(f, url)
    result = quelle(f, lader(f), url)
    assert result.schluessel == r.schluessel and result.teil == r.teil and f.gelesen == 0
    danach = lade(f.a)
    assert danach.kurse == state.kurse and danach.abrufe == state.abrufe
    assert danach.teile[r.schluessel]['ziel'] == state.teile[r.schluessel]['ziel']
