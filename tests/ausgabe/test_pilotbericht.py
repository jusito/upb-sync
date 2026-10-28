import io
import json

import pytest

from panda_sync.ausgabe.log import Log
from panda_sync.ausgabe.pilotbericht import auswerten, protokolliere_bereiche
from panda_sync.geheim.register import SecretRegister
from panda_sync.lauf import Bereich, Zustand


def beleg(tmp_path, *, zustand=Zustand.VOLLSTAENDIG):
    register = SecretRegister()
    log = Log.oeffne(tmp_path, register, streng=True, stderr=io.StringIO(), lauf='0123456789abcdef')
    log.ereignis(schritt='lauf_start', quelle='panda', ids=[980011], vergleich='schreibend')
    bereiche = [Bereich('panda:'+name, zustand if name=='kurs:980011' else Zustand.VOLLSTAENDIG)
                for name in ('kursliste', 'kurs:980011', 'bewertungen:980011', 'ankuendigungen:980011',
                             'termine-ics', 'termine-monatsansicht', 'termine-html:980011')]
    protokolliere_bereiche(log, 'panda', bereiche)
    log.ereignis(quelle='panda', methode='GET', host='panda.uni-paderborn.de', regel='P1', status=200, dauer_ms=7)
    log.ereignis(quelle='panda', methode='GET', fehler='policy_url', stufe='warnung')
    log.ereignis(schritt='ffmpeg', kennzahl='exit_code', wert=0, dauer_ms=42)
    log.ereignis(quelle='panda', kennzahl='bestaetigte_dateien', wert=2, ids=[980011])
    log.netz_abschluss('panda')
    log.ereignis(schritt='lauf_ende', kennzahl='exit_code', wert=1, anzahl=len(bereiche))
    log.schliessen()
    return next(tmp_path.iterdir())


def test_begrenzter_beleg_mit_ablehnung_ohne_regel_und_gemischten_bereichen(tmp_path):
    pfad = beleg(tmp_path, zustand=Zustand.UNVOLLSTAENDIG)
    bericht = auswerten(pfad, quelle='panda', kurs=980011)
    assert bericht['vollstaendig'] is False
    assert bericht['requests'] == {'P1': 1}
    assert bericht['abgelehnt'] == 1
    assert bericht['ffmpeg'] == {'erfolgreich': 1, 'dauer_ms': [42]}
    assert bericht['bestaetigte_dateien'] == [{'ids': [980011], 'anzahl': 2}]
    assert {b['zustand'] for b in bericht['bereiche']} == {'vollstaendig', 'unvollstaendig'}
    assert bericht['ressourcen'] == {'bodytransfer': 'nicht_gemessen', 'ram_spitze': 'nicht_gemessen'}


def test_gleicher_exitcode_verliert_bereichsunterschied_nicht(tmp_path):
    a = tmp_path/'a'; a.mkdir()
    b = tmp_path/'b'; b.mkdir()
    voll = auswerten(beleg(a), quelle='panda', kurs=980011)
    teil = auswerten(beleg(b, zustand=Zustand.UNVOLLSTAENDIG), quelle='panda', kurs=980011)
    assert voll['exit_code'] == teil['exit_code'] == 1
    assert voll['bereiche'] != teil['bereiche']


@pytest.mark.parametrize('bruch', ['feld', 'json', 'zeit', 'lauf', 'typ', 'fehlend', 'anzahl', 'fremdkurs', 'altlog', 'doppelt'])
def test_ungepruefte_oder_fehlende_eingabe_ist_unvollstaendig_ohne_rohausgabe(tmp_path, capsys, bruch):
    pfad = beleg(tmp_path)
    zeilen = [json.loads(z) for z in pfad.read_text().splitlines()]
    name = 'SynthetischerPrivatnameUndGeheimwert'
    if bruch == 'feld': zeilen[0][name] = name
    if bruch == 'zeit': zeilen[0]['zeit'] = name
    if bruch == 'lauf': zeilen[0]['lauf'] = name
    if bruch == 'typ': zeilen[1]['kennzahl'] = name
    if bruch == 'fehlend': del zeilen[1]
    if bruch == 'doppelt':
        zeilen.insert(1, dict(zeilen[1]))
        zeilen[-1]['anzahl'] += 1
    if bruch == 'anzahl': zeilen[-1]['anzahl'] = 0
    if bruch == 'fremdkurs': zeilen[2]['ids'] = [980013]
    if bruch == 'altlog':
        zeilen = [z for z in zeilen if z.get('schritt') != 'bereich_ende']
    pfad.write_text('\n'.join(json.dumps(z) for z in zeilen) + ('\n'+name if bruch == 'json' else '')+'\n')
    bericht = auswerten(pfad, quelle='panda', kurs=980011)
    assert bericht['vollstaendig'] is False
    assert name not in json.dumps(bericht)
    assert name not in capsys.readouterr().out


def test_bereichsnamen_nur_nach_fester_klassifikation_loggen(tmp_path):
    register = SecretRegister()
    geheim = 'SynthetischerPrivatnameUndGeheimwert'
    register.merke(geheim)
    stderr = io.StringIO()
    log = Log.oeffne(tmp_path, register, streng=True, stderr=stderr)
    protokolliere_bereiche(log, 'panda', [Bereich('panda:kurs:'+geheim, Zustand.VOLLSTAENDIG)])
    log.schliessen()
    assert geheim not in stderr.getvalue() + next(tmp_path.iterdir()).read_text()
    assert 'log_feld_unzulaessig' in stderr.getvalue()


@pytest.mark.parametrize('quelle,name,typ,ids', [
    ('panda','panda:termine-bestand:kurs-980011','termine_bestand',[980011]),
    ('panda','panda:termine-bestand:allgemein-WS2026-27','termine_bestand_allgemein',[2026,27]),
    ('paul','paul:pruefungen:WS2026-27','pruefungen',[2026,27]),
    ('paul','paul:sitzungen:2026-11','sitzungen',[2026,11]),
    ('uni-web','regeln:SS2027','regeln',[2027]),
])
def test_vorhandene_bereichsvertraege_klassifiziert(tmp_path, quelle, name, typ, ids):
    log = Log.oeffne(tmp_path, SecretRegister(), streng=True, stderr=io.StringIO())
    protokolliere_bereiche(log, quelle, [Bereich(name, Zustand.VOLLSTAENDIG)])
    log.schliessen()
    z = json.loads(next(tmp_path.iterdir()).read_text())
    assert z['quelle'] == quelle and z['kennzahl'] == typ and z['ids'] == ids



def test_fremder_lauf_belegt_nicht_den_gestarteten_aufruf(tmp_path):
    bericht = auswerten(beleg(tmp_path), quelle='panda', kurs=980011, lauf='fedcba9876543210')
    assert bericht['vollstaendig'] is False
    assert 'bericht_unvollstaendig' in bericht['fehler']


def test_bekannte_secrets_auch_in_numerischen_kennungen_abgefangen(tmp_path):
    register = SecretRegister()
    register.merke('980011')
    bericht = auswerten(beleg(tmp_path), quelle='panda', kurs=980011, register=register)
    assert bericht == {'vollstaendig': False, 'fehler': ['secret_gefiltert']}



def test_fehlende_bestaetigte_bestandszahl_ist_keine_vollstaendige_auswertung(tmp_path):
    pfad = beleg(tmp_path)
    zeilen = [json.loads(z) for z in pfad.read_text().splitlines()]
    pfad.write_text('\n'.join(json.dumps(z) for z in zeilen if z.get('kennzahl') != 'bestaetigte_dateien')+'\n')
    bericht = auswerten(pfad, quelle='panda', kurs=980011)
    assert 'bericht_unvollstaendig' in bericht['fehler']
