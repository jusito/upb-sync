"""Diagnosen unterscheiden reale Fehler, ohne Quellwerte auszugeben."""

import json

import httpx
import pytest

from hilfen.policy_faelle import P7_URL, V1_URL, V
from panda_sync.ablage.ablage import Ablage, SecretInAusgabe
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.geheim.register import MAX_AUSSTEHEND
from panda_sync.medien import Art, MedienLink, verarbeite
from panda_sync.medien.download import MedienFehler
from panda_sync.medien.vimp import bereite_vor
from panda_sync.netz.antwort import NetzFehler
from panda_sync.quellen.basis import Umgebung


def _umgebung(netz, tmp_path):
    return Umgebung(netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log),
                    netz.log, netz.register, False)


def _kanaele(netz):
    return json.dumps(netz.logzeilen()) + netz.log._stderr.getvalue()


def _ohne_kette(exc):
    assert exc.__cause__ is None and exc.__context__ is None


@pytest.mark.parametrize(('aenderung', 'schritt'), [
    ('sources', 'vimp_sources'), ('json', 'vimp_sources'),
    ('registrierung', 'vimp_reg_query'), ('auswahl', 'vimp_quellenwahl'),
    ('pfad', 'vimp_medienpfad'), ('playercomm', 'vimp_playercomm'),
    ('dauer', 'vimp_dauer'), ('embed_status', 'vimp_embed_status'),
    ('playercomm_status', 'vimp_playercomm_status'),
])
def test_vimp_strukturfehler_zeigen_den_schritt(netz, tmp_path, aenderung, schritt):
    secret = 'synthetic-vimp-source-secret'
    token = 'synthetic-vimp-query-secret'
    src = f'{V}/getMedium/{secret}.mp4?format&token={token}'
    sources = [{'src': src, 'height': 720}]
    if aenderung == 'registrierung':
        sources[0]['src'] += '&other=abc'
    if aenderung == 'auswahl':
        sources[0].pop('height')
    if aenderung == 'pfad':
        sources[0]['src'] = f'{V}/private-{secret}?token={token}'
    text = f'sources: {json.dumps(sources)}; jQuery.get("/media/playercomm?action=mediaview&context=embeded&id=4711&token={token}"); videoDuration: 3;'
    if aenderung == 'sources':
        text = text.replace('sources:', f'private-{secret}:')
    if aenderung == 'json':
        text = f'sources: ["{secret}", broken'
    if aenderung == 'playercomm':
        text = text.replace('jQuery.get', 'privateCall')
    if aenderung == 'dauer':
        text = text.replace('videoDuration', 'privateDuration')
    netz.server.route('GET', 'videos.uni-paderborn.de', '/media/embed',
                      status=503 if aenderung == 'embed_status' else 200, body=text.encode())
    netz.server.route('GET', 'videos.uni-paderborn.de', '/media/playercomm',
                      status=503 if aenderung == 'playercomm_status' else 200)
    link = MedienLink(Art.VIMP, V1_URL, 1, tmp_path / f'data/private-{secret}', 106)
    with pytest.raises(MedienFehler) as info:
        bereite_vor(link, netz)
    assert info.value.fehler == Fehler.VIMP_STRUKTUR
    assert info.value.schritt == schritt
    _ohne_kette(info.value)
    r = verarbeite([link], _umgebung(netz, tmp_path))
    assert r.fehler == (Fehler.VIMP_STRUKTUR,)
    z = netz.logzeilen()[-1]
    assert z['schritt'] == schritt and z['ids'] == [1, 106]
    assert secret not in _kanaele(netz) and token not in _kanaele(netz)


@pytest.mark.parametrize(('art', 'schritt'), [
    ('pfad', 'secret_pfad'), ('json', 'secret_json'),
    ('strom', 'secret_strom'), ('abschluss', 'secret_strom_abschluss'),
    ('teil', 'secret_teil_strom'), ('teilabschluss', 'secret_teil_abschluss'),
    ('resume', 'secret_teil_resume'),
])
def test_secret_schutz_zeigt_fundstelle_ohne_secret(netz, tmp_path, art, schritt):
    secret = 'synthetic-write-secret'
    netz.register.merke(secret)
    a = Ablage(tmp_path, netz.register, netz.log)
    ziel = tmp_path / ('state/teile/0123456789abcdef.teil' if art in ('teil', 'teilabschluss', 'resume') else 'data/safe.txt')
    encoded = ''.join(f'&#{ord(c)};' for c in secret)[:-1].encode()
    if art == 'resume':
        ziel.parent.mkdir(parents=True)
        ziel.write_bytes(secret.encode())  # Altbestand wird vor Wiederaufnahme erneut geprüft.
    with pytest.raises(SecretInAusgabe) as info:
        if art == 'pfad':
            a.schreibe(ziel.with_name(secret), b'safe')
        elif art == 'json':
            a.schreibe_json(ziel, {'private': secret})
        elif art in ('teil', 'teilabschluss', 'resume'):
            a.schreibe_teil(ziel, [] if art == 'resume' else [encoded if art == 'teilabschluss' else secret.encode()],
                           anhaengen=art == 'resume')
        else:
            a.schreibe_strom(ziel, [encoded if art == 'abschluss' else secret.encode()])
    assert info.value.schritt == schritt
    assert netz.logzeilen()[-1]['schritt'] == schritt
    vergleich = 'variantenfund' if art in ('strom', 'abschluss', 'teil', 'teilabschluss', 'resume') else None
    assert info.value.vergleich == vergleich
    assert netz.logzeilen()[-1].get('vergleich') == vergleich
    assert secret not in _kanaele(netz)
    assert not ziel.exists() and not list(tmp_path.rglob('.tmp-*'))


@pytest.mark.parametrize(('phase', 'typ', 'klasse'), [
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
def test_netzphase_klasse_und_requestzaehler(netz, tmp_path, monkeypatch, phase, typ, klasse):
    secret = 'synthetic-private-exception-url-and-title'

    class Strom(httpx.SyncByteStream):
        def __iter__(self):
            yield b'safe'
            raise typ(f'https://private.example/{secret}?token={secret}')

    def sende(_):
        if phase == 'kopf':
            raise typ(f'https://private.example/{secret}?token={secret}')
        return httpx.Response(200, stream=Strom())

    monkeypatch.setattr(netz.client._transport, 'sende', sende)
    with pytest.raises(NetzFehler) as info:
        with netz.client.senden('GET', P7_URL, kurs=1) as antwort:
            antwort.inhalt(1000)
    _ohne_kette(info.value)
    assert info.value.art == ('timeout' if issubclass(typ, httpx.TimeoutException) else 'netz')
    diagnose = [z for z in netz.logzeilen() if z.get('schritt') == f'netz_{phase}']
    assert len(diagnose) == 1 and diagnose[0]['vergleich'] == klasse
    assert diagnose[0]['ids'] == [1]
    netz.log.netz_abschluss('panda')  # Client ohne Quelle zählt im None-Bucket.
    assert sum('methode' in z for z in netz.logzeilen()) == 1
    assert netz.log._netz[(None, 'gesendet')] == 1
    assert secret not in _kanaele(netz)
    assert secret not in repr(info.value.args)


def test_secret_in_dateieintrag_verhindert_ersetzen(netz, tmp_path):
    from panda_sync.ablage.state import State
    from panda_sync.medien.download import Download, Lader

    u = _umgebung(netz, tmp_path)
    ziel = tmp_path / 'data/safe.txt'
    u.ablage.schreibe(ziel, b'alt')
    secret = 'synthetic-metadata-secret'
    netz.register.merke(secret)
    r = Download(None, '', '/safe', {'etag': secret, 'groesse': 3, 'last_modified': None})
    lader = Lader(netz.client, u.ablage, State())
    with pytest.raises(SecretInAusgabe) as info:
        u.ablage.schreibe_strom(ziel, [b'neu'], vor_ersetzen=lambda temp: lader.pruefe_eintrag(r, ziel, temp))
    assert info.value.schritt == 'secret_dateieintrag'
    assert ziel.read_bytes() == b'alt'
    assert not list(tmp_path.rglob('.tmp-*'))
    assert secret not in _kanaele(netz)


def test_medien_secretfehler_bleibt_mit_cmid_korreliert(netz, tmp_path):
    from hilfen.medien_routen import range_route
    from urllib.parse import urlsplit

    secret = 'synthetic-stream-secret'
    netz.register.merke(secret)
    url = urlsplit(P7_URL)
    netz.server.routen[('GET', url.hostname, url.path)] = range_route(secret.encode())
    u = _umgebung(netz, tmp_path)
    r = verarbeite([MedienLink(Art.DATEI, P7_URL, 1, tmp_path/'data/kurs', 106)], u)
    assert r.fehler == (Fehler.SECRET_IN_AUSGABE,)
    assert netz.logzeilen()[-1]['schritt'] == 'secret_teil_strom'
    assert netz.logzeilen()[-1]['ids'] == [1, 106]
    assert secret not in _kanaele(netz)
    assert not list((tmp_path/'state').rglob('*.teil'))


def test_mediengrenzen_korrelieren_download_und_spaete_kodierung(netz, tmp_path, monkeypatch):
    from contextlib import contextmanager
    from hilfen.medien_routen import range_route
    from urllib.parse import urlsplit
    from panda_sync.medien import kodierdienst
    from panda_sync.netz.unterprozess import FfmpegFehler

    url = urlsplit(P7_URL)
    netz.server.routen[('GET', url.hostname, url.path)] = range_route(b'video')
    u = _umgebung(netz, tmp_path)
    link = MedienLink(Art.VIDEO, P7_URL, 1, tmp_path / 'data/kurs', 106)
    assert verarbeite([link], u).vollstaendig

    @contextmanager
    def fehler(*args, **kw):
        raise FfmpegFehler(Fehler.FFMPEG_FEHLER)
        yield

    monkeypatch.setattr(kodierdienst, 'kodiere_strom', fehler)
    dienst = kodierdienst.Dienst(tmp_path, netz.log, warte=lambda s: None)
    dienst.starte(herzschlag=False)
    try:
        dienst.takt()
    finally:
        dienst.beende()
    assert any(z.get('schritt') == 'medien_start' and z['ids'] == [1, 106] for z in netz.logzeilen())
    (start,) = [z for z in netz.logzeilen() if z.get('schritt') == 'auftrag_start']
    (verworfen,) = [z for z in netz.logzeilen() if z.get('schritt') == 'auftrag_verworfen']
    assert start['ids'] == verworfen['ids'] == [1, 106] and verworfen['fehler'] == 'ffmpeg_fehler'


def test_youtube_versionsdiagnose_bleibt_bis_zum_log_erhalten(netz, tmp_path, clips):
    from hilfen.medien_routen import youtube_replay, range_route
    from hilfen.policy_faelle import YT_LINK

    youtube_replay(netz, clips)
    normal = range_route(clips['video'].read_bytes())

    def falsch(req):
        r = normal(req)
        r.header['Content-Range'] = 'synthetic-private-response-text'
        return r

    netz.server.routen[('GET', 'rr1---sn-test.googlevideo.com', '/videoplayback')] = falsch
    u = _umgebung(netz, tmp_path)
    r = verarbeite([MedienLink(Art.YOUTUBE, YT_LINK, 1, tmp_path/'data/kurs', 106)], u)
    assert r.fehler == (Fehler.YOUTUBE_VERSION,)
    z = netz.logzeilen()[-1]
    assert z['schritt'] == 'youtube_erstkopf' and z['ids'] == [1, 106]
    assert 'synthetic-private' not in _kanaele(netz)
    assert not list((tmp_path/'state').rglob('*.teil'))


@pytest.mark.parametrize(('art', 'vergleich'), [
    ('muster', 'variantenfund'),
    ('grenze', 'offene_kodierung_grenze'),
    ('beide', 'variantenfund_und_kodierung_grenze'),
])
def test_secretgruende_erreichen_jsonl_und_stderr_mit_cmid(netz, tmp_path, art, vergleich):
    from hilfen.medien_routen import range_route
    from urllib.parse import urlsplit

    secret = b'deadbeefcafebabe'
    netz.register.merke(secret)
    grenze = b'&#x' + b'0' * (MAX_AUSSTEHEND - 3)
    daten = {'muster': secret, 'grenze': grenze + b'0', 'beide': grenze + secret}[art]
    assert netz.register.enthaelt(daten) is (art != 'grenze')
    url = urlsplit(P7_URL)
    netz.server.routen[('GET', url.hostname, url.path)] = range_route(daten)
    u = _umgebung(netz, tmp_path)
    r = verarbeite([MedienLink(Art.DATEI, P7_URL, 1, tmp_path/'data/kurs', 106)], u)
    assert r.fehler == (Fehler.SECRET_IN_AUSGABE,)
    zeilen = netz.logzeilen()
    diagnose = [z for z in zeilen if z.get('schritt') == 'secret_teil_strom']
    assert len(diagnose) == 2  # Ablage und anschliessende korrelierte Medienmeldung.
    assert all(z['vergleich'] == vergleich and z['fehler'] == 'secret_in_ausgabe' for z in diagnose)
    assert diagnose[-1]['ids'] == [1, 106]
    stderr = netz.log._stderr.getvalue()
    korreliert = [z for z in stderr.splitlines() if 'schritt=secret_teil_strom' in z and 'ids=[1, 106]' in z]
    assert len(korreliert) == 1 and f'vergleich={vergleich}' in korreliert[0]
    assert secret.decode() not in _kanaele(netz)
    assert len([z for z in zeilen if 'methode' in z]) == sum(netz.log._netz.values())
    assert not list((tmp_path/'state').rglob('*.teil'))


@pytest.mark.parametrize('vergleich', [None, 'synthetic-private-diagnostic-text'])
def test_legacy_secretfehler_ohne_freie_diagnose_weitergeben(netz, tmp_path, monkeypatch, vergleich):
    from panda_sync.medien.download import Lader

    def fehler(*args, **kwargs):
        if vergleich is None:
            raise SecretInAusgabe('secret_teil_strom')
        raise SecretInAusgabe('secret_teil_strom', vergleich=vergleich)

    monkeypatch.setattr(Lader, 'lade', fehler)
    r = verarbeite([MedienLink(Art.DATEI, P7_URL, 1, tmp_path/'data/kurs', 106)], _umgebung(netz, tmp_path))
    assert r.fehler == (Fehler.SECRET_IN_AUSGABE,)
    zeile = netz.logzeilen()[-1]
    assert zeile['schritt'] == 'secret_teil_strom' and zeile['ids'] == [1, 106]
    assert 'vergleich' not in zeile
    assert 'synthetic-private' not in _kanaele(netz)
