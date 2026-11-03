"""Bytevergleich bestätigt eine vorhandene Kodierung erst nach vollständigem Quellenlesen."""

import json
import hashlib
import secrets
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from hilfen.kodierdienst import kodiere_auftraege
from hilfen.medien_routen import range_route
from hilfen.policy_faelle import V, V1_URL
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import DateiEintrag, lade, speichere
from panda_sync.medien import Art, MedienLink, verarbeite
from panda_sync.medien import kodierdienst
from panda_sync.medien.download import sha256
from panda_sync.netz.antwort import Antwort
from panda_sync.netz.kontext import Rolle
from panda_sync.quellen.basis import Umgebung


@pytest.fixture
def film(netz, tmp_path, clips, monkeypatch):
    key, token = (secrets.token_hex(16) for _ in range(2))
    f = SimpleNamespace(n=netz, body=clips['aac'].read_bytes(), variante=clips['still'].read_bytes(),
        key=key, token=token, tokenname='token', query='&1000=', lm='Mon, 26 Oct 2026 12:00:00 GMT',
        bytes=0, starts=0, hook=None, nach_kodierung=None, ziel=tmp_path/'data/kurs/video.mp4')
    f.a = Ablage(tmp_path, netz.register, netz.log)
    f.link = MedienLink(Art.VIMP, V1_URL, 1, f.ziel.parent, 106)
    f.basis = Umgebung(netz.client, netz.kontext, f.a, netz.log, netz.register, False)
    vorlage = (Path(__file__).parents[1]/'fixtures/vimp/embed.html').read_text()
    strom, kodiere = Antwort.strom, kodierdienst.kodiere_strom

    def lesen(a, *args, **kwargs):
        for chunk in strom(a, *args, **kwargs):
            if a.regel == 'V3':
                f.bytes += len(chunk)
                if f.hook:
                    hook, f.hook = f.hook, None
                    hook()
            yield chunk

    @contextmanager
    def kodieren(*args, **kwargs):
        f.starts += 1
        with kodiere(*args, **kwargs) as ausgabe:
            if f.nach_kodierung:
                eingriff, f.nach_kodierung = f.nach_kodierung, None
                eingriff()
            yield ausgabe

    monkeypatch.setattr(Antwort, 'strom', lesen)
    monkeypatch.setattr(kodierdienst, 'kodiere_strom', kodieren)

    def download():
        f.url = f'{V}/getMedium/{f.key}.mp4?format=mp4&{f.tokenname}={f.token}'+f.query
        html = vorlage.replace('__SOURCES__', json.dumps([{'src':f.url,'label':'720p'}]))
        html = html.replace('__PLAYERCOMM__', '/media/playercomm?action=mediaview&context=embeded&id=4711&token='+f.token)
        netz.server.route('GET', 'videos.uni-paderborn.de', '/media/embed', body=html.encode())
        netz.server.routen[('GET','videos.uni-paderborn.de',urlsplit(f.url).path)] = range_route(
            f.body, etag=None, last_modified=f.lm, **{'Content-Type':'video/mp4'})
        f.bytes, f.starts = 0, 0
        f.u = replace(f.basis)
        return verarbeite([f.link], f.u)

    def encode():
        """Kodierdienst nach dem Sync; Form wie früher: {} ohne Auftrag, sonst {Kurs: vollständig?}."""
        if not lade(f.a).kodierung:
            return {}
        kodiere_auftraege(f.a)
        return {1: SimpleNamespace(vollstaendig=not lade(f.a).kodierung)}

    f.download = download
    f.encode = encode
    return f


def rohdatei(f):
    (k,) = lade(f.a).kodierung
    return f.a.wurzel/'state/teile'/f'{k}.teil'


def erster_lauf(f):
    assert f.download().vollstaendig
    assert f.encode()[1].vollstaendig and f.starts == 1
    return lade(f.a).dateien[0]


def aendere_gleichlang(p):
    b = bytearray(p.read_bytes())
    b[-1] ^= 1
    p.write_bytes(b)


def test_echter_encode_dann_zwei_gebundene_adresswechsel_und_validator(film):
    f = film
    e = erster_lauf(f)
    assert e.quellinhalt_sha256 == hashlib.sha256(f.body).hexdigest()
    original = f.ziel.read_bytes(), f.ziel.stat().st_mtime_ns
    for query, lm in [('&1001=', f.lm), ('&1002=&selection=public-value', 'Tue, 27 Oct 2026 12:00:00 GMT')]:
        f.query, f.lm = query, lm
        assert f.download().dateien == {f.ziel}
        assert f.bytes == len(f.body) and f.starts == 0 and f.encode() == {}
        neu = lade(f.a).dateien[0]
        assert neu.quellidentitaet != e.quellidentitaet and neu.last_modified == lm
        assert neu.quellinhalt_sha256 == e.quellinhalt_sha256
        assert (f.ziel.read_bytes(), f.ziel.stat().st_mtime_ns) == original
        assert not lade(f.a).teile
        e = neu
    f.token = secrets.token_hex(16)
    assert f.download().dateien == {f.ziel} and f.bytes == 0 and f.encode() == {}
    assert f.n.register.enthaelt(f.token)


@pytest.mark.parametrize('fall', ['bytes','legacy','quellhash','lokal','lokal_waehrend_body','kodiert'])
def test_keine_falsche_bytevergleichsbestaetigung(film, fall):
    f = film
    erster_lauf(f)
    state = lade(f.a)
    if fall == 'legacy': state.dateien[0].quellinhalt_sha256 = None
    if fall == 'quellhash': state.dateien[0].quellinhalt_sha256 = '0'*64
    if fall == 'kodiert':
        state.dateien[0].kodiert = False
        state.dateien[0].quellinhalt_sha256 = None
    speichere(f.a, state)
    if fall == 'bytes': f.body = f.body[:-1] + bytes([f.body[-1] ^ 1])
    if fall == 'lokal': aendere_gleichlang(f.ziel)
    if fall == 'lokal_waehrend_body': f.hook = lambda: aendere_gleichlang(f.ziel)
    f.query = '&1001='
    assert f.download().vollstaendig and f.bytes == len(f.body)
    assert f.encode()[1].vollstaendig and f.starts == 1
    assert lade(f.a).dateien[0].quellinhalt_sha256 is not None


@pytest.mark.parametrize('zeitpunkt', ['vor_encoder','vor_uebernahme'])
def test_mutierter_input_bekommt_keinen_kodiernachweis(film, monkeypatch, zeitpunkt):
    f = film
    alt = erster_lauf(f)
    original = f.ziel.read_bytes(), f.ziel.stat().st_mtime_ns
    f.query, f.body = '&1001=', f.variante
    assert f.download().vollstaendig
    teil = rohdatei(f)
    if zeitpunkt == 'vor_encoder':
        aendere_gleichlang(teil)
    else:
        f.nach_kodierung = lambda: aendere_gleichlang(teil)
    assert not f.encode()[1].vollstaendig
    assert f.starts == (0 if zeitpunkt == 'vor_encoder' else 1)
    assert (f.ziel.read_bytes(), f.ziel.stat().st_mtime_ns) == original
    assert lade(f.a).dateien[0] == alt


def test_outputmutation_nach_replace_wird_nicht_als_encode_bestaetigt(film, monkeypatch):
    f = film
    alt = erster_lauf(f)
    f.query, f.body = '&1001=', f.variante
    assert f.download().vollstaendig
    schreiben = Ablage.schreibe_strom
    geprueft = []

    def nach_replace(pfad, chunks, **kw):
        schreiben(f.a, pfad, chunks, **kw)
        if pfad == f.ziel:
            geprueft.append(sha256(f.ziel))
            aendere_gleichlang(f.ziel)

    with monkeypatch.context() as m:
        m.setattr(Ablage, 'schreibe_strom', lambda self, pfad, chunks, **kw: nach_replace(pfad, chunks, **kw))
        assert f.encode()[1].vollstaendig
    neu = lade(f.a).dateien[0]
    assert neu != alt and sha256(f.ziel) != neu.sha256
    assert neu.sha256 == geprueft[0]
    assert neu.quellinhalt_sha256 is not None
    assert f.download().vollstaendig and f.bytes == len(f.body)
    assert f.encode()[1].vollstaendig and f.starts == 1
    assert sha256(f.ziel) == lade(f.a).dateien[0].sha256


def cache_nach_commitfehler(f, monkeypatch):
    from panda_sync.medien.download import Lader
    original = Lader._speichere

    def fehler(l, **kw):
        if kw.get('datei') is not None:
            raise OSError('synthetic-private-commit-error')
        return original(l, **kw)

    f.query = '&1001='
    with monkeypatch.context() as m:
        m.setattr(Lader, '_speichere', fehler)
        assert not f.download().vollstaendig and f.starts == 0
    assert f.bytes == len(f.body)
    (key,) = lade(f.a).teile
    return key, f.a.wurzel/'state/teile'/f'{key}.teil'


@pytest.mark.parametrize('korrupt', [False, True])
def test_gepruefter_cache_oder_neuabruf_nach_cachekorruption(film, monkeypatch, korrupt):
    f = film
    alt = erster_lauf(f)
    original = f.ziel.read_bytes(), f.ziel.stat().st_mtime_ns
    key, teil = cache_nach_commitfehler(f, monkeypatch)
    assert lade(f.a).dateien[0] == alt
    if korrupt: aendere_gleichlang(teil)
    assert f.download().dateien == {f.ziel} and f.encode() == {}
    assert f.bytes == (len(f.body) if korrupt else 0)
    assert (f.ziel.read_bytes(), f.ziel.stat().st_mtime_ns) == original
    assert not teil.exists() and key not in lade(f.a).teile


@pytest.mark.parametrize('bruch', ['ziel','mehrdeutig','quelle','quellpfad'])
@pytest.mark.parametrize('tokenname', ['token','%74oken'])
def test_quellcache_braucht_eindeutige_ressourcenbindung(film, monkeypatch, bruch, tokenname):
    f = film
    f.tokenname = tokenname
    erster_lauf(f)
    key, teil = cache_nach_commitfehler(f, monkeypatch)
    s = lade(f.a)
    if bruch == 'ziel': s.teile[key]['ziel'] = 'data/fremd/video.mp4'
    if bruch == 'quelle': s.teile[key]['quellidentitaet'] = '0'*64
    if bruch == 'quellpfad':
        s.teile[key]['quellpfad'] = 'vimp/m107'
        s.teile[key]['vollstaendig'] = False
    if bruch == 'mehrdeutig':
        s.teile['f'*16] = dict(s.teile[key])
        f.a.schreibe_teil(teil.with_name('f'*16+'.teil'), [f.body])
    speichere(f.a, s)
    if bruch == 'quelle':
        assert f.download().dateien == {f.ziel} and f.bytes == len(f.body)
    else:
        vor = teil.read_bytes()
        assert not f.download().vollstaendig and f.bytes == 0
        assert teil.read_bytes() == vor


@pytest.mark.parametrize('nach_replace', [False, True])
def test_encode_statecommitfehler_hat_keine_falsche_bestaetigung(film, monkeypatch, nach_replace):
    from panda_sync.ablage import state as zustand
    f = film
    alt = erster_lauf(f)
    f.query, f.body = '&1001=', f.variante
    assert f.download().vollstaendig
    original_strom, original_state = Ablage.schreibe_strom, zustand.speichere

    def schreibfehler(self, pfad, chunks, **kw):
        if pfad == f.ziel and not nach_replace:
            raise OSError('synthetic-private-replace')
        return original_strom(self, pfad, chunks, **kw)

    def commitfehler(ablage, s):
        if nach_replace and not s.kodierung:
            raise OSError('synthetic-private-state-commit')
        return original_state(ablage, s)

    with monkeypatch.context() as m:
        m.setattr(Ablage, 'schreibe_strom', schreibfehler)
        m.setattr(zustand, 'speichere', commitfehler)
        assert not f.encode()[1].vollstaendig
    neu = lade(f.a).dateien[0]
    assert neu == alt and lade(f.a).teile and lade(f.a).kodierung
    assert (sha256(f.ziel) == neu.sha256) == (not nach_replace)
    # Der offene Auftrag ist der Cache: kein Body, die nächste Übernahme bestätigt.
    assert f.download().vollstaendig and f.bytes == 0
    assert f.encode()[1].vollstaendig
    assert sha256(f.ziel) == lade(f.a).dateien[0].sha256 != alt.sha256
    assert 'synthetic-private' not in f.n.log._stderr.getvalue()


def test_cleanupfehler_nach_bytevergleichscommit_bewahrt_gueltigen_nachweis(film, monkeypatch):
    f = film
    erster_lauf(f)
    f.query = '&1001='
    loesche = f.a.loesche_teil

    def fehler(p):
        if p.exists(): raise OSError('synthetic-private-cleanup')
        return loesche(p)

    monkeypatch.setattr(f.a, 'loesche_teil', fehler)
    assert not f.download().vollstaendig and f.starts == 0
    e = lade(f.a).dateien[0]
    assert sha256(f.ziel) == e.sha256 and e.quellinhalt_sha256 is not None
    assert lade(f.a).teile and 'synthetic-private' not in f.n.log._stderr.getvalue()


def test_fremder_adapterstate_und_bewegtes_ziel_bleiben_erhalten(film):
    f = film
    erster_lauf(f)
    f.query = '&1001='

    def adapter():
        s = lade(f.a)
        s.abrufe['panda-monatsansicht'] = {'abgerufen':'2026-10-28T10:00:00Z'}
        s.kurse['2'] = {'semester':'WS2026-27'}
        speichere(f.a, s)

    f.hook = adapter
    assert f.download().dateien == {f.ziel}
    s = lade(f.a)
    assert s.abrufe and s.kurse['2'] == {'semester':'WS2026-27'}
    ordner = f.ziel.parent.with_name('umbenannter-kurs')
    f.ziel.parent.rename(ordner)
    f.ziel = ordner/'video.mp4'
    f.link = replace(f.link, ordner=ordner)
    s.dateien[0].lokaler_pfad = str(f.ziel.relative_to(f.a.wurzel))
    speichere(f.a, s)
    f.query = '&1002='
    assert f.download().dateien == {f.ziel} and f.encode() == {}
    assert f.bytes == len(f.body) and sha256(f.ziel) == s.dateien[0].sha256


@pytest.mark.parametrize('bruch', ['rolle','herkunft'])
def test_quellhash_ersetzt_keine_aktuelle_policy(film, bruch):
    f = film
    alt = erster_lauf(f)
    f.query = '&1001='
    if bruch == 'rolle': f.n.kontext.setze_rolle(1, Rolle.LEHREND)
    else: f.n.kontext._links.clear()
    assert not f.download().vollstaendig and f.bytes == 0 and f.starts == 0
    assert lade(f.a).dateien[0] == alt


def test_dryrun_kein_body_oder_quellhashupgrade(film):
    f = film
    erster_lauf(f)
    vor = {p:p.read_bytes() for p in f.a.wurzel.rglob('*') if p.is_file() and 'logs' not in p.parts}
    f.a.dry_run = f.basis.dry_run = True
    f.query = '&1001='
    assert f.download().vollstaendig and f.bytes == 0 and f.starts == 0
    assert all(p.read_bytes()==b for p,b in vor.items())


@pytest.mark.parametrize('kanal', ['body','cache'])
def test_sourcehash_umgeht_keinen_secretschutz(film, monkeypatch, kanal):
    f = film
    alt = erster_lauf(f)
    if kanal == 'body':
        f.query = '&1001='
        f.body = (f.token.encode() + f.body)[:len(f.body)]
    else:
        key, teil = cache_nach_commitfehler(f, monkeypatch)
        teil.write_bytes((f.token.encode()+f.body)[:len(f.body)])
        s = lade(f.a)
        s.teile[key]['sha256'] = sha256(teil)
        s.dateien[0].quellinhalt_sha256 = sha256(teil)
        speichere(f.a, s)
    assert not f.download().vollstaendig and f.starts == 0
    assert sha256(f.ziel) == alt.sha256
    assert f.token not in f.n.log._stderr.getvalue()
    for p in (f.a.wurzel/'logs').glob('*'):
        assert f.token.encode() not in p.read_bytes()


@pytest.mark.parametrize('mutation', ['keine','headers','kopie','kopie_fehler'])
def test_bestaetigter_rohbestand_bleibt_an_alten_hash_gebunden(film, monkeypatch, mutation):
    f = film
    # Gültiger alter V3-Bestand, der noch keinen Kodiernachweis hat.
    assert f.download().vollstaendig
    s = lade(f.a)
    ((k, auftrag),) = s.kodierung.items()
    f.a.schreibe(f.ziel, f.body)
    s.dateien.append(DateiEintrag('vimp/m106', **auftrag['version'], sha256=hashlib.sha256(f.body).hexdigest(),
                                  lokaler_pfad=str(f.ziel.relative_to(f.a.wurzel)),
                                  quellidentitaet=auftrag['quellidentitaet']))
    s.kodierung, s.teile = {}, {}
    speichere(f.a, s)
    f.a.loesche_teil(f.a.wurzel/'state/teile'/f'{k}.teil')
    alt = lade(f.a).dateien[0]
    assert not alt.kodiert and alt.sha256 == hashlib.sha256(f.body).hexdigest()

    with monkeypatch.context() as m:
        if mutation == 'headers':
            senden = f.n.client.senden
            def kopf(*args, **kw):
                a = senden(*args, **kw)
                if a.regel == 'V3': aendere_gleichlang(f.ziel)
                return a
            m.setattr(f.n.client, 'senden', kopf)
        elif mutation in ('kopie','kopie_fehler'):
            schreibe = f.a.schreibe_teil
            def kopieren(pfad, chunks, **kw):
                def stuecke():
                    for i, chunk in enumerate(chunks):
                        yield chunk
                        if i == 0:
                            if mutation == 'kopie_fehler':
                                raise OSError('synthetic-private-rawcopy')
                            # Nach dem ersten kopierten Chunk, vor Lesen des letzten Chunks.
                            aendere_gleichlang(f.ziel)
                return schreibe(pfad, stuecke(), **kw)
            m.setattr(f.a, 'schreibe_teil', kopieren)
        result = f.download()

    assert f.bytes == 0
    if mutation == 'keine':
        assert result.vollstaendig and f.encode()[1].vollstaendig and f.starts == 1
    else:
        assert not result.vollstaendig and f.encode() == {} and f.starts == 0
        assert lade(f.a).dateien[0] == alt and not lade(f.a).teile
        assert not list((f.a.wurzel/'state/teile').glob('*.teil'))
        # Ohne neue Kopiermutation darf nur der bewiesene Rohbestand oder ein echter Neuabruf dienen.
        assert f.download().vollstaendig
        assert f.bytes == (0 if mutation == 'kopie_fehler' else len(f.body))
        assert f.encode()[1].vollstaendig and f.starts == 1
    neu = lade(f.a).dateien[0]
    assert neu.kodiert and neu.quellinhalt_sha256 == alt.sha256
    assert sha256(f.ziel) == neu.sha256 and not lade(f.a).teile
    assert 'synthetic-private-rawcopy' not in f.n.log._stderr.getvalue()
