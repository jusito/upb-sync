import io
import json

import pytest

from panda_sync.output.log import Log
from panda_sync.output.pilot_report import evaluate, log_areas
from panda_sync.secret.register import SecretRegister
from panda_sync.run import Area, AreaStatus


def evidence(tmp_path, *, status=AreaStatus.COMPLETE):
    register = SecretRegister()
    log = Log.open_in(tmp_path, register, strict=True, stderr=io.StringIO(), run='0123456789abcdef')
    log.event(schritt='lauf_start', quelle='panda', ids=[980011], vergleich='schreibend')
    areas = [Area('panda:'+name, status if name=='kurs:980011' else AreaStatus.COMPLETE)
                for name in ('kursliste', 'kurs:980011', 'bewertungen:980011', 'ankuendigungen:980011',
                             'termine-ics', 'termine-monatsansicht', 'termine-html:980011', 'kodierung')]
    log_areas(log, 'panda', areas)
    log.event(quelle='panda', methode='GET', host='panda.uni-paderborn.de', regel='P1', status=200, dauer_ms=7)
    log.event(quelle='panda', methode='GET', fehler='policy_url', stufe='warnung')
    log.event(schritt='ffmpeg', kennzahl='exit_code', wert=0, dauer_ms=42)
    log.event(quelle='panda', schritt='kodierung_stand', kennzahl='auftraege', wert=3, anzahl=1,
                 vergleich='dienst_aktiv')
    log.event(quelle='panda', kennzahl='bestaetigte_dateien', wert=2, ids=[980011])
    log.event(quelle='panda', kennzahl='kodierung_ausstehend', wert=1, ids=[980011])
    log.net_completion('panda')
    log.event(schritt='lauf_ende', kennzahl='exit_code', wert=1, anzahl=len(areas))
    log.close()
    return next(tmp_path.iterdir())


def test_limited_evidence_with_rejection_without_rule_and_mixed_areas(tmp_path):
    path = evidence(tmp_path, status=AreaStatus.INCOMPLETE)
    report = evaluate(path, quelle='panda', kurs=980011)
    assert report['vollstaendig'] is False
    assert report['requests'] == {'P1': 1}
    assert report['abgelehnt'] == 1
    assert report['ffmpeg'] == {'erfolgreich': 1, 'dauer_ms': [42]}
    assert report['bestaetigte_dateien'] == [{'ids': [980011], 'anzahl': 2}]
    assert {b['zustand'] for b in report['bereiche']} == {'vollstaendig', 'unvollstaendig'}
    assert report['ressourcen'] == {'bodytransfer': 'nicht_gemessen', 'ram_spitze': 'nicht_gemessen'}


def test_same_exitcode_loses_area_difference_not(tmp_path):
    a = tmp_path/'a'; a.mkdir()
    b = tmp_path/'b'; b.mkdir()
    full = evaluate(evidence(a), quelle='panda', kurs=980011)
    part = evaluate(evidence(b, status=AreaStatus.INCOMPLETE), quelle='panda', kurs=980011)
    assert full['exit_code'] == part['exit_code'] == 1
    assert full['bereiche'] != part['bereiche']


@pytest.mark.parametrize('fraction', ['feld', 'json', 'zeit', 'lauf', 'typ', 'fehlend', 'anzahl', 'fremdkurs', 'altlog', 'doppelt'])
def test_unchecked_or_missing_input_is_incomplete_without_raw_output(tmp_path, capsys, fraction):
    path = evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    name = 'SynthetischerPrivatnameUndGeheimwert'
    if fraction == 'feld': lines[0][name] = name
    if fraction == 'zeit': lines[0]['zeit'] = name
    if fraction == 'lauf': lines[0]['lauf'] = name
    if fraction == 'typ': lines[1]['kennzahl'] = name
    if fraction == 'fehlend': del lines[1]
    if fraction == 'doppelt':
        lines.insert(1, dict(lines[1]))
        lines[-1]['anzahl'] += 1
    if fraction == 'anzahl': lines[-1]['anzahl'] = 0
    if fraction == 'fremdkurs': lines[2]['ids'] = [980013]
    if fraction == 'altlog':
        lines = [z for z in lines if z.get('schritt') != 'bereich_ende']
    path.write_text('\n'.join(json.dumps(z) for z in lines) + ('\n'+name if fraction == 'json' else '')+'\n')
    report = evaluate(path, quelle='panda', kurs=980011)
    assert report['vollstaendig'] is False
    assert name not in json.dumps(report)
    assert name not in capsys.readouterr().out


def test_area_names_only_after_fixed_classification_log(tmp_path):
    register = SecretRegister()
    secret = 'SynthetischerPrivatnameUndGeheimwert'
    register.remember(secret)
    stderr = io.StringIO()
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log_areas(log, 'panda', [Area('panda:kurs:'+secret, AreaStatus.COMPLETE)])
    log.close()
    assert secret not in stderr.getvalue() + next(tmp_path.iterdir()).read_text()
    assert 'log_feld_unzulaessig' in stderr.getvalue()


@pytest.mark.parametrize('quelle,name,typ,ids', [
    ('panda','panda:termine-bestand:kurs-980011','termine_bestand',[980011]),
    ('panda','panda:termine-bestand:allgemein-WS2026-27','termine_bestand_allgemein',[2026,27]),
    ('paul','paul:pruefungen:WS2026-27','pruefungen',[2026,27]),
    ('paul','paul:sitzungen:2026-11','sitzungen',[2026,11]),
    ('uni-web','regeln:SS2027','regeln',[2027]),
])
def test_present_area_contracts_classified(tmp_path, quelle, name, typ, ids):
    log = Log.open_in(tmp_path, SecretRegister(), strict=True, stderr=io.StringIO())
    log_areas(log, quelle, [Area(name, AreaStatus.COMPLETE)])
    log.close()
    z = json.loads(next(tmp_path.iterdir()).read_text())
    assert z['quelle'] == quelle and z['kennzahl'] == typ and z['ids'] == ids



def test_foreign_run_occupied_not_the_started_call(tmp_path):
    report = evaluate(evidence(tmp_path), quelle='panda', kurs=980011, run='fedcba9876543210')
    assert report['vollstaendig'] is False
    assert 'bericht_unvollstaendig' in report['fehler']


def test_known_secrets_also_in_numeric_identifiers_caught(tmp_path):
    register = SecretRegister()
    register.remember('980011')
    report = evaluate(evidence(tmp_path), quelle='panda', kurs=980011, register=register)
    assert report == {'vollstaendig': False, 'fehler': ['secret_gefiltert']}



def test_missing_confirmed_inventory_count_is_no_complete_evaluation(tmp_path):
    path = evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    path.write_text('\n'.join(json.dumps(z) for z in lines if z.get('kennzahl') != 'bestaetigte_dateien')+'\n')
    report = evaluate(path, quelle='panda', kurs=980011)
    assert 'bericht_unvollstaendig' in report['fehler']



# encoding state in the F report (plan Medien-zweistufig §7.3; M6)

def full_evidence(tmp_path):
    """Otherwise complete PANDA pilot evidence; only the encoding state varies."""
    log = Log.open_in(tmp_path, SecretRegister(), strict=True, stderr=io.StringIO(), run='0123456789abcdef')
    log.event(schritt='lauf_start', quelle='panda', ids=[980011], vergleich='schreibend')
    areas = [Area('panda:'+name, AreaStatus.COMPLETE)
                for name in ('kursliste', 'kurs:980011', 'bewertungen:980011', 'ankuendigungen:980011',
                             'termine-ics', 'termine-monatsansicht', 'termine-html:980011', 'kodierung')]
    log_areas(log, 'panda', areas)
    log.event(quelle='panda', schritt='kodierung_stand', kennzahl='auftraege', wert=3, anzahl=0,
                 vergleich='dienst_aktiv')
    log.event(quelle='panda', kennzahl='bestaetigte_dateien', wert=2, ids=[980011])
    log.event(quelle='panda', kennzahl='kodierung_ausstehend', wert=1, ids=[980011])
    for rule in ('P1','P2','P3','P4','P8','P9','P10','P11','P13'):
        log.event(quelle='panda', methode='POST' if rule in ('P2','P9','P11') else 'GET',
                     regel=rule, host='panda.uni-paderborn.de', status=200, dauer_ms=0)
    log.net_completion('panda')
    log.event(schritt='lauf_ende', kennzahl='exit_code', wert=0, anzahl=len(areas))
    log.close()
    return next(tmp_path.iterdir())


def test_report_with_encoding_state_and_pending_files(tmp_path):
    report = evaluate(full_evidence(tmp_path), quelle='panda', kurs=980011)
    assert report['vollstaendig'] is True and report['fehler'] == []
    assert report['kodierung'] == {'offen': 3, 'verworfen': 0, 'dienst': 'dienst_aktiv'}
    assert report['ausstehende_dateien'] == [{'ids': [980011], 'anzahl': 1}]
    assert {'typ': 'kodierung', 'ids': [], 'zustand': 'vollstaendig'} in report['bereiche']
    assert report['ffmpeg'] == {'erfolgreich': 0, 'dauer_ms': []}
    (tmp_path/'verworfen').mkdir()
    discarded = evaluate(evidence(tmp_path/'verworfen'), quelle='panda', kurs=980011)
    assert discarded['kodierung'] == {'offen': 3, 'verworfen': 1, 'dienst': 'dienst_aktiv'}


@pytest.mark.parametrize('fraction', ['stand_fehlt', 'stand_doppelt', 'stand_vergleich', 'stand_wert',
                                   'bereich_fehlt', 'ausstehend_fehlt', 'ausstehend_fremdkurs'])
def test_encoding_state_exactly_a_valid_state_line(tmp_path, fraction):
    path = full_evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    state_now = next(z for z in lines if z.get('schritt') == 'kodierung_stand')
    if fraction == 'stand_fehlt': lines.remove(state_now)
    if fraction == 'stand_doppelt': lines.insert(lines.index(state_now), dict(state_now))
    if fraction == 'stand_vergleich': state_now['vergleich'] = 'dienst_vielleicht'
    if fraction == 'stand_wert': state_now['wert'] = -1
    if fraction == 'bereich_fehlt':
        lines = [z for z in lines if z.get('kennzahl') != 'kodierung']
        lines[-1]['anzahl'] -= 1
    pending = next(z for z in lines if z.get('kennzahl') == 'kodierung_ausstehend')
    if fraction == 'ausstehend_fehlt': lines.remove(pending)
    if fraction == 'ausstehend_fremdkurs': pending['ids'] = [980013]
    path.write_text('\n'.join(json.dumps(z) for z in lines)+'\n')
    report = evaluate(path, quelle='panda', kurs=980011)
    assert 'bericht_unvollstaendig' in report['fehler'] and report['vollstaendig'] is False


def test_encoding_area_classified():
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        log = Log.open_in(Path(d), SecretRegister(), strict=True, stderr=io.StringIO())
        log_areas(log, 'panda', [Area('panda:kodierung', AreaStatus.INCOMPLETE)])
        log.close()
        z = json.loads(next(Path(d).iterdir()).read_text())
    assert (z['kennzahl'], z['ids'], z['vergleich']) == ('kodierung', [], 'unvollstaendig')
