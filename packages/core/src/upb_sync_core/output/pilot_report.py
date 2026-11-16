"""Bounded F evidence from the existing typed run log; no network or secret loading."""

import json
import math
import re
from datetime import datetime
from pathlib import Path

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import CHECKER
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.net.rules import RULES

_SEM = r"(?:WS([0-9]{4})-([0-9]{2})|SS([0-9]{4}))"
# Names are classified only here, never passed through. Fixed pairs pattern -> type (plan
# english-contracts §4.4): every literal has one target.
_PATTERN = {
    'panda': (
        (r'panda', 'source'),
        (r'panda:course-list', 'course_list'),
        (r'panda:course-selection', 'course_selection'),
        (r'panda:encoding', 'encoding'),
        (r'panda:course:([1-9][0-9]*)', 'course'),
        (r'panda:grades:([1-9][0-9]*)', 'grades'),
        (r'panda:announcements:([1-9][0-9]*)', 'announcements'),
        (r'panda:events-html:([1-9][0-9]*)', 'events_html'),
        (r'panda:events-ics', 'events_ics'),
        (r'panda:events-month-view', 'events_month_view'),
        (r'panda:events-write', 'events_write'),
        (r'panda:events-inventory:course-([1-9][0-9]*)', 'events_inventory'),
        (r'panda:events-inventory:general-'+_SEM, 'events_inventory_general'),
    ),
    **{q: (
        (re.escape(q), 'source'),
        (re.escape(q)+':login', 'login'),
        (re.escape(q)+':write', 'write'),
        (re.escape(q)+':events-inventory:(?:general|timetable)-'+_SEM, 'events_inventory_general'),
        (r'rules', 'rules'),
        (r'rules:'+_SEM, 'rules'),
        *(([(r'paul:exams:'+_SEM, 'exams'),
             (r'paul:sessions:([0-9]{4})-(0[1-9]|1[0-2])', 'sessions'), (r'paul:modules', 'modules')]) if q=='paul' else
          [(r'uni-web:table', 'table'), (r'uni-web:deadlines', 'deadlines')]),
    ) for q in ('paul', 'uni-web')},
}
_TYPES = {q: frozenset(type for _, type in pattern) for q, pattern in _PATTERN.items()}
_COURSE_TYPES = frozenset(('course', 'grades', 'announcements', 'events_html', 'events_inventory'))
_STATUSES = frozenset(('complete', 'incomplete', 'deferred'))
_SERVICE = frozenset(('service_active', 'service_silent', 'service_missing'))
_RULES = frozenset(r.id for r in RULES)

_META = frozenset(('time', 'run', 'level', 'source'))
_NET_FIELDS = frozenset(('method', 'host', 'rule', 'status', 'duration_ms'))
_SOURCE_RULES = {q: frozenset(r for r in _RULES if r[0] in letters)
                for q,letters in (('panda','PVY'), ('paul','AC'), ('uni-web','W'))}
_METHODS_RULE = {r: frozenset(rule.method for rule in RULES if rule.id == r) for r in _RULES}
_FINAL_DESTINATION_RULES = frozenset(r.id for r in RULES if r.final_destination)
_REQUIRED_RULES = {'panda': frozenset(('P1','P2','P3','P4','P8','P9','P10','P11','P13')),
                  'paul': frozenset(('A1','A2','A3','A4','C1','C2','C3','C4','C5','C7')),
                  'uni-web': frozenset(('W1','W2'))}


def _request_kind(z, source):
    """Required fields per network event; regular non-requests stay explicitly visible."""
    step = z.get('step')
    if not _NET_FIELDS & z.keys() and step not in ('chain_ended','destination_read_only'):
        return None
    if z.get('source') != source or 'method' not in z:
        raise ValueError
    rule = z.get('rule')
    if rule is not None and rule not in _SOURCE_RULES[source]:
        raise ValueError
    if step in ('chain_ended','destination_read_only'):
        allowed = _FINAL_DESTINATION_RULES if step == 'chain_ended' else {'P5'}
        if (z.keys() != _META | {'step','method','rule'} or z['method'] != 'GET' or
                z['level'] != 'info' or rule not in allowed):
            raise ValueError
        return None
    if not z.keys() <= _META | _NET_FIELDS | {'error'}:
        raise ValueError
    if 'duration_ms' in z:
        if (not (_META | {'method','rule','host','duration_ms'}) <= z.keys() or
                rule is None or z['method'] not in _METHODS_RULE[rule] or
                ('status' not in z and z.get('error') not in ('net_timeout','net_error'))):
            raise ValueError
        return 'sent'
    if 'error' not in z or 'status' in z or z['level'] != 'warning':
        raise ValueError
    return 'rejected'


def log_areas(log, source, areas):
    """Reduce existing area names to fixed types and numbers before logging."""
    for area in areas:
        for pattern, type in _PATTERN.get(source, ()):
            match = re.fullmatch(pattern, area.name)
            if match is not None:
                log.event(step='area_end', source=source, metric=type,
                             comparison=area.status.value,
                             ids=[int(g) for g in match.groups() if g is not None], error=area.error)
                break
        else:
            log.event(level='error', error=ErrorCode.LOG_FIELD_INADMISSIBLE)


def _object(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError
        result[k] = v
    return result


def _line(text):
    z = json.loads(text, object_pairs_hook=_object)
    if not isinstance(z, dict) or not {'time', 'run', 'level'} <= z.keys():
        raise ValueError
    if not isinstance(z['run'], str) or re.fullmatch(r'[0-9a-f]{16}', z['run']) is None:
        raise ValueError
    if not isinstance(z['time'], str) or re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z', z['time']) is None:
        raise ValueError
    datetime.fromisoformat(z['time'])
    for k, v in z.items():
        if k not in ('time', 'run') and (k not in CHECKER or not CHECKER[k](v)):
            raise ValueError
    if 'value' in z and not math.isfinite(z['value']):
        raise ValueError
    return z


def evaluate(path: Path | None, *, source: str, course: int | None = None, run: str | None = None, register=None) -> dict:
    """Evaluate one complete single log file; raw data never leaves this function."""
    report = {'source': source, 'ids': [] if course is None else [course], 'complete': False,
               'areas': [], 'requests': {}, 'rejected': 0,
               'ffmpeg': {'succeeded': 0, 'duration_ms': []}, 'confirmed_files': [],
               'pending_files': [],
               'resources': {'body_transfer': 'not_measured', 'ram_peak': 'not_measured'},
               'errors': []}
    expected_run = run
    valid, start, finish, run = True, None, None, None
    error, seen = set(), set()
    net_completion = None
    states = []
    try:
        if path is None or Path(path).is_symlink():
            raise ValueError
        with open(path, encoding='utf-8') as file:
            for text in file:
                try:
                    z = _line(text)
                    if run is None:
                        run = z['run']
                    if z['run'] != run or (expected_run is not None and z['run'] != expected_run) or finish is not None:
                        raise ValueError
                    if z.get('source', source) != source:
                        raise ValueError
                    if z.get('error'):
                        error.add(z['error'])
                    if z.get('step') == 'run_start':
                        if start is not None or z.get('source') != source or z.get('ids', []) != report['ids']:
                            raise ValueError
                        # Logs before D158: `writing` is ignored; a dry run wrote nothing and is no evidence
                        if z.get('comparison') == 'dry_run':
                            error.add(ErrorCode.LOG_FIELD_INADMISSIBLE.value)
                        elif z.get('comparison', 'writing') != 'writing':
                            raise ValueError
                        for key in ('version', 'commit'):  # plan ops-diagnostics §4.2 (D65)
                            if key in z:
                                report[key] = z[key]
                        start = z
                    elif start is None:
                        raise ValueError
                    if z.get('step') == 'area_end':
                        area_type, ids = z.get('metric'), z.get('ids')
                        if area_type not in _TYPES[source] or z.get('comparison') not in _STATUSES or ids is None:
                            raise ValueError
                        if source == 'panda' and area_type in _COURSE_TYPES and ids != [course]:
                            raise ValueError
                        identifier = (area_type, *ids)
                        if identifier in seen:
                            raise ValueError
                        seen.add(identifier)
                        b = {'type': area_type, 'ids': ids, 'status': z['comparison']}
                        if z.get('error'):
                            b['error'] = z['error']
                        report['areas'].append(b)
                    kind = _request_kind(z, source) if z.get('step') != 'ffmpeg' else None
                    if kind is not None:
                        if net_completion is not None:
                            raise ValueError
                        if kind == 'sent':
                            rule = z['rule']
                            report['requests'][rule] = report['requests'].get(rule, 0)+1
                        else:
                            report['rejected'] += 1
                    if z.get('step') == 'net_completion':
                        if (net_completion is not None or z.keys() != _META | {'step','metric','value','count'} or
                                z.get('metric') != 'requests' or z['level'] != 'info' or type(z.get('value')) is not int or z['value'] < 0):
                            raise ValueError
                        net_completion = z
                    if z.get('step') == 'ffmpeg':
                        if z.get('metric') != 'exit_code' or z.get('value') != 0 or 'duration_ms' not in z:
                            raise ValueError
                        report['ffmpeg']['succeeded'] += 1
                        report['ffmpeg']['duration_ms'].append(z['duration_ms'])
                    if z.get('metric') in ('confirmed_files', 'encoding_pending'):
                        if z.get('ids') != [course] or type(z.get('value')) is not int or z['value'] < 0:
                            raise ValueError
                        field = 'confirmed_files' if z['metric'] == 'confirmed_files' else 'pending_files'
                        report[field].append({'ids': [course], 'count': z['value']})
                    if z.get('step') == 'encoding_state':
                        # Plan Medien-zweistufig §7.3: open jobs, unreported discards, service state.
                        if (z.get('metric') != 'jobs' or type(z.get('value')) is not int or z['value'] < 0
                                or z.get('comparison') not in _SERVICE or type(z.get('count')) is not int):
                            raise ValueError
                        states.append({'open': z['value'], 'discarded': z['count'], 'service': z['comparison']})
                    if z.get('step') == 'run_end':
                        if z.get('metric') != 'exit_code' or type(z.get('value')) is not int or z['value'] not in (0,1,2,3,4,130,143):
                            raise ValueError
                        finish = z
                except (ValueError, TypeError, KeyError, OverflowError):
                    valid = False
    except (OSError, UnicodeError, ValueError):
        valid = False
    types = {b['type'] for b in report['areas']}
    expected = {'panda': {'course_list', 'course', 'grades', 'announcements', 'events_ics',
                          'events_month_view', 'events_html', 'encoding'},
                'paul': {'exams', 'sessions', 'rules', 'modules'},
                'uni-web': {'table', 'deadlines', 'rules'}}[source]
    if finish is not None:
        report['exit_code'] = finish['value']
    if start is not None and finish is not None:
        duration = datetime.fromisoformat(finish['time'])-datetime.fromisoformat(start['time'])
        if duration.total_seconds() >= 0:
            report['wall_time_ms'] = int(duration.total_seconds()*1000)
        else:
            valid = False
    if run is not None:
        report['run'] = run
    if source == 'panda':
        if len(states) == 1:
            report['encoding'] = states[0]
        if len(states) != 1 or len(report['pending_files']) != 1:
            error.add(ErrorCode.REPORT_INCOMPLETE.value)
    elif states or report['pending_files']:
        error.add(ErrorCode.REPORT_INCOMPLETE.value)
    if start is not None and not {'version', 'commit'} <= start.keys():
        error.add(ErrorCode.REPORT_INCOMPLETE.value)
    if not valid or start is None or finish is None or finish.get('count') != len(report['areas']) or not expected <= types or (source == 'panda' and len(report['confirmed_files']) != 1):
        error.add(ErrorCode.REPORT_INCOMPLETE.value)
    if (net_completion is None or net_completion['value'] != sum(report['requests'].values()) or
            net_completion['count'] != report['rejected'] or not _REQUIRED_RULES[source] <= report['requests'].keys()):
        error.add(ErrorCode.REPORT_INCOMPLETE.value)
    report['errors'] = sorted(error)
    report['complete'] = (ErrorCode.REPORT_INCOMPLETE.value not in error and
        not error & {ErrorCode.SECRET_FILTERED.value, ErrorCode.LOG_FIELD_INADMISSIBLE.value, ErrorCode.LIBRARY_LOG.value} and
        report['rejected'] == 0 and report.get('exit_code') == 0 and
        all(b['status'] == 'complete' for b in report['areas']))
    register = register or SecretRegister()
    if register.contains_structure(report):
        return {'complete': False, 'errors': [ErrorCode.SECRET_FILTERED.value]}
    return report
