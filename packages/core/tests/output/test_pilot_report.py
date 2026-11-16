import io
import json
from datetime import UTC, datetime

import pytest

from upb_sync_core.output import log as log_module
from upb_sync_core.output.log import Log
from upb_sync_core.output.pilot_report import evaluate, log_areas
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.run import Area, AreaStatus


def evidence(tmp_path, *, status=AreaStatus.COMPLETE):
    register = SecretRegister()
    log = Log.open_in(tmp_path, register, strict=True, stderr=io.StringIO(), run='0123456789abcdef')
    log.event(step='run_start', source='panda', ids=[980011],
              version='0.1.0', commit='0123456789abcdef0123456789abcdef01234567')
    areas = [Area('panda:'+name, status if name=='course:980011' else AreaStatus.COMPLETE)
                for name in ('course-list', 'course:980011', 'grades:980011', 'announcements:980011',
                             'events-ics', 'events-month-view', 'events-html:980011', 'encoding')]
    log_areas(log, 'panda', areas)
    log.event(source='panda', method='GET', host='panda.uni-paderborn.de', rule='P1', status=200, duration_ms=7)
    log.event(source='panda', method='GET', error='policy_url', level='warning')
    log.event(step='ffmpeg', metric='exit_code', value=0, duration_ms=42)
    log.event(source='panda', step='encoding_state', metric='jobs', value=3, count=1,
                 comparison='service_active')
    log.event(source='panda', metric='confirmed_files', value=2, ids=[980011])
    log.event(source='panda', metric='encoding_pending', value=1, ids=[980011])
    log.net_completion('panda')
    log.event(step='run_end', metric='exit_code', value=1, count=len(areas))
    log.close()
    return next(tmp_path.iterdir())


def test_limited_evidence_with_rejection_without_rule_and_mixed_areas(tmp_path):
    path = evidence(tmp_path, status=AreaStatus.INCOMPLETE)
    report = evaluate(path, source='panda', course=980011)
    assert report['complete'] is False
    assert report['requests'] == {'P1': 1}
    assert report['rejected'] == 1
    assert report['ffmpeg'] == {'succeeded': 1, 'duration_ms': [42]}
    assert report['confirmed_files'] == [{'ids': [980011], 'count': 2}]
    assert {b['status'] for b in report['areas']} == {'complete', 'incomplete'}
    assert report['resources'] == {'body_transfer': 'not_measured', 'ram_peak': 'not_measured'}


def test_same_exitcode_loses_area_difference_not(tmp_path):
    a = tmp_path/'a'; a.mkdir()
    b = tmp_path/'b'; b.mkdir()
    full = evaluate(evidence(a), source='panda', course=980011)
    part = evaluate(evidence(b, status=AreaStatus.INCOMPLETE), source='panda', course=980011)
    assert full['exit_code'] == part['exit_code'] == 1
    assert full['areas'] != part['areas']


@pytest.mark.parametrize('fraction', ['feld', 'json', 'time', 'run', 'type', 'fehlend', 'count', 'fremdkurs', 'altlog', 'doppelt'])
def test_unchecked_or_missing_input_is_incomplete_without_raw_output(tmp_path, capsys, fraction):
    path = evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    name = 'SynthetischerPrivatnameUndGeheimwert'
    if fraction == 'feld': lines[0][name] = name
    if fraction == 'time': lines[0]['time'] = name
    if fraction == 'run': lines[0]['run'] = name
    if fraction == 'type': lines[1]['metric'] = name
    if fraction == 'fehlend': del lines[1]
    if fraction == 'doppelt':
        lines.insert(1, dict(lines[1]))
        lines[-1]['count'] += 1
    if fraction == 'count': lines[-1]['count'] = 0
    if fraction == 'fremdkurs': lines[2]['ids'] = [980013]
    if fraction == 'altlog':
        lines = [z for z in lines if z.get('step') != 'area_end']
    path.write_text('\n'.join(json.dumps(z) for z in lines) + ('\n'+name if fraction == 'json' else '')+'\n')
    report = evaluate(path, source='panda', course=980011)
    assert report['complete'] is False
    assert name not in json.dumps(report)
    assert name not in capsys.readouterr().out


def test_area_names_only_after_fixed_classification_log(tmp_path):
    register = SecretRegister()
    secret = 'SynthetischerPrivatnameUndGeheimwert'
    register.remember(secret)
    stderr = io.StringIO()
    log = Log.open_in(tmp_path, register, strict=True, stderr=stderr)
    log_areas(log, 'panda', [Area('panda:course:'+secret, AreaStatus.COMPLETE)])
    log.close()
    assert secret not in stderr.getvalue() + next(tmp_path.iterdir()).read_text()
    assert 'log_field_inadmissible' in stderr.getvalue()


@pytest.mark.parametrize('source,name,type,ids', [
    ('panda','panda:events-inventory:course-980011','events_inventory',[980011]),
    ('panda','panda:events-inventory:general-WS2026-27','events_inventory_general',[2026,27]),
    ('paul','paul:exams:WS2026-27','exams',[2026,27]),
    ('paul','paul:sessions:2026-11','sessions',[2026,11]),
    ('paul','paul:modules','modules',[]),  # plan paul-modules
    ('uni-web','rules:SS2027','rules',[2027]),
])
def test_present_area_contracts_classified(tmp_path, source, name, type, ids):
    log = Log.open_in(tmp_path, SecretRegister(), strict=True, stderr=io.StringIO())
    log_areas(log, source, [Area(name, AreaStatus.COMPLETE)])
    log.close()
    z = json.loads(next(tmp_path.iterdir()).read_text())
    assert z['source'] == source and z['metric'] == type and z['ids'] == ids



def test_foreign_run_occupied_not_the_started_call(tmp_path):
    report = evaluate(evidence(tmp_path), source='panda', course=980011, run='fedcba9876543210')
    assert report['complete'] is False
    assert 'report_incomplete' in report['errors']


def test_known_secrets_also_in_numeric_identifiers_caught(tmp_path):
    register = SecretRegister()
    register.remember('980011')
    report = evaluate(evidence(tmp_path), source='panda', course=980011, register=register)
    assert report == {'complete': False, 'errors': ['secret_filtered']}



def test_missing_confirmed_inventory_count_is_no_complete_evaluation(tmp_path):
    path = evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    path.write_text('\n'.join(json.dumps(z) for z in lines if z.get('metric') != 'confirmed_files')+'\n')
    report = evaluate(path, source='panda', course=980011)
    assert 'report_incomplete' in report['errors']



# encoding state in the F report (plan Medien-zweistufig §7.3; M6)

def full_evidence(tmp_path):
    """Otherwise complete PANDA pilot evidence; only the encoding state varies."""
    log = Log.open_in(tmp_path, SecretRegister(), strict=True, stderr=io.StringIO(), run='0123456789abcdef')
    log.event(step='run_start', source='panda', ids=[980011],
              version='0.1.0', commit='0123456789abcdef0123456789abcdef01234567')
    areas = [Area('panda:'+name, AreaStatus.COMPLETE)
                for name in ('course-list', 'course:980011', 'grades:980011', 'announcements:980011',
                             'events-ics', 'events-month-view', 'events-html:980011', 'encoding')]
    log_areas(log, 'panda', areas)
    log.event(source='panda', step='encoding_state', metric='jobs', value=3, count=0,
                 comparison='service_active')
    log.event(source='panda', metric='confirmed_files', value=2, ids=[980011])
    log.event(source='panda', metric='encoding_pending', value=1, ids=[980011])
    for rule in ('P1','P2','P3','P4','P8','P9','P10','P11','P13'):
        log.event(source='panda', method='POST' if rule in ('P2','P9','P11') else 'GET',
                     rule=rule, host='panda.uni-paderborn.de', status=200, duration_ms=0)
    log.net_completion('panda')
    log.event(step='run_end', metric='exit_code', value=0, count=len(areas))
    log.close()
    return next(tmp_path.iterdir())


def test_report_with_encoding_state_and_pending_files(tmp_path):
    report = evaluate(full_evidence(tmp_path), source='panda', course=980011)
    assert report['complete'] is True and report['errors'] == []
    assert report['encoding'] == {'open': 3, 'discarded': 0, 'service': 'service_active'}
    assert report['pending_files'] == [{'ids': [980011], 'count': 1}]
    assert {'type': 'encoding', 'ids': [], 'status': 'complete'} in report['areas']
    assert report['ffmpeg'] == {'succeeded': 0, 'duration_ms': []}
    (tmp_path/'discarded').mkdir()
    discarded = evaluate(evidence(tmp_path/'discarded'), source='panda', course=980011)
    assert discarded['encoding'] == {'open': 3, 'discarded': 1, 'service': 'service_active'}


@pytest.mark.parametrize('fraction', ['stand_fehlt', 'stand_doppelt', 'stand_vergleich', 'stand_wert',
                                   'bereich_fehlt', 'ausstehend_fehlt', 'ausstehend_fremdkurs'])
def test_encoding_state_exactly_a_valid_state_line(tmp_path, fraction):
    path = full_evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    state_now = next(z for z in lines if z.get('step') == 'encoding_state')
    if fraction == 'stand_fehlt': lines.remove(state_now)
    if fraction == 'stand_doppelt': lines.insert(lines.index(state_now), dict(state_now))
    if fraction == 'stand_vergleich': state_now['comparison'] = 'dienst_vielleicht'
    if fraction == 'stand_wert': state_now['value'] = -1
    if fraction == 'bereich_fehlt':
        lines = [z for z in lines if z.get('metric') != 'encoding']
        lines[-1]['count'] -= 1
    pending = next(z for z in lines if z.get('metric') == 'encoding_pending')
    if fraction == 'ausstehend_fehlt': lines.remove(pending)
    if fraction == 'ausstehend_fremdkurs': pending['ids'] = [980013]
    path.write_text('\n'.join(json.dumps(z) for z in lines)+'\n')
    report = evaluate(path, source='panda', course=980011)
    assert 'report_incomplete' in report['errors'] and report['complete'] is False


def test_encoding_area_classified():
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        log = Log.open_in(Path(d), SecretRegister(), strict=True, stderr=io.StringIO())
        log_areas(log, 'panda', [Area('panda:encoding', AreaStatus.INCOMPLETE)])
        log.close()
        z = json.loads(next(Path(d).iterdir()).read_text())
    assert (z['metric'], z['ids'], z['comparison']) == ('encoding', [], 'incomplete')


def test_report_keys_and_old_log_names_ec8(tmp_path):
    """Plan english-contracts EC8: report keys from §3.7; a log with old field names is not evaluated."""
    report = evaluate(full_evidence(tmp_path), source='panda', course=980011)
    assert set(report) == {'source', 'ids', 'complete', 'areas', 'requests', 'rejected', 'ffmpeg', 'confirmed_files',
                           'pending_files', 'resources', 'errors', 'exit_code', 'wall_time_ms', 'run',
                           'encoding', 'version', 'commit'}
    assert set(report['areas'][0]) == {'type', 'ids', 'status'}
    assert report['resources'] == {'body_transfer': 'not_measured', 'ram_peak': 'not_measured'}
    old = tmp_path / 'old.log'
    old.write_text(json.dumps({'zeit': '2026-01-01T00:00:00.000000Z', 'lauf': '0123456789abcdef',
                               'stufe': 'info', 'schritt': 'lauf_start'}) + '\n')
    result = evaluate(old, source='panda', course=980011)
    assert result['complete'] is False and 'report_incomplete' in result['errors']


# Plan ops-diagnostics OD9: version and commit from `run_start` in the report.

def test_report_takes_version_and_commit_from_run_start(tmp_path):
    report = evaluate(full_evidence(tmp_path), source='panda', course=980011)
    assert (report['version'], report['commit']) == ('0.1.0', '0123456789abcdef0123456789abcdef01234567')
    assert report['complete'] is True


@pytest.mark.parametrize('missing', ['version', 'commit'])
def test_run_start_without_version_or_commit_is_incomplete(tmp_path, missing):
    path = full_evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    del lines[0][missing]
    path.write_text(''.join(json.dumps(z) + '\n' for z in lines))
    report = evaluate(path, source='panda', course=980011)
    assert report['complete'] is False and 'report_incomplete' in report['errors'] and missing not in report


def test_intentional_skips_are_no_report_errors_od16(tmp_path):
    """Plan ops-diagnostics OD16: skip lines without error leave the F report complete."""
    path = full_evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    base = {k: lines[0][k] for k in ('time', 'run')}
    lines[1:1] = [{**base, 'level': 'info', 'source': 'panda', 'step': 'activity_skipped', 'ids': [9900003],
                   'comparison': 'blocked_d42'},
                  {**base, 'level': 'info', 'source': 'panda', 'step': 'course_skipped', 'ids': [980012],
                   'comparison': 'role_teaching'}]
    path.write_text(''.join(json.dumps(z) + '\n' for z in lines))
    report = evaluate(path, source='panda', course=980011)
    assert report['complete'] is True and report['errors'] == []


# No dry run (plan user-decisions §6a, D158; UD17, F8)

def _with_start(tmp_path, comparison):
    path = full_evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    start = next(z for z in lines if z.get('step') == 'run_start')
    start.pop('comparison', None)
    if comparison is not None:
        start['comparison'] = comparison
    path.write_text(''.join(json.dumps(z) + '\n' for z in lines))
    return path


def test_report_without_mode_ud17(tmp_path):
    report = evaluate(_with_start(tmp_path, None), source='panda', course=980011)
    assert 'mode' not in report and report['complete'] is True


def test_old_log_with_writing_is_read_like_without_the_field_ud17(tmp_path, monkeypatch):
    # Fixed log clock: otherwise `wall_time_ms` of the two logs differs when one is written slower (flaky).
    frozen = datetime(2026, 11, 7, tzinfo=UTC)
    monkeypatch.setattr(log_module, '_now', lambda: frozen)
    a, b = tmp_path / 'a', tmp_path / 'b'
    a.mkdir(); b.mkdir()
    old = evaluate(_with_start(a, 'writing'), source='panda', course=980011)
    new = evaluate(_with_start(b, None), source='panda', course=980011)
    assert old['complete'] is True and {k: v for k, v in old.items() if k != 'run'} == \
        {k: v for k, v in new.items() if k != 'run'}


def test_old_log_of_a_dry_run_is_incomplete_ud17(tmp_path):
    report = evaluate(_with_start(tmp_path, 'dry_run'), source='panda', course=980011)
    assert report['complete'] is False and 'log_field_inadmissible' in report['errors']


def test_deferred_area_is_reported_with_its_status_del23(tmp_path):
    """Plan deletion §8 (D292): the F report knows the area status `deferred`."""
    path = full_evidence(tmp_path)
    lines = [json.loads(z) for z in path.read_text().splitlines()]
    for z in lines:
        if z.get('step') == 'area_end' and z.get('metric') == 'course':
            z['comparison'], z['error'] = 'deferred', 'deletion_deferred'
    path.write_text(''.join(json.dumps(z) + '\n' for z in lines))
    report = evaluate(path, source='panda', course=980011)
    assert {'type': 'course', 'ids': [980011], 'status': 'deferred', 'error': 'deletion_deferred'} in report['areas']
    assert report['complete'] is False


@pytest.mark.parametrize('code', [0, 1, 2, 3, 4, 130, 143])
def test_run_end_with_every_process_code_sch12(tmp_path, code):
    """Plan scheduler §5.2 (SCH12): run_end with exit 3 (login refused) is valid evidence."""
    path = evidence(tmp_path)
    lines = path.read_text().splitlines()
    end = json.loads(lines[-1])
    assert end['step'] == 'run_end'
    end['value'] = code
    path.write_text('\n'.join([*lines[:-1], json.dumps(end)]) + '\n')
    report = evaluate(path, source='panda', course=980011)
    assert report['exit_code'] == code
    assert 'log_field_inadmissible' not in report['errors']
