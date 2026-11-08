import os
import json
from datetime import UTC, datetime

import pytest

from helpers.panda_routes import HOST, PANDA, PandaScenario, ajax_calls, page
from helpers.paths import SYNC_SCRIPTS
from upb_sync_core.storage.state import load
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import Area, AreaStatus, exit_code
from upb_sync.media.job import MediaResult
from upb_sync.sources.panda import PandaSource

NOW = datetime(2026,10,28,10,tzinfo=UTC)


def folder(u, kind, key):
    """Folder of a source ID through the manifest (plan readability §4)."""
    return u.storage.root/load(u.storage).manifest[kind][str(key)]['path']


def grade(u, cmid):
    return next(i for i in load(u.storage).manifest['grade_items']['980011'].values() if i.get('cmid')==cmid)


def fresh_run(u, net):
    from dataclasses import replace
    from upb_sync_core.net.client import PolicyClient
    from upb_sync_core.net.context import Context
    from upb_sync_core.net.transport import Transport

    context = Context()
    return replace(u, context=context, client=PolicyClient(context,u.log,u.register,Transport(net.redirected)))


class _Calls(list):
    courses = None  # evaluated courses of the last encoding state


def fake_media(monkeypatch, net, *, error_course=None):
    calls = _Calls()

    def process(links,u):
        links = tuple(links)
        calls.append(('verarbeite',len(net.server.requests),links))
        return MediaResult(True,frozenset({u.storage.root/'data/download.pdf'}),())

    def encoding_state(u, courses, *, pilot=False):
        calls.append(('kodierstand',len(net.server.requests),()))
        calls.courses = tuple(sorted(courses))
        return Area('panda:encoding', AreaStatus.INCOMPLETE if error_course in courses else AreaStatus.COMPLETE,
                       ErrorCode.FFMPEG_ERROR if error_course in courses else None)

    monkeypatch.setattr('upb_sync.media.sync.process',process)
    monkeypatch.setattr('upb_sync_core.media.encoding.encoding_state',encoding_state)
    return calls


def test_four_courses_positive_role_and_no_teachers_exit_error(panda, net, monkeypatch):
    u,r = panda
    scenario = PandaScenario(r,subtopics=True)
    calls = fake_media(monkeypatch,net)
    source = PandaSource(now=NOW)
    result = source.sync(u)
    assert exit_code(result) == 1
    assert next(b for b in result if b.name=='panda:course:980090').error == ErrorCode.ROLE_UNCLEAR
    assert not any('980012' in b.name for b in result)
    state = load(u.storage)
    assert set(state.manifest['courses']) == {'980011', '980013'}
    assert len(state.manifest['sections']) >= 22 and not list((u.storage.root/'data').rglob('*__*'))
    assert state.courses['980012']['role'] == 'teaching'
    assert state.courses['980090']['role'] == 'unclear'
    assert state.courses['980013']['inprogress']
    assert calls[-1][0] == 'kodierstand' and sum(c[0]=='kodierstand' for c in calls)==1
    assert calls[-1][1] == len(net.server.requests)
    assert calls.courses == (980011, 980013)  # evaluated courses, without teaching and unclear ones
    assert {'data/download.pdf'} <= {str(p.relative_to(u.storage.root)) for p in source.confirmed_files[980011]}
    assert not any(a.path.startswith(('/mod/quiz/','/mod/workshop/')) or 'lang=' in a.path for a in net.server.requests)
    assert all(a['args']['classification']!='all' for a in ajax_calls(net.server) if 'classification' in a['args'])
    assert not any(z.get('error') in ('role_missing','a1_missing','origin_missing') for z in net.log_lines())
    # Plan ops-diagnostics OD16: the teaching course is an info skip without error; unclear stays a warning.
    skipped = {z['ids'][0]: z for z in net.log_lines() if z.get('step')=='course_skipped'}
    assert skipped[980012]['level']=='info' and skipped[980012]['comparison']=='role_teaching'
    assert 'error' not in skipped[980012]
    assert (skipped[980090]['level'], skipped[980090]['error']) == ('warning', 'role_unclear')
    assert 'error=role_teaching' not in net.log._stderr.getvalue()


def test_simple_run_productive_ce_and_integrity(panda, net):
    u,r = panda
    scenario = PandaScenario(r,four=False)
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result)==0
    courses = load(u.storage).manifest['courses']
    assert len(courses)==2 and all((u.storage.root/c['path']).is_dir() for c in courses.values())
    assert list((u.storage.root/'data').rglob('events.json'))
    request_logs = [z for z in net.log_lines() if z.get('method') and z.get('status')]
    assert all(z['rule'] in {f'P{i}' for i in range(1,14)} for z in request_logs)
    assert not any(z.get('error') for z in request_logs)


def test_encoding_error_only_in_report_area(panda, net, monkeypatch):
    """Plan Medien-zweistufig §7.3: an encoding error no longer makes the course area incomplete."""
    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net,error_course=980011)
    result = PandaSource(now=NOW).sync(u)
    assert next(b for b in result if b.name=='panda:course:980011').status == AreaStatus.COMPLETE
    assert next(b for b in result if b.name=='panda:encoding').error == ErrorCode.FFMPEG_ERROR
    assert exit_code(result) == 1


# moodle-coverage D234: a timeout or a page of another course at P5 skips only that activity (MC1, MC2 and
# test_page_of_another_course_skips_only_that_activity); the whole course fails only for the cases of plan §3.4.
@pytest.mark.parametrize('fraction',['login','struktur'])
def test_failed_page_course_unchanged(panda, net, monkeypatch, fraction):
    from helpers.panda_routes import page
    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net)
    old = u.storage.root/'data/WS2026-27/alt__980011'
    old.mkdir(parents=True)
    (old/'bestand.txt').write_bytes(b'Alter Bestand')
    before = {p.relative_to(old):(p.read_bytes(),p.stat().st_mtime_ns) for p in old.rglob('*') if p.is_file()}
    if fraction=='timeout':
        net.server.route('GET',HOST,'/mod/page/view.php',delay=.1)
        monkeypatch.setattr('upb_sync_core.net.client.DEFAULT_TIMEOUT',{'connect':.03,'read':.03,'write':.03,'pool':.03})
    elif fraction=='login':
        r.get('/mod/page/view.php',page('login'))
    elif fraction=='fremder_kurs':
        r.get('/mod/page/view.php',page('page',980099,9900001,'<div class="box generalbox">x</div>'))
    else:
        r.get('/course/view.php',page('course',980011,'', '<li id="module-9999999"></li>'))
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result)==1
    assert before == {p.relative_to(old):(p.read_bytes(),p.stat().st_mtime_ns) for p in old.rglob('*') if p.is_file()}
    assert '980011' not in load(u.storage).manifest['courses']


def test_page_of_another_course_skips_only_that_activity(panda, net, monkeypatch):
    from helpers.panda_routes import page
    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net)
    r.get('/mod/page/view.php',page('page',980099,9900001,'<div class="box generalbox">x</div>'))
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result)==1
    assert {b.name: b.error for b in result if b.name.startswith('panda:course:')} == {
        'panda:course:980011': ErrorCode.PAGE_UNRECOGNIZED, 'panda:course:980013': ErrorCode.PAGE_UNRECOGNIZED}
    assert {'980011', '980013'} <= set(load(u.storage).manifest['courses'])


def test_edit_switch_after_role_skips(panda, net, monkeypatch):
    u,r = panda
    scenario = PandaScenario(r,four=False)
    scenario.course_page_editmode.add(980011)
    fake_media(monkeypatch,net)
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result)==0
    assert not any(b.name=='panda:course:980011' for b in result)
    assert load(u.storage).courses['980011']['role']=='teaching'
    assert not (u.storage.root/'data/WS2026-27/Beispielkurs').exists()
    (z,) = [z for z in net.log_lines() if z.get('step')=='course_skipped']
    assert (z['level'], z['comparison'], z['ids']) == ('info', 'role_teaching', [980011]) and 'error' not in z


def test_second_run_no_byte_and_no_mtime_changed(panda, net):
    u,r = panda
    PandaScenario(r,four=False)
    assert exit_code(PandaSource(now=NOW).sync(u))==0
    data = u.storage.root/'data'
    before = {p.relative_to(data):(p.read_bytes(),p.stat().st_mtime_ns) for p in data.rglob('*') if p.is_file()}
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net)))==0
    after = {p.relative_to(data):(p.read_bytes(),p.stat().st_mtime_ns) for p in data.rglob('*') if p.is_file()}
    assert before == after


def test_d40_grade_feedback_own_file_review_preserve_and_update(panda, net):
    u,r=panda
    scenario=PandaScenario(r,four=False)
    scenario.graded.add(9900023)
    assert exit_code(PandaSource(now=NOW).sync(u))==0
    dir=folder(u,'activities',9900023)
    own=dir/'my-submission/loesung.txt'
    own.parent.mkdir()
    own.write_text('Eigene Lösung')
    quiz=folder(u,'activities',9900003)
    review=quiz/'review__a930001.md'
    review.write_text('Alter Review')
    inventory={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in (dir/'feedback.md',own,review)}
    assert grade(u,9900023)['values']['grade']=='10'
    scenario.graded.clear()
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net)))==0
    assert inventory=={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in inventory}
    assert grade(u,9900023)['values']['grade']=='10'  # "-" keeps the stored value (D40)
    scenario.graded.add(9900023)
    scenario.grade_value='20'
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net)))==0
    assert grade(u,9900023)['values']['grade']=='20'
    assert own.read_text()=='Eigene Lösung' and review.read_text()=='Alter Review'


def test_secrets_from_all_emitted_removed(panda, net, monkeypatch, capsys):
    u,r=panda
    scenario=PandaScenario(r,four=False)
    state=scenario.statuses[980011]
    state['section'][0]['cmlist'].append('9900089')
    state['cm'].append({'id':'9900089','name':'Video','module':'vimp','sectionid':state['section'][0]['id'],'uservisible':True})
    original=scenario.course

    def html(request):
        route=original(request)
        links=r.replace('<a href="https://panda.uni-paderborn.de/course/view.php?id=980011&amp;sesskey=<SESSKEY>">Kurs</a><a href="https://videos.uni-paderborn.de/media/embed?key=<VIMP_KEY>">ViMP</a><a href="https://paul.uni-paderborn.de/?ARGUMENTS=<SESSKEY>">PAUL</a>')
        route.body=route.body.replace(b'Abschnittstext',links.encode())
        return route

    r.server.routes[('GET',HOST,'/course/view.php')]=html
    fake_media(monkeypatch,net)
    assert exit_code(PandaSource(now=NOW).sync(u))==0
    output='\n'.join(p.read_text() for name in ('data','state','logs') for p in (u.storage.root/name).rglob('*') if p.is_file())
    output+=capsys.readouterr().err
    assert not u.register.contains(output)
    assert '(https://panda.uni-paderborn.de/course/view.php?id=980011)ViMPPAUL' in output  # removed links keep their labels
    assert all(u.register.contains(r.secrets[k]) for k in ('LOGINTOKEN','SESSKEY','VIMP_KEY','VIMP_TOKEN','AUTHTOKEN'))


def test_ics_teacher_course_also_without_month_metadata_nowhere_export(panda, net, monkeypatch):
    u,r=panda
    PandaScenario(r)
    fake_media(monkeypatch,net)
    route=r.server.routes[('GET',HOST,'/calendar/export_execute.php')]
    event=b'BEGIN:VEVENT\r\nUID:93009999@panda.uni-paderborn.de\r\nSUMMARY:Lehrendenereignis\r\nCATEGORIES:Tutor\r\nDTSTART:20261108T100000Z\r\nDTEND:20261108T110000Z\r\nEND:VEVENT\r\n'
    route.body=route.body.replace(b'END:VCALENDAR',event+b'END:VCALENDAR')
    PandaSource(now=NOW).sync(u)
    output='\n'.join(p.read_text() for p in (u.storage.root/'data').rglob('*.json'))
    assert 'Lehrendenereignis' not in output


@pytest.mark.parametrize("fraction", ["unknown", "incomplete"])
def test_pilot_without_complete_matching_census_no_course_requests(panda, net, fraction):
    u, r = panda
    s = PandaScenario(r, four=False)
    if fraction == "incomplete":
        original = r.functions['core_course_get_enrolled_courses_by_timeline_classification']
        r.functions['core_course_get_enrolled_courses_by_timeline_classification'] = lambda a: (
            {'courses': None} if a['classification'] == 'inprogress' else original(a))
    result = PandaSource(course=980099 if fraction == 'unknown' else 980011, now=NOW).sync(u)
    assert exit_code(result) == 1
    assert not any(a['methodname'] != 'core_course_get_enrolled_courses_by_timeline_classification'
                   for a in ajax_calls(net.server))
    assert not any(a.path.startswith(('/course/', '/grade/', '/mod/', '/calendar/')) for a in net.server.requests)
    assert not list((u.storage.root/'data').iterdir())
    assert not list((u.storage.root/'state').iterdir())


def test_pilot_only_chosen_course_global_calendar_general(panda, net):
    from urllib.parse import parse_qs, urlsplit
    u, r = panda
    s = PandaScenario(r, four=False)
    # Create foreign inventory and role info through a complete run.
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    foreign = folder(u,'courses',980013)
    before = {p:(p.read_bytes(), p.stat().st_mtime_ns) for p in foreign.rglob('*') if p.is_file()}
    role = dict(load(u.storage).courses['980013'])
    route = r.server.routes[('GET', HOST, '/calendar/export_execute.php')]
    def event(uid, title, category):
        return (f'BEGIN:VEVENT\r\nUID:{uid}@panda.uni-paderborn.de\r\nSUMMARY:{title}\r\n'
                f'CATEGORIES:{category}\r\nDTSTART:20261108T100000Z\r\nDTEND:20261108T110000Z\r\nEND:VEVENT\r\n').encode()
    route.body = route.body.replace(b'END:VCALENDAR',
        event(93009990, 'Ausgewaehlt', s.courses[980011]['shortname']) +
        event(93009991, 'FremderKurs', 'Langzeitkurs') +
        event(93009992, 'AllgemeinesEvent', 'site') + b'END:VCALENDAR')
    start = len(net.server.requests)
    source = PandaSource(course=980011, now=NOW)
    assert exit_code(source.sync(fresh_run(u, net))) == 0
    requests = net.server.requests[start:]
    for a in requests:
        if a.path.startswith(('/course/', '/grade/')):
            assert parse_qs(urlsplit(a.path).query)['id'] == ['980011']
    assert all(a['args'].get('courseid', 980011) in (1, 980011) for req in requests if req.path.startswith('/lib/ajax/') for a in json.loads(req.body))
    assert load(u.storage).courses['980013'] == role
    assert before == {p:(p.read_bytes(), p.stat().st_mtime_ns) for p in before}
    assert set(source.confirmed_files) <= {980011}
    texts = '\n'.join(p.read_text() for p in (u.storage.root/'data').rglob('events.json'))
    assert 'Ausgewaehlt' in texts and 'AllgemeinesEvent' in texts and 'FremderKurs' not in texts
    assert any(a.path.startswith('/calendar/export') for a in requests)



@pytest.mark.parametrize('url_redirect', [False, True])
def test_cli_pilot_through_productive_bce_to_validated_report(panda, net, monkeypatch, url_redirect):
    from upb_sync import cli
    from upb_sync_core.output.pilot_report import evaluate
    from upb_sync_core.net.transport import Transport
    u, r = panda
    scenario = PandaScenario(r, four=False)
    if url_redirect:
        state = scenario.statuses[980011]
        state['section'][0]['cmlist'].append('9900091')
        state['cm'].append({'id':'9900091','name':'Externer Link','module':'url',
                           'sectionid':state['section'][0]['id'],'uservisible':True})
        net.server.route('GET', HOST, '/mod/url/view.php', status=303,
                          header={'Location':'https://example.org/zulassiges-ziel'})
    (u.storage.root/'config').mkdir()
    monkeypatch.setenv('SYNC_ROOT', str(u.storage.root))
    monkeypatch.setenv('SYNC_RUN_ID', 'fedcba9876543210')
    monkeypatch.setattr(cli, 'load_credentials', lambda path, register, **kw: u.credentials)
    monkeypatch.setattr(cli, 'Transport', lambda: Transport(net.redirected))
    monkeypatch.setitem(cli.SOURCES, 'panda', lambda course: PandaSource(course=course, now=NOW))
    assert cli.main(['--source', 'panda', '--course', '980011']) == 0
    logs = [p for p in (u.storage.root/'logs').glob('*.log')
            if p.stat().st_size and json.loads(p.read_text().splitlines()[0])['run'] == 'fedcba9876543210']
    assert len(logs) == 1
    report = evaluate(logs[0], source='panda', course=980011, run='fedcba9876543210')
    assert report['complete'] is True
    assert report['requests']['P2'] == 1
    assert report['rejected'] == 0
    assert report['wall_time_ms'] >= 0
    assert 'mode' not in report  # D158
    assert sum(report['requests'].values()) == len(net.server.requests)
    assert not any(p.name=='Zweiter Kurs' for p in (u.storage.root/'data').rglob('*'))
    lines = [json.loads(z) for z in logs[0].read_text().splitlines()]
    diagnosis = {k:lines[0][k] for k in ('time','run','level','source')}
    diagnosis.update(step='net_body', comparison='read_error', ids=[980011])
    with_diagnosis = u.storage.root/'diagnose.log'
    with_diagnosis.write_text('\n'.join(json.dumps(z) for z in [*lines[:-1], diagnosis, lines[-1]])+'\n')
    extended = evaluate(with_diagnosis, source='panda', course=980011)
    assert extended == report
    for extra in ({'method':'GET'}, {'rule':'P7'}, {'status':200}, {'body':'SyntheticPrivateValue'}):
        with_diagnosis.write_text('\n'.join(json.dumps(z) for z in [*lines[:-1], {**diagnosis, **extra}, lines[-1]])+'\n')
        assert not evaluate(with_diagnosis, source='panda', course=980011)['complete']
    for fraction in ('method','host','rule','source','status','duration_ms','requests','fremdregel','doppelt',
                  'abschluss_fehlt','abschluss_doppelt','abschluss_zaehler','abschluss_ablehnungen'):
        copy_item = json.loads(json.dumps(lines))
        requests = [z for z in copy_item if 'method' in z and 'duration_ms' in z]
        if fraction in ('method','host','rule','source','status','duration_ms'):
            for z in requests: del z[fraction]
        elif fraction == 'requests': copy_item = [z for z in copy_item if 'method' not in z]
        elif fraction == 'fremdregel': requests[0]['rule'] = 'W1'
        elif fraction == 'doppelt': copy_item.insert(1,dict(requests[0]))
        elif fraction == 'abschluss_fehlt': copy_item = [z for z in copy_item if z.get('step') != 'net_completion']
        elif fraction == 'abschluss_doppelt':
            copy_item.insert(-1,dict(next(z for z in copy_item if z.get('step') == 'net_completion')))
        elif fraction in ('abschluss_zaehler','abschluss_ablehnungen'):
            next(z for z in copy_item if z.get('step') == 'net_completion')['value' if fraction == 'abschluss_zaehler' else 'count'] += 1
        path = u.storage.root/(fraction+'.log')
        path.write_text('\n'.join(json.dumps(z) for z in copy_item)+'\n')
        assert evaluate(path,source='panda',course=980011)['complete'] is False, fraction
    if url_redirect:
        assert any(z.get('step') == 'destination_read_only' for z in lines)
        assert report['requests']['P5'] == sum(z.get('rule') == 'P5' and 'duration_ms' in z for z in lines)
        # The same productive source path through the F orchestration: success stays 0.
        import importlib.util
        from pathlib import Path
        spec = importlib.util.spec_from_file_location('live_check_probe', SYNC_SCRIPTS/'live_check.py')
        runner = importlib.util.module_from_spec(spec); spec.loader.exec_module(runner)
        def source_run(args, root, run):
            monkeypatch.setenv('SYNC_RUN_ID', run)
            return cli.main(['--source','panda','--course','980011'])
        monkeypatch.setattr(runner, '_source_run', source_run)
        monkeypatch.chdir(u.storage.root)
        assert runner.main(['--source','panda','--course','980011']) == 0



def test_pilot_preserves_global_month_progress_for_later_full_run(panda, net, tmp_path):
    from dataclasses import replace
    from upb_sync_core.storage.storage import Storage
    u, r = panda
    PandaScenario(r, four=False)
    now = datetime(2026,11,10,10,tzinfo=UTC)
    event = {'id': 93008881, 'name': 'Nur im Oktober', 'timestart': 1791626400,
             'timeduration': 0, 'eventtype': 'course', 'modulename': '', 'course': {'id': 980013}}
    r.functions['core_calendar_get_calendar_monthly_view'] = lambda a: {
        'year': a['year'], 'month': a['month'], 'weeks': [{'days': [{'events': [event]}]}]
        if (a['year'],a['month']) == (2026,10) else []}
    assert exit_code(PandaSource(course=980011, now=now).sync(u)) == 0
    pilot_progress = load(u.storage).fetches.get('panda-month-view')
    start = len(net.server.requests)
    assert exit_code(PandaSource(now=now).sync(fresh_run(u, net))) == 0
    calls = [a for req in net.server.requests[start:] if req.path.startswith('/lib/ajax/')
               for a in json.loads(req.body) if a['methodname'] == 'core_calendar_get_calendar_monthly_view']
    assert (2026,10) in {(a['args']['year'],a['args']['month']) for a in calls}
    assert pilot_progress is None
    progress = load(u.storage).fetches['panda-month-view']
    foreign = folder(u,'courses',980013)/'events.json'
    events = json.loads(foreign.read_text())['events']
    assert any(t['id'] == 'panda:event:93008881' for t in events)
    # A fresh full run is the independent inventory/source ID check.
    control = tmp_path/'kontrolle'
    for name in ('data','state'): (control/name).mkdir(parents=True)
    fresh = replace(fresh_run(u,net), storage=Storage(control,u.register,u.log))
    assert exit_code(PandaSource(now=now).sync(fresh)) == 0
    control_events = json.loads((folder(fresh,'courses',980013)/'events.json').read_text())['events']
    assert events == control_events
    assert load(fresh.storage).fetches['panda-month-view'] == progress
    # A later pilot must not change an existing global progress either.
    assert exit_code(PandaSource(course=980011, now=datetime(2026,11,20,10,tzinfo=UTC)).sync(fresh_run(u,net))) == 0
    assert load(u.storage).fetches['panda-month-view'] == progress


# encoding state, report area panda:kodierung and reported marker (plan Medien-zweistufig §4.3a, §7.3; M5, M6)

from datetime import timedelta

from upb_sync_core.storage import state as status
from upb_sync_core.media import encoding

SINCE = '2026-11-03T09:00:00.000000Z'


def _job_in_state(u, k, course, *, cmid=None, copies=()):
    s = load(u.storage)
    s.encoding_jobs[k] = {'inputs':[k], 'source_content_sha256':'1'*64, 'source_path':f'vimp/m{cmid or 1}',
                      'version':{'etag':None,'size':1,'last_modified':None}, 'source_identity':None,
                      'tracks':[], 'audio':None, 'duration':None, 'course':course, 'cmid':cmid,
                      'copies':[dict(k) for k in copies], 'since':SINCE}
    status.save(u.storage, s)


def _service_state(u, *, heartbeat=0, epoch='e'*32, discarded=(), retries=None):
    d = status.newer_service_state()
    d['epoch'] = epoch
    d['heartbeat'] = None if heartbeat is None else status.timestamp(datetime.now(UTC)-timedelta(minutes=heartbeat))
    d['discarded'] = [{'number':nr, 'job':f'{nr:016x}', 'course':course, 'cmid':cmid, 'error':error, 'time':SINCE}
                      for nr, course, cmid, error in discarded]
    d['retries'] = {f'{nr:016x}':{'number':nr, 'course':course, 'cmid':cmid, 'error':error, 'count':count,
                                         'last':SINCE} for nr, course, cmid, error, count in (retries or ())}
    d['next_number'] = 1 + max([m[0] for m in discarded] + [m[0] for m in (retries or ())] + [0])
    status.save_service_state(u.storage, d)


def _lines(net, step):
    return [z for z in net.log_lines() if z.get('step') == step]


@pytest.fixture
def ku(panda):
    u, _ = panda
    return u


def test_state_line_open_jobs_on_active_service_complete(ku, net):
    _job_in_state(ku, 'a'*16, 980011, cmid=5)
    _job_in_state(ku, 'b'*16, 980013)
    _service_state(ku, heartbeat=1)
    b = encoding.encoding_state(ku, {980011, 980013})
    assert b == Area('panda:encoding', AreaStatus.COMPLETE)
    (z,) = _lines(net, 'encoding_state')
    assert (z['metric'], z['value'], z['count'], z['comparison']) == ('jobs', 2, 0, 'service_active')
    assert z['source'] == 'panda'


@pytest.mark.parametrize('heart,expected', [('missing', 'encoding_service_missing'), ('ungueltig', 'encoding_service_missing'),
                                           (16, 'encoding_service_silent')])
def test_open_without_active_service_exit_1(ku, net, heart, expected):
    _job_in_state(ku, 'a'*16, 980011)
    if heart == 'ungueltig':
        (ku.storage.root/'state/encoding-service.json').write_text('{"version": 1}')
    elif heart != 'missing':
        _service_state(ku, heartbeat=heart)
    b = encoding.encoding_state(ku, {980011})
    assert b.status == AreaStatus.INCOMPLETE and b.error == ErrorCode(expected)
    assert exit_code([b]) == 1
    assert _lines(net, 'encoding_state')[0]['comparison'] == expected.replace('encoding_service', 'service')


def test_heartbeat_older_15_min_silent_with_patched_clock(ku, monkeypatch):
    """M11: if the main loop hangs, the heartbeat ages; after 15 min the sync reports silently."""
    _job_in_state(ku, 'a'*16, 980011)
    _service_state(ku, heartbeat=0)
    assert encoding.encoding_state(ku, {980011}).status == AreaStatus.COMPLETE
    now = datetime.now(UTC)
    monkeypatch.setattr(encoding, '_now', lambda: now + timedelta(minutes=14))
    assert encoding.encoding_state(ku, {980011}).status == AreaStatus.COMPLETE
    monkeypatch.setattr(encoding, '_now', lambda: now + timedelta(minutes=15, seconds=1))
    assert encoding.encoding_state(ku, {980011}).error == ErrorCode.ENCODING_SERVICE_SILENT


def test_no_open_jobs_complete_without_service(ku, net):
    assert encoding.encoding_state(ku, {980011}) == Area('panda:encoding', AreaStatus.COMPLETE)
    assert _lines(net, 'encoding_state')[0]['comparison'] == 'service_missing'


def test_discarded_message_once_reported_marker_set(ku, net):
    _service_state(ku, discarded=[(1, 980011, 5, 'ffmpeg_timeout'), (2, 980013, None, 'ffmpeg_error')],
                 retries=[(3, 980011, 6, 'encoding_crash', 2)])
    b = encoding.encoding_state(ku, {980011, 980013})
    assert b.status == AreaStatus.INCOMPLETE and b.error == ErrorCode.FFMPEG_TIMEOUT
    lines = _lines(net, 'encoding_report')
    assert [(z['level'], z['error'], z['ids'], z['comparison']) for z in lines] == [
        ('error', 'job_discarded', [980011, 5], 'ffmpeg_timeout'),
        ('error', 'job_discarded', [980013], 'ffmpeg_error'),
        ('warning', 'job_retry', [980011, 6], 'encoding_crash')]
    assert _lines(net, 'encoding_state')[0]['count'] == 2
    assert load(ku.storage).encoding_reports == {'980011':{'epoch':'e'*32,'number':3}, '980013':{'epoch':'e'*32,'number':2}}
    # Next run without a new report: complete, exit 0.
    assert encoding.encoding_state(ku, {980011, 980013}) == Area('panda:encoding', AreaStatus.COMPLETE)
    assert len(_lines(net, 'encoding_report')) == 3


def test_repetition_alone_is_warning_exit_0(ku, net):
    _service_state(ku, retries=[(1, 980011, 6, 'storage_write_error', 1)])
    b = encoding.encoding_state(ku, {980011})
    assert b.status == AreaStatus.COMPLETE and exit_code([b]) == 0
    assert _lines(net, 'encoding_report')[0]['level'] == 'warning'


def test_discard_after_evaluation_comes_in_next_run(ku, net):
    _service_state(ku, discarded=[(1, 980011, None, 'ffmpeg_error')])
    encoding.encoding_state(ku, {980011})
    # Between evaluation and end of run the service discards another job (higher nr).
    _service_state(ku, discarded=[(1, 980011, None, 'ffmpeg_error'), (2, 980011, None, 'ffmpeg_timeout')])
    b = encoding.encoding_state(ku, {980011})
    assert b.error == ErrorCode.FFMPEG_TIMEOUT and exit_code([b]) == 1
    assert [z['comparison'] for z in _lines(net, 'encoding_report')] == ['ffmpeg_error', 'ffmpeg_timeout']


def test_pilot_reports_only_own_course_and_counts_only_own_jobs(ku, net):
    _job_in_state(ku, 'a'*16, 980013)  # foreign open job, service missing
    _service_state(ku, heartbeat=None, discarded=[(1, 980013, None, 'ffmpeg_error')])
    (ku.storage.root/'state/encoding-service.json').unlink()
    assert encoding.encoding_state(ku, {980011}, pilot=True) == Area('panda:encoding', AreaStatus.COMPLETE)
    assert _lines(net, 'encoding_state')[0]['value'] == 0
    _service_state(ku, heartbeat=0, discarded=[(1, 980013, None, 'ffmpeg_error')])
    assert encoding.encoding_state(ku, {980011}, pilot=True).status == AreaStatus.COMPLETE
    assert load(ku.storage).encoding_reports == {}
    # The next run with course 980013 reports the discard.
    assert encoding.encoding_state(ku, {980011, 980013}).error == ErrorCode.FFMPEG_ERROR
    # A copy in the pilot course counts as an own job.
    _job_in_state(ku, 'c'*16, 980013, copies=[{'target':'data/k.mp4','course':980011,'cmid':None}])
    encoding.encoding_state(ku, {980011}, pilot=True)
    assert _lines(net, 'encoding_state')[-1]['value'] == 1


def test_new_epoch_reports_all_reports_the_course_new(ku, net):
    _service_state(ku, discarded=[(1, 980011, None, 'ffmpeg_error')])
    encoding.encoding_state(ku, {980011})
    _service_state(ku, epoch='f'*32, discarded=[(1, 980011, None, 'ffmpeg_error')])
    assert encoding.encoding_state(ku, {980011}).error == ErrorCode.FFMPEG_ERROR
    assert load(ku.storage).encoding_reports['980011'] == {'epoch':'f'*32, 'number':1}


def test_panda_run_with_open_job_without_service(panda, net):
    """M5/M6 through B: state line exactly once, area panda:kodierung, course area stays complete."""
    u, r = panda
    PandaScenario(r, four=False)
    _job_in_state(u, 'a'*16, 980011)
    result = PandaSource(now=NOW).sync(u)
    enc = next(b for b in result if b.name == 'panda:encoding')
    assert enc.error == ErrorCode.ENCODING_SERVICE_MISSING and exit_code(result) == 1
    assert all(b.status == AreaStatus.COMPLETE for b in result if b.name != 'panda:encoding')
    assert len(_lines(net, 'encoding_state')) == 1
    _service_state(u, heartbeat=0)
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0


def test_folder_index_html_is_kept_od14(panda, net):
    """Plan ops-diagnostics OD14 (D67): `index.html` from a Moodle folder lands byte-identical in data/."""
    from helpers.panda_routes import PANDA, page
    from helpers.testserver import Route

    u,r = panda
    scenario = PandaScenario(r,four=False)
    state = scenario.statuses[980011]
    state['section'][0]['cmlist'].append('9900077')
    state['cm'].append({'id':'9900077','name':'Tutorial 02 Materials','module':'folder',
                        'sectionid':state['section'][0]['id'],'uservisible':True})
    tree = (f'<div class="foldertree"><a href="{PANDA}/pluginfile.php/9600005/mod_folder/content/0/index.html'
            '?forcedownload=1">index.html</a></div>')
    r.server.routes[('GET',HOST,'/mod/folder/view.php')] = lambda request: r.html(page('folder',980011,9900077,tree))
    body = b'<!DOCTYPE html><html><head><title>Tutorial 02</title></head><body><p>Hallo</p></body></html>'
    r.server.routes[('GET',HOST,'/pluginfile.php/9600005/mod_folder/content/0/index.html')] = lambda request: Route(
        200, {'Content-Type':'text/html; charset=utf-8','ETag':'"t2"'}, body)
    result = PandaSource(now=NOW).sync(u)
    assert next(b for b in result if b.name=='panda:course:980011').status == AreaStatus.COMPLETE
    assert exit_code(result) == 0
    (file,) = (u.storage.root/'data').rglob('index.html')
    assert file.read_bytes() == body
    assert any(e.local_path == str(file.relative_to(u.storage.root)) for e in load(u.storage).files)
    assert not [z for z in net.log_lines() if z["level"] != "info"]


def test_only_teaching_course_skipped_is_exit_0_od16(panda, net, monkeypatch):
    """Plan ops-diagnostics OD16 (D54): a course with the teaching role alone gives exit 0."""
    u,r = panda
    scenario = PandaScenario(r)
    scenario.courses.pop(980090)
    fake_media(monkeypatch,net)
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result) == 0
    assert not [z for z in net.log_lines() if z.get('error')]


# RD24: requests per rule in the fixture runs equal the base before package readability (step 3, 0236262).
BASE_REQUESTS = {'P1': 4, 'P2': 4, 'P3': 2, 'P4': 4, 'P5': 30, 'P6': 6, 'P7': 18, 'P8': 2, 'P9': 2, 'P10': 2,
                 'P11': 22, 'P13': 8, 'V1': 6}


def _requests_per_rule(net):
    counts = {}
    for z in net.log_lines():
        if z.get('method') and z.get('rule'):
            counts[z['rule']] = counts.get(z['rule'], 0) + 1
    return counts


def test_requests_per_rule_unchanged(panda, net):
    u, r = panda
    scenario = PandaScenario(r, subtopics=True)
    scenario.graded.add(9900023)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 1
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 1
    assert _requests_per_rule(net) == BASE_REQUESTS


def test_events_md_beside_events_json(panda, net):
    """RD21: events.md has one row per event of events.json, in its order; activities by manifest name."""
    u, r = panda
    PandaScenario(r, four=False)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    course = folder(u, 'courses', 980011)
    events = json.loads((course/'events.json').read_text())['events']
    lines = (course/'events.md').read_text().splitlines()
    assert lines[:4] == ['# Termine – Beispielkurs', '', '| Wann | Was | Art | Aktivität |', '|---|---|---|---|']
    assert len(lines) == 4 + len(events) and events
    assert [l.split(' | ')[1] for l in lines[4:]] == [e['title'].replace('|', '\\|') for e in events]
    names = {int(k): a['name'] for k, a in load(u.storage).manifest['activities'].items()}
    assert [l.rsplit(' | ', 1)[1].removesuffix(' |') for l in lines[4:]] == [names.get(e.get('activity'), '') for e in events]
    text = (folder(u, 'activities', 9900023)/'instructions.md').read_text()
    assert '## Fristen\n\n- Geöffnet: Mo, 12.10.2026, 11:00' in text


def test_state_consistency_error_only_makes_its_course_incomplete(panda, net, monkeypatch):
    """Review round 5, N5: a ValueError from state or manifest checks in one course is that course's error."""
    from upb_sync.sources.panda import writing
    u, r = panda
    PandaScenario(r, four=False)
    original = writing.place

    def place(u, state, course, destinations, journal=None):
        if course.id == 980011:
            raise ValueError('manifest path twice')
        return original(u, state, course, destinations, journal)

    monkeypatch.setattr(writing, 'place', place)
    result = PandaSource(now=NOW).sync(u)
    assert next(b for b in result if b.name == 'panda:course:980011').error == ErrorCode.INTERNAL_ERROR
    assert next(b for b in result if b.name == 'panda:course:980013').status == AreaStatus.COMPLETE
    assert any(z.get('error') == 'internal_error' and z.get('ids') == [980011] for z in net.log_lines())


# Quiz reviews (plan quiz-submissions §4; QS3, QS4, QS6–QS9)

QUIZ = 9900003
REVIEW_HTML = None


def _review_html(cmid=QUIZ, status='Beendet'):
    from helpers.panda_routes import FIXTURES
    global REVIEW_HTML
    REVIEW_HTML = REVIEW_HTML or (FIXTURES/'html/quiz_review.html').read_text(encoding='utf-8')
    return REVIEW_HTML.replace('cmid-9900003', f'cmid-{cmid}').replace('<td class="cell">Beendet</td>',
                                                                      f'<td class="cell">{status}</td>')


def quiz_scenario(r, attempts, *, replies=None, second_quiz=None):
    """Scenario with attempt IDs in P11 and a review route; `replies`: attempt → Route or HTML."""
    from urllib.parse import parse_qs, urlsplit
    from helpers.testserver import Route

    scenario = PandaScenario(r, four=False)
    scenario.updates[QUIZ] = [{'name':'attempts','itemids':list(attempts)}]
    if second_quiz is not None:
        cmid, ids = second_quiz
        status = scenario.statuses[980011]
        status['section'][0]['cmlist'].append(str(cmid))
        status['cm'].append({'id':str(cmid),'name':'Zweiter Test','module':'quiz','sectionid':status['section'][0]['id'],
                             'uservisible':True})
        if ids is not None:
            scenario.updates[cmid] = [{'name':'attempts','itemids':list(ids)}]
    scenario.replies = replies if replies is not None else {}

    def review(request):
        query = parse_qs(urlsplit(request.path).query)
        attempt, cmid = int(query['attempt'][0]), int(query['cmid'][0])
        reply = scenario.replies.get(attempt, _review_html(cmid))
        return reply if isinstance(reply, Route) else r.html(reply)

    r.server.routes[('GET',HOST,'/mod/quiz/review.php')] = review
    return scenario


def review_requests(net):
    return [q for q in net.server.requests if q.path.startswith('/mod/quiz/')]


def reviews_of(u, cmid=QUIZ):
    return {k: v for k, v in load(u.storage).manifest['reviews'].items() if v['cmid'] == cmid}


def test_reviews_numbered_by_attempt_and_kept(panda, net):
    """QS7, QS8, QS9: three attempts → review-1..3.md; a second run loads every review again and writes only
    changed bytes; a missing attempt keeps its file and name; a new attempt takes the next free number."""
    u,r = panda
    scenario = quiz_scenario(r, [990011, 990012, 990013])
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    quiz = folder(u,'activities',QUIZ)
    assert sorted(p.name for p in quiz.glob('review-*.md')) == ['review-1.md','review-2.md','review-3.md']
    assert {k: (v['number'], v['course']) for k, v in reviews_of(u).items()} == {
        '990011': (1, 980011), '990012': (2, 980011), '990013': (3, 980011)}
    assert all(u.storage.root/v['path'] == quiz/f"review-{v['number']}.md" for v in reviews_of(u).values())
    assert [q.path for q in review_requests(net)] == [
        f'/mod/quiz/review.php?attempt={a}&cmid={QUIZ}&showall=1' for a in (990011, 990012, 990013)]
    assert (quiz/'review-1.md').read_text().startswith('# Aktivität 3 – Versuch 1\n')
    stamps = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in quiz.glob('review-*.md')}
    metric = [z for z in net.log_lines() if z.get('metric') == 'reviews_written']
    assert metric and metric[-1]['value'] == 3 and metric[-1]['ids'] == [980011]
    # second run after a new grade: one P12 per attempt again (D155); equal bytes stay untouched, changed content is
    # overwritten (D40)
    scenario.replies[990012] = _review_html(status='Beendet (neu bewertet)')
    scenario.graded.add(QUIZ)
    before = len(review_requests(net))
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net))) == 0
    assert len(review_requests(net)) == before + 3
    now = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in quiz.glob('review-*.md')}
    assert now['review-1.md'] == stamps['review-1.md'] and now['review-3.md'] == stamps['review-3.md']
    assert b'Beendet (neu bewertet)' in now['review-2.md'][0]
    # third run: attempt 1 is gone from P11, a new attempt 990014 appears → names stay, the new one is review-4.md
    scenario.updates[QUIZ] = [{'name':'attempts','itemids':[990012, 990013, 990014]}]
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net))) == 0
    assert (quiz/'review-1.md').read_bytes() == stamps['review-1.md'][0]
    assert {k: v['number'] for k, v in reviews_of(u).items()} == {'990011':1, '990012':2, '990013':3, '990014':4}
    assert [q.path for q in review_requests(net)[before + 3:]] == [
        f'/mod/quiz/review.php?attempt=990014&cmid={QUIZ}&showall=1']  # only the new attempt (D155)


def test_first_number_is_position_then_next_free(panda, net):
    """QS7: the number is the position among the run's attempt IDs; an open attempt gets none, later its position;
    a taken position gives the next free number."""
    from helpers.testserver import Route
    u,r = panda
    open_attempt = Route(status=303, header={'Location': 'https://panda.uni-paderborn.de/mod/quiz/attempt.php?attempt=990022'})
    scenario = quiz_scenario(r, [990021, 990022], replies={990022: open_attempt})
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    assert {k: v['number'] for k, v in reviews_of(u).items()} == {'990021': 1}
    (line,) = [z for z in net.log_lines() if z.get('step') == 'quiz_review' and z.get('comparison') == 'attempt_open']
    assert line['level'] == 'info' and line['ids'] == [QUIZ, 990022] and 'error' not in line
    scenario.replies.clear()
    scenario.updates[QUIZ] = [{'name':'attempts','itemids':[990020, 990021, 990022]}]  # an older ID appears
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net))) == 0
    assert {k: v['number'] for k, v in reviews_of(u).items()} == {'990021': 1, '990020': 2, '990022': 3}


@pytest.mark.parametrize('reply', ['attempt_open', 'review_not_allowed', 'redirect'])
def test_redirect_keeps_existing_review_byte_identical_exit_0(panda, net, reply):
    """QS3, QS9: after a redirect the existing review stays unchanged; exactly one request per attempt, no error."""
    from helpers.testserver import Route
    u,r = panda
    scenario = quiz_scenario(r, [990031])
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    review = folder(u,'activities',QUIZ)/'review-1.md'
    before = (review.read_bytes(), review.stat().st_mtime_ns)
    target = {'attempt_open': '/mod/quiz/attempt.php?attempt=990031&cmid=9900003',
              'review_not_allowed': '/mod/quiz/view.php?id=9900003', 'redirect': '/my/'}[reply]
    scenario.replies[990031] = Route(status=303, header={'Location': 'https://panda.uni-paderborn.de' + target})
    scenario.graded.add(QUIZ)  # a new grade: the review is fetched again (D155)
    entry = reviews_of(u)['990031']
    count = len(net.server.requests)
    result = PandaSource(now=NOW).sync(fresh_run(u,net))
    assert exit_code(result) == 0
    assert (review.read_bytes(), review.stat().st_mtime_ns) == before
    assert reviews_of(u)['990031'] == entry  # the entry stays as it was (D40)
    sent = [q.path.split('?')[0] for q in net.server.requests[count:]]
    assert sent.count('/mod/quiz/review.php') == 1
    assert not any(p in sent for p in ('/mod/quiz/attempt.php', '/mod/quiz/view.php', '/my/'))
    assert not any(target.split('?')[0] in str(z) for z in net.log_lines())
    # the change is still pending: the next run asks again (UD4)
    count = len(net.server.requests)
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net))) == 0
    assert [q.path.split('?')[0] for q in net.server.requests[count:]].count('/mod/quiz/review.php') == 1


@pytest.mark.parametrize('reply', ['no_features', 'status_500'])
def test_unknown_review_course_incomplete_reviews_stay(panda, net, reply):
    """QS6: an unknown reply is `review_unknown`, the course is incomplete (exit 1), existing reviews stay."""
    from helpers.testserver import Route
    from helpers.panda_routes import page
    u,r = panda
    scenario = quiz_scenario(r, [990041])
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    review = folder(u,'activities',QUIZ)/'review-1.md'
    before = (review.read_bytes(), review.stat().st_mtime_ns)
    scenario.replies[990041] = page('quiz', 980011, QUIZ, '<p>x</p>') if reply == 'no_features' else Route(status=500)
    scenario.graded.add(QUIZ)  # a new grade: the review is fetched again (D155)
    result = PandaSource(now=NOW).sync(fresh_run(u,net))
    assert exit_code(result) == 1
    assert next(b for b in result if b.name == 'panda:course:980011').error == ErrorCode.REVIEW_UNKNOWN
    assert (review.read_bytes(), review.stat().st_mtime_ns) == before
    assert reviews_of(u)['990041']['number'] == 1


def test_attempts_per_instance_warning_none_and_invalid(panda, net):
    """QS4: a warning skips only its quiz (`attempts_skipped`); a quiz missing from the reply has no attempts
    (`attempts_none`); both `info`, the course is complete. An invalid reply: no P12 in the course,
    `review_unknown`/`attempts_unknown`, course incomplete."""
    u,r = panda
    scenario = quiz_scenario(r, [990051], second_quiz=(9900006, [990052]))
    check = scenario.check_updates
    scenario.check_updates = None
    r.functions['core_course_check_updates'] = lambda a: {**check(a), 'warnings': [
        {'item': 'module', 'itemid': 9900006, 'warningcode': 'nonuservisible', 'message': 'x'}]}
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result) == 0
    assert set(reviews_of(u)) == {'990051'} and not reviews_of(u, 9900006)
    assert not any('cmid=9900006' in q.path for q in review_requests(net))
    lines = [z for z in net.log_lines() if z.get('step') == 'quiz_review']
    assert {(z['level'], z['comparison'], tuple(z['ids'])) for z in lines} == {('info', 'attempts_skipped', (9900006,))}
    # the quiz is missing from instances and warnings
    r.functions['core_course_check_updates'] = lambda a: {
        'instances': [i for i in check(a)['instances'] if i['id'] != 9900006], 'warnings': []}
    before = len(review_requests(net))
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net))) == 0
    assert not any('cmid=9900006' in q.path for q in review_requests(net)[before:])
    assert any(z.get('comparison') == 'attempts_none' and z['ids'] == [9900006] and z['level'] == 'info'
               for z in net.log_lines())
    # invalid reply: no P12 at all, course incomplete
    r.functions['core_course_check_updates'] = lambda a: {'instances': 'kaputt', 'warnings': []}
    before = len(review_requests(net))
    result = PandaSource(now=NOW).sync(fresh_run(u,net))
    assert exit_code(result) == 1
    assert next(b for b in result if b.name == 'panda:course:980011').error == ErrorCode.REVIEW_UNKNOWN
    assert review_requests(net)[before:] == []
    assert any(z.get('error') == 'review_unknown' and z.get('comparison') == 'attempts_unknown' for z in net.log_lines())
    assert set(reviews_of(u)) == {'990051'} and (folder(u,'activities',QUIZ)/'review-1.md').is_file()


def test_renamed_quiz_moves_its_reviews_without_extra_requests(panda, net):
    """QS7, UD8: renaming the quiz moves the folder with its reviews; the run sends the same requests as before
    without the P12 (nothing changed, D155), nothing is loaded again; the heading keeps the name of the last load."""
    u,r = panda
    scenario = quiz_scenario(r, [990061, 990062])
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    first = [q.path for q in net.server.requests]
    old = folder(u,'activities',QUIZ)
    body = {p.name: p.read_text().split('\n', 1)[1] for p in old.glob('review-*.md')}
    cm = next(c for c in scenario.statuses[980011]['cm'] if c['id'] == str(QUIZ))
    cm['name'] = 'Umbenannter Test'
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net))) == 0
    second = [q.path for q in net.server.requests[len(first):]]
    new = folder(u,'activities',QUIZ)
    assert new != old and not old.exists() and new.name.endswith('Umbenannter Test')
    assert {p.name: p.read_text().split('\n', 1)[1] for p in new.glob('review-*.md')} == body
    assert (new/'review-1.md').read_text().startswith('# Aktivität 3 – Versuch 1\n')
    assert all(v['path'].startswith(new.relative_to(u.storage.root).as_posix() + '/') for v in reviews_of(u).values())
    assert sorted(second) == sorted(q for q in first if not q.startswith(('/mod/quiz/', '/pluginfile.php/9600009/')))
    # UD8: review-<k>/ moves with the folder, its state entries follow, nothing is loaded again
    assert sorted(p.name for p in (new/'review-1').iterdir()) == ['skizze.png'] and not old.exists()
    state = load(u.storage)
    assert {f.local_path for f in state.files if '/review-' in f.local_path} == {
        (new/f'review-{n}'/'skizze.png').relative_to(u.storage.root).as_posix() for n in (1, 2)}


def test_secret_in_review_text_is_written_nowhere(panda, net):
    """QS14: a known secret in the visible text of a review stops the course before writing; it is in no file
    below data/, no log line and not in state/."""
    import secrets
    u,r = panda
    secret = secrets.token_hex(16)
    u.register.remember(secret)
    quiz_scenario(r, [990071], replies={990071: _review_html().replace('Geben Sie den Beispielwert ein.', secret)})
    result = PandaSource(now=NOW).sync(u)
    assert next(b for b in result if b.name == 'panda:course:980011').error == ErrorCode.SECRET_IN_OUTPUT
    assert not reviews_of(u)
    for path in u.storage.root.rglob('*'):
        if path.is_file():
            assert secret.encode() not in path.read_bytes(), path


# Own submission (plan quiz-submissions §5.1, D144; QS10)

ASSIGN = 9900023


def submitted_scenario(r):
    from helpers.panda_routes import FIXTURES
    scenario = PandaScenario(r, four=False)
    r.get('/mod/assign/view.php', (FIXTURES/'html/assign_submitted.html').read_text(encoding='utf-8'))
    return scenario


def test_online_text_and_own_files_in_my_submission(panda, net):
    """QS10: online-text.md holds the full online text with its heading; the six files and the embedded image
    land in my-submission/, the assignment attachment beside it, no comment anywhere."""
    u,r = panda
    submitted_scenario(r)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    activity = folder(u,'activities',ASSIGN)
    own = activity/'my-submission'
    text = (own/'online-text.md').read_text(encoding='utf-8')
    assert text.startswith('# Online-Text – Aktivität 2\n\n')
    assert 'nur die verborgene Vollfassung den ganzen Text enthält.' in text
    assert '[Beispielquelle](https://example.org/quelle)' in text
    assert '(https://panda.uni-paderborn.de/pluginfile.php/9600006/assignsubmission_onlinetext/submissions_onlinetext/990501/Skizze.png)' in text
    assert sorted(p.name for p in own.iterdir()) == sorted(
        [f'Loesung Teil {i}.pdf' for i in range(1, 7)] + ['Skizze.png', 'online-text.md'])
    assert (activity/'Aufgabenblatt 01.pdf').is_file()
    assert not any('Kommentar' in p.name or 'Kommentar' in (p.read_text(errors='ignore') if p.suffix == '.md' else '')
                   for p in u.storage.root.rglob('*') if p.is_file())
    assert not any('comment' in q.path or 'action=' in q.path for q in net.server.requests)


def test_without_submission_no_my_submission_folder(panda, net):
    """QS10: no submission → no my-submission/ and no online-text.md (the attachment of „Sheet 1“ stays beside)."""
    from helpers.panda_routes import FIXTURES
    u,r = panda
    PandaScenario(r, four=False)
    r.get('/mod/assign/view.php', (FIXTURES/'html/assign.html').read_text(encoding='utf-8'))
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    activity = folder(u,'activities',ASSIGN)
    assert not (activity/'my-submission').exists()
    assert (activity/'ExerciseSheet_01.docx').is_file()


def test_unknown_review_skips_only_its_quiz_and_the_course_is_written(panda, net):
    """Code review round 1, F3: an unknown review page skips the reviews of that quiz only; the course and the
    other quiz are written, the course is incomplete with `review_unknown`, the log names [cmid, attempt]."""
    from helpers.testserver import Route
    u,r = panda
    scenario = quiz_scenario(r, [990081, 990082], second_quiz=(9900006, [990083]))
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    first = folder(u,'activities',QUIZ)
    kept = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in first.glob('review-*.md')}
    scenario.replies[990081] = Route(status=500)
    scenario.replies[990083] = _review_html(9900006, status='Beendet (neu)')
    scenario.graded |= {QUIZ, 9900006}  # a new grade in both quizzes: their reviews are fetched again (D155)
    scenario.statuses[980011]['cm'][0]['name'] = 'Umbenannte Seite'  # proves that the course is written
    count = len(net.server.requests)
    result = PandaSource(now=NOW).sync(fresh_run(u,net))
    assert exit_code(result) == 1
    assert next(b for b in result if b.name == 'panda:course:980011').error == ErrorCode.REVIEW_UNKNOWN
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in first.glob('review-*.md')} == kept
    assert b'Beendet (neu)' in (folder(u,'activities',9900006)/'review-1.md').read_bytes()
    assert folder(u,'activities',9900001).name.endswith('Umbenannte Seite')
    sent = [q.path for q in net.server.requests[count:] if q.path.startswith('/mod/quiz/')]
    assert not any('attempt=990082' in q for q in sent)  # no further P12 for the skipped quiz
    line = next(z for z in net.log_lines() if z.get('error') == 'review_unknown' and z.get('step') == 'quiz_review')
    assert line['ids'] == [QUIZ, 990081] and line['level'] == 'error'


def test_attachment_saved_into_my_submission_by_an_old_build_goes(panda, net):
    """Code review round 1, F2: an attachment that a build before the D144 fix put into my-submission/ goes: the next
    run that reads the assignment page removes it from my-submission/ in data/."""
    from upb_sync_core.storage.state import FileEntry, save
    import hashlib
    u,r = panda
    submitted_scenario(r)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    state = load(u.storage)
    own = folder(u,'activities',ASSIGN)/'my-submission'
    stale = own/'Aufgabenblatt 01.pdf'
    stale.write_bytes(b'Anhang aus einem alten Lauf')
    state.files.append(FileEntry('/pluginfile.php/9600006/mod_assign/introattachment/0/Aufgabenblatt%2001.pdf', None,
                                 27, None, hashlib.sha256(stale.read_bytes()).hexdigest(),
                                 stale.relative_to(u.storage.root).as_posix()))
    save(u.storage, state)
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net))) == 0
    assert not stale.exists()
    assert (folder(u,'activities',ASSIGN)/'Aufgabenblatt 01.pdf').is_file()  # the attachment beside, as it belongs
    assert not any('introattachment' in f.source_path and '/my-submission/' in f.local_path for f in load(u.storage).files)
    assert any(z.get('step') == 'my_submission_cleanup' and z['count'] == 1 for z in net.log_lines())


def test_own_file_named_like_an_old_attachment_gets_its_clean_name(panda, net):
    """Code review round 2, F10: the cleanup of my-submission/ runs before the downloads, so an own file with the
    name of an old misattributed attachment gets its clean name in the same run."""
    from upb_sync_core.storage.state import FileEntry, save
    from helpers.panda_routes import FIXTURES
    import hashlib
    u,r = panda
    PandaScenario(r, four=False)
    r.get('/mod/assign/view.php', (FIXTURES/'html/assign.html').read_text(encoding='utf-8'))  # nothing submitted yet
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    state = load(u.storage)
    own = folder(u,'activities',ASSIGN)/'my-submission'
    own.mkdir()
    stale = own/'Loesung Teil 1.pdf'
    stale.write_bytes(b'Anhang aus einem alten Lauf')
    state.files.append(FileEntry('/pluginfile.php/9600006/mod_assign/introattachment/0/Loesung%20Teil%201.pdf', None,
                                 27, None, hashlib.sha256(stale.read_bytes()).hexdigest(),
                                 stale.relative_to(u.storage.root).as_posix()))
    save(u.storage, state)
    r.get('/mod/assign/view.php', (FIXTURES/'html/assign_submitted.html').read_text(encoding='utf-8'))
    net.server.route('GET', HOST, '/pluginfile.php/9600006/assignsubmission_file/submission_files/990501/'
                     'Loesung%20Teil%201.pdf', body=b'Teil 1')
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net))) == 0
    assert (own/'Loesung Teil 1.pdf').read_bytes() == b'Teil 1'
    assert not [p.name for p in own.iterdir() if p.name.startswith('Loesung Teil 1~')]


# Reload only after a change (plan user-decisions §4, D155; UD4)

class Clock:
    """Local clock of the run; the mock's Date header follows it, offset by `skew` (PANDA's clock minus the local)."""

    def __init__(self, net, t, skew=None):
        from datetime import timedelta
        self.t, self.skew = t, skew or timedelta(0)
        net.server.date = lambda: (self.t + self.skew).strftime('%a, %d %b %Y %H:%M:%S GMT')

    def __call__(self):
        return self.t


FINISHED = datetime(2026, 10, 19, 8, 42, tzinfo=UTC)  # „Abgeschlossen Montag, 19. Oktober 2026, 10:42“ of the fixture
CLOSE = datetime(2026, 11, 2, 22, 59, tzinfo=UTC)  # „Schließt: Montag, 2. November 2026, 23:59“


def run(u, net, clock, fresh=True):
    return exit_code(PandaSource(now=NOW, clock=clock).sync(fresh_run(u, net) if fresh else u))


def p12(net, since):
    return [q.path for q in net.server.requests[since:] if q.path.startswith('/mod/quiz/review.php')]


def unchanged_lines(net, since=0):
    return [tuple(z['ids']) for z in net.log_lines()[since:] if z.get('comparison') == 'review_unchanged']


def test_second_run_without_change_sends_no_p12(panda, net):
    from datetime import timedelta
    u, r = panda
    quiz_scenario(r, [990101, 990102], second_quiz=(9900006, [990103]))
    clock = Clock(net, FINISHED + timedelta(days=2))
    assert run(u, net, clock, fresh=False) == 0
    files = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in u.storage.root.rglob('review-*.md')}
    assert len(files) == 3
    entries = load(u.storage).manifest['reviews']
    assert {k: (v['phase'], v['finished'], v.get('close')) for k, v in entries.items()} == {
        k: ('later_while_open', '2026-10-19T08:42:00Z', None) for k in ('990101', '990102', '990103')}
    lines = len(net.log_lines())
    count = len(net.server.requests)
    clock.t += timedelta(days=1)
    assert run(u, net, clock) == 0
    assert p12(net, count) == []
    assert sorted(unchanged_lines(net, lines)) == [(QUIZ, 990101), (QUIZ, 990102), (9900006, 990103)]
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in u.storage.root.rglob('review-*.md')} == files
    metric = [z for z in net.log_lines()[lines:] if z.get('metric') in ('reviews_written', 'reviews_unchanged')]
    assert [(z['metric'], z['value']) for z in metric] == [('reviews_written', 0), ('reviews_unchanged', 3)]


def _two_quizzes(panda, net, clock_at, **kw):
    u, r = panda
    scenario = quiz_scenario(r, [990111], second_quiz=(9900006, [990112]), **kw)
    clock = Clock(net, clock_at)
    assert run(u, net, clock, fresh=False) == 0
    return u, scenario, clock


def test_new_attempt_loads_only_that_attempt(panda, net):
    from datetime import timedelta
    u, scenario, clock = _two_quizzes(panda, net, FINISHED + timedelta(days=1))
    scenario.updates[QUIZ] = [{'name': 'attempts', 'itemids': [990111, 990113]}]
    count = len(net.server.requests)
    assert run(u, net, clock) == 0
    assert p12(net, count) == [f'/mod/quiz/review.php?attempt=990113&cmid={QUIZ}&showall=1']
    assert reviews_of(u)['990113']['number'] == 2


def test_phase_change_after_close_loads_once(panda, net):
    """Clock over close + 120 s → one P12 per attempt of that quiz only; then unchanged again."""
    from datetime import timedelta
    u, r = panda
    scenario = quiz_scenario(r, [990121], second_quiz=(9900006, [990122]))
    scenario.activity_dates[QUIZ] = '<div><strong>Geschlossen:</strong> Montag, 2. November 2026, 23:59</div>'  # „Schließt“: see bugs.md
    clock = Clock(net, CLOSE - timedelta(days=1))
    assert run(u, net, clock, fresh=False) == 0
    assert reviews_of(u)['990121']['close'] == '2026-11-02T22:59:00Z'
    clock.t = CLOSE + timedelta(seconds=119)
    count = len(net.server.requests)
    assert run(u, net, clock) == 0
    assert p12(net, count) == []
    clock.t = CLOSE + timedelta(seconds=120)
    assert run(u, net, clock) == 0
    assert p12(net, count) == [f'/mod/quiz/review.php?attempt=990121&cmid={QUIZ}&showall=1']
    assert reviews_of(u)['990121']['phase'] == 'after_close'
    count = len(net.server.requests)
    clock.t += timedelta(days=3)
    assert run(u, net, clock) == 0
    assert p12(net, count) == []


def test_clock_skew_follows_the_date_header(panda, net):
    """F4: the local clock runs 10 min behind PANDA; the phase follows PANDA's Date."""
    from datetime import timedelta
    u, r = panda
    scenario = quiz_scenario(r, [990125])
    scenario.activity_dates[QUIZ] = '<div><strong>Geschlossen:</strong> Montag, 2. November 2026, 23:59</div>'  # „Schließt“: see bugs.md
    clock = Clock(net, CLOSE - timedelta(days=1), skew=timedelta(minutes=10))
    assert run(u, net, clock, fresh=False) == 0
    clock.t = CLOSE - timedelta(minutes=8)  # PANDA: close + 2 min
    count = len(net.server.requests)
    assert run(u, net, clock) == 0
    assert p12(net, count) == [f'/mod/quiz/review.php?attempt=990125&cmid={QUIZ}&showall=1']
    assert reviews_of(u)['990125']['phase'] == 'after_close'


def test_phase_change_after_the_first_minutes_loads_once(panda, net):
    """Clock over finished + 180 s → one P12; the review loaded directly after finishing is loaded again."""
    from datetime import timedelta
    u, r = panda
    quiz_scenario(r, [990131])
    clock = Clock(net, FINISHED + timedelta(seconds=60))
    assert run(u, net, clock, fresh=False) == 0
    assert reviews_of(u)['990131']['phase'] == 'immediately_after'
    clock.t = FINISHED + timedelta(seconds=179)
    count = len(net.server.requests)
    assert run(u, net, clock) == 0
    assert p12(net, count) == []
    clock.t = FINISHED + timedelta(seconds=180)
    assert run(u, net, clock) == 0
    assert len(p12(net, count)) == 1 and reviews_of(u)['990131']['phase'] == 'later_while_open'


@pytest.mark.parametrize('change,loads', [
    ('grade', 1), ('feedback', 1), ('row_new', 1), ('row_gone', 1), ('range', 1),
    ('rank', 0), ('weight', 0), ('contribution', 0), ('percentage', 0), ('letter', 0),
])
def test_grade_row_change(panda, net, change, loads):
    """UD4, F3: grade, range or feedback of the P13 row load the review again; rank, weight, contribution,
    percentage and letter do not; a row that appears or goes changes the digest."""
    from datetime import timedelta
    u, r = panda
    scenario = quiz_scenario(r, [990141], second_quiz=(9900006, [990142]))
    cells = {'range': '0–10', 'rank': '3/40', 'weight': '10 %', 'contributiontocoursetotal': '5 %',
             'percentage': '80 %', 'lettergrade': 'B'}
    scenario.grade_cells[QUIZ] = ''.join(f'<td class="column-{k}">{v}</td>' for k, v in cells.items())
    if change != 'row_new':
        scenario.graded |= {QUIZ, 9900006}
    clock = Clock(net, FINISHED + timedelta(days=1))
    assert run(u, net, clock, fresh=False) == 0
    column = {'rank': 'rank', 'weight': 'weight', 'contribution': 'contributiontocoursetotal',
              'percentage': 'percentage', 'letter': 'lettergrade', 'range': 'range'}
    if change == 'grade':
        scenario.grade_value = '9'
    elif change == 'feedback':
        scenario.feedback[QUIZ] = 'Neues Feedback'
    elif change == 'row_new':
        scenario.graded |= {QUIZ, 9900006}
        scenario.graded.discard(9900006)
    elif change == 'row_gone':
        scenario.graded.discard(QUIZ)
    else:
        cells[column[change]] = 'anders'
        scenario.grade_cells[QUIZ] = ''.join(f'<td class="column-{k}">{v}</td>' for k, v in cells.items())
    count = len(net.server.requests)
    clock.t += timedelta(hours=1)
    assert run(u, net, clock) == 0
    sent = p12(net, count)
    if change == 'grade':  # the grade value is the same for both quizzes in the mock
        assert sorted(sent) == sorted([f'/mod/quiz/review.php?attempt=990141&cmid={QUIZ}&showall=1',
                                       '/mod/quiz/review.php?attempt=990142&cmid=9900006&showall=1'])
    else:
        assert sent == [f'/mod/quiz/review.php?attempt=990141&cmid={QUIZ}&showall=1'] * loads


@pytest.mark.parametrize('local', ['deleted', 'changed', 'folder', 'old_entry'])
def test_local_review_file_or_old_entry_loads_once(panda, net, local):
    """Assumption iii and R3: a missing or changed review-<k>.md, or an entry from package 5 without the new fields,
    loads the review once; the next run is unchanged again."""
    from datetime import timedelta
    from upb_sync_core.storage.state import save
    u, r = panda
    quiz_scenario(r, [990151], second_quiz=(9900006, [990152]))
    clock = Clock(net, FINISHED + timedelta(days=1))
    assert run(u, net, clock, fresh=False) == 0
    review = folder(u, 'activities', QUIZ)/'review-1.md'
    original = review.read_bytes()
    if local == 'deleted':
        review.unlink()
    elif local == 'changed':
        review.write_bytes(original + b'Notiz')
    elif local == 'folder':
        review.unlink()
        review.mkdir()
    else:
        state = load(u.storage)
        for key in ('phase', 'finished', 'grade', 'sha256'):
            state.manifest['reviews']['990151'].pop(key, None)
        save(u.storage, state)
    count = len(net.server.requests)
    result = PandaSource(now=NOW, clock=clock).sync(fresh_run(u, net))
    assert p12(net, count) == [f'/mod/quiz/review.php?attempt=990151&cmid={QUIZ}&showall=1']
    if local == 'folder':  # a folder is never replaced: the course is incomplete, the next run asks again
        assert exit_code(result) == 1 and review.is_dir()
        return
    assert exit_code(result) == 0
    assert review.read_bytes() == original
    count = len(net.server.requests)
    assert run(u, net, clock) == 0
    assert p12(net, count) == []


def test_open_attempt_is_asked_every_run(panda, net):
    """Assumption iv: an attempt without a loaded review (open, not released) is asked every run; the redirect
    writes no entry."""
    from datetime import timedelta
    from helpers.testserver import Route
    u, r = panda
    open_attempt = Route(status=303, header={'Location': 'https://panda.uni-paderborn.de/mod/quiz/attempt.php?attempt=990161'})
    quiz_scenario(r, [990161], replies={990161: open_attempt})
    clock = Clock(net, FINISHED + timedelta(days=1))
    for fresh in (False, True, True):
        count = len(net.server.requests)
        assert run(u, net, clock, fresh=fresh) == 0
        assert len(p12(net, count)) == 1
    assert not reviews_of(u)


# Files of a review in review-<k>/ (plan user-decisions §5.2, D156; UD6, UD15)

MEDIA_FILES = {
    '/pluginfile.php/9600009/mod_quiz/feedback/77/Gesamtfeedback.pdf': b'%PDF gesamt',
    '/pluginfile.php/9600009/question/questiontext/990100/1/990301/skizze.png': b'PNG eins',
    '/pluginfile.php/9600009/question/answerfeedback/990100/2/990402/Loesung%20Teil%201.pdf': b'%PDF loesung',
    '/pluginfile.php/9600009/question/questiontext/990100/3/990303/skizze.png': b'PNG zwei',
}


def media_scenario(r, net, attempts=(990201,), files=None):
    from helpers.panda_routes import FIXTURES
    html = (FIXTURES/'html/quiz_review_media.html').read_text(encoding='utf-8')
    scenario = quiz_scenario(r, list(attempts), replies={a: html for a in attempts})
    for path, body in (files or MEDIA_FILES).items():
        net.server.route('GET', HOST, path, body=body, header={'Content-Type': 'application/octet-stream'})
    return scenario


def test_review_files_land_in_review_folder_with_relative_links(panda, net):
    from datetime import timedelta
    u, r = panda
    media_scenario(r, net)
    assert run(u, net, Clock(net, FINISHED + timedelta(days=1)), fresh=False) == 0
    quiz = folder(u, 'activities', QUIZ)
    files = {p.name: p.read_bytes() for p in (quiz/'review-1').iterdir()}
    twin = next(n for n in files if n.startswith('skizze~'))
    assert files == {'Gesamtfeedback.pdf': b'%PDF gesamt', 'skizze.png': b'PNG eins',
                     'Loesung Teil 1.pdf': b'%PDF loesung', twin: b'PNG zwei'}
    text = (quiz/'review-1.md').read_text()
    for link in ('review-1/Gesamtfeedback.pdf', 'review-1/skizze.png', 'review-1/Loesung%20Teil%201.pdf',
                 f'review-1/{twin}'):
        assert f']({link})' in text, link
    assert '](https://panda.uni-paderborn.de/pluginfile.php/9600001/mod_resource/content/0/folie.png)' in text
    assert '](https://panda.uni-paderborn.de/pluginfile.php/9600009/question/questiontext/990999/3/990303/fremd.png)' in text
    assert '](https://panda.uni-paderborn.de/pluginfile.php/9600009/qtype_ddimageortext/bgimage/990303/ziel.png)' in text
    assert '[Video](https://www.youtube.com/embed/QrStUvWxYz1)' in text
    sent = [q.path for q in net.server.requests if q.path.startswith('/pluginfile.php')]
    assert sorted(p.split('?')[0] for p in sent) == sorted(MEDIA_FILES)
    assert not any(q.host.endswith('youtube.com') or q.host.startswith('videos.') for q in net.server.requests)
    state = load(u.storage)
    assert {f.local_path.rpartition('/')[2] for f in state.files if '/review-1/' in f.local_path} == set(files)
    assert not any(z.get('error') for z in net.log_lines())


def test_failed_review_file_stays_a_canonical_link_and_the_course_is_incomplete(panda, net):
    from datetime import timedelta
    u, r = panda
    files = dict(MEDIA_FILES)
    media_scenario(r, net, files=files)
    net.server.route('GET', HOST, '/pluginfile.php/9600009/question/questiontext/990100/1/990301/skizze.png', status=500)
    result = PandaSource(now=NOW, clock=Clock(net, FINISHED + timedelta(days=1))).sync(u)
    assert exit_code(result) == 1
    assert next(b for b in result if b.name == 'panda:course:980011').status == AreaStatus.INCOMPLETE
    quiz = folder(u, 'activities', QUIZ)
    text = (quiz/'review-1.md').read_text()
    assert '](https://panda.uni-paderborn.de/pluginfile.php/9600009/question/questiontext/990100/1/990301/skizze.png)' in text
    assert '](review-1/Gesamtfeedback.pdf)' in text
    assert b'PNG eins' not in {p.read_bytes() for p in (quiz/'review-1').iterdir()}


@pytest.mark.parametrize('place', ['file_name', 'query', 'content', 'grade_row'])
def test_secret_in_review_files_or_grade_row_is_written_nowhere(panda, net, place):
    """UD15: a synthetic secret in the name, the query or the content of a review file, or in the P13 row, is in no
    output (data/, logs, state/); a file with a secret is not kept."""
    from datetime import timedelta
    import secrets
    from helpers.panda_routes import FIXTURES
    u, r = panda
    secret = secrets.token_hex(16)
    u.register.remember(secret)
    html = (FIXTURES/'html/quiz_review_media.html').read_text(encoding='utf-8')
    files = dict(MEDIA_FILES)
    scenario = media_scenario(r, net, files=files)
    overall = '/pluginfile.php/9600009/mod_quiz/feedback/77/Gesamtfeedback.pdf'
    if place == 'file_name':
        scenario.replies[990201] = html.replace('Gesamtfeedback.pdf', f'{secret}.pdf')
        net.server.route('GET', HOST, overall.replace('Gesamtfeedback', secret), body=b'x')
    elif place == 'query':
        scenario.replies[990201] = html.replace('Gesamtfeedback.pdf', f'Gesamtfeedback.pdf?forcedownload=1&amp;t={secret}')
    elif place == 'content':
        net.server.route('GET', HOST, overall, body=b'Inhalt ' + secret.encode(),
                         header={'Content-Type': 'application/octet-stream'})
    else:
        scenario.graded.add(QUIZ)
        scenario.feedback[QUIZ] = f'Feedback {secret}'
    PandaSource(now=NOW, clock=Clock(net, FINISHED + timedelta(days=1))).sync(u)
    for path in u.storage.root.rglob('*'):
        if path.is_file():
            assert secret.encode() not in path.read_bytes(), path
            assert secret not in path.name
    assert not any(secret in str(z) for z in net.log_lines())
    if place in ('file_name', 'content'):
        assert not any(p.name in (f'{secret}.pdf', 'Gesamtfeedback.pdf')
                       for p in (folder(u, 'activities', QUIZ)/'review-1').iterdir())
    if place == 'query':
        assert not any('t=' in q.path for q in net.server.requests if q.path.startswith('/pluginfile.php'))


@pytest.mark.parametrize('local', ['deleted', 'changed'])
def test_review_file_deleted_or_changed_loads_once(panda, net, local):
    """UD4, assumption iii: a file with a state entry in review-<k>/ that is missing or changed loads the review once;
    the file comes back, the next run is unchanged."""
    from datetime import timedelta
    u, r = panda
    media_scenario(r, net)
    clock = Clock(net, FINISHED + timedelta(days=1))
    assert run(u, net, clock, fresh=False) == 0
    image = folder(u, 'activities', QUIZ)/'review-1'/'skizze.png'
    if local == 'deleted':
        image.unlink()
    else:
        image.write_bytes(b'vom Nutzer')
    count = len(net.server.requests)
    assert run(u, net, clock) == 0
    assert p12(net, count) == [f'/mod/quiz/review.php?attempt=990201&cmid={QUIZ}&showall=1']
    assert image.read_bytes() == b'PNG eins'
    count = len(net.server.requests)
    assert run(u, net, clock) == 0
    assert p12(net, count) == []


def test_full_run_never_touches_a_leftover_submissions_folder_ud9(panda, net, monkeypatch):
    """UD9 (D154): a leftover submissions/ with files, a read-only folder and a symlink stays byte-identical with its
    mtimes through a full run with an own submission; no storage call names a path there; my-submission/ as before."""
    import inspect
    from upb_sync_core.storage.storage import Storage
    u, r = panda
    submitted_scenario(r)
    old = u.storage.root/'submissions'/'WS2026-27'/'Kurs'/'Aufgabe'
    old.mkdir(parents=True)
    (old/'Loesung Teil 1.pdf').write_bytes(b'alte Kopie')
    (old.parent/'gesperrt').mkdir()
    (old/'link').symlink_to(u.storage.root/'data')
    (old.parent/'gesperrt').chmod(0o555)
    picture = lambda: {p: (p.lstat().st_mtime_ns, None if p.is_dir() or p.is_symlink() else p.read_bytes())
                       for p in (u.storage.root/'submissions').rglob('*')}
    before = picture()
    touched = []
    for name, function in inspect.getmembers(Storage, inspect.isfunction):
        def spy(self, *args, _function=function, **kwargs):
            touched.extend(a for a in args if isinstance(a, os.PathLike) and 'submissions' in os.fspath(a))
            return _function(self, *args, **kwargs)
        monkeypatch.setattr(Storage, name, spy)
    try:
        assert exit_code(PandaSource(now=NOW).sync(u)) == 0
        assert picture() == before and touched == []
        own = folder(u, 'activities', ASSIGN)/'my-submission'
        assert (own/'online-text.md').is_file() and (own/'Skizze.png').is_file()
        assert not any(z.get('metric') == 'submission_copies' for z in net.log_lines())
    finally:
        (old.parent/'gesperrt').chmod(0o755)


# Own submission without special protection (plan user-decisions §3.3, D154; UD11)

def test_online_text_goes_when_the_read_page_shows_none_ud11(panda, net):
    from helpers.panda_routes import FIXTURES
    u, r = panda
    submitted_scenario(r)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    text = folder(u, 'activities', ASSIGN)/'my-submission'/'online-text.md'
    assert text.is_file()
    r.get('/mod/assign/view.php', (FIXTURES/'html/assign.html').read_text(encoding='utf-8'))  # read, no online text
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0
    assert not text.exists()


def test_online_text_stays_while_the_page_is_not_read_ud11(panda, net):
    """A1 gate: after the grade the page is not read; online-text.md stays as it is."""
    u, r = panda
    scenario = submitted_scenario(r)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    text = folder(u, 'activities', ASSIGN)/'my-submission'/'online-text.md'
    before = (text.read_bytes(), text.stat().st_mtime_ns)
    scenario.graded.add(ASSIGN)  # graded: A1 is not met, P5 assign is not fetched
    count = len(net.server.requests)
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0
    assert not any(q.path.startswith('/mod/assign/') for q in net.server.requests[count:])
    assert (text.read_bytes(), text.stat().st_mtime_ns) == before


def test_online_text_removal_error_then_next_run_removes_it_ud11(panda, net, monkeypatch):
    from helpers.panda_routes import FIXTURES
    from upb_sync_core.storage.storage import Storage
    u, r = panda
    submitted_scenario(r)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    text = folder(u, 'activities', ASSIGN)/'my-submission'/'online-text.md'
    r.get('/mod/assign/view.php', (FIXTURES/'html/assign.html').read_text(encoding='utf-8'))
    delete = Storage.delete

    def failing(self, path):
        if path.name == 'online-text.md':
            raise PermissionError(13, 'denied')
        return delete(self, path)

    with monkeypatch.context() as m:
        m.setattr(Storage, 'delete', failing)
        assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 1
    assert text.is_file()
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0
    assert not text.exists()


def test_reload_without_close_keeps_after_close_and_the_close_ud_r2(panda, net):
    """Code review round 1, UD-R2 (Codex repro): after close the review is stored `after_close`; a later reload (new
    grade) in a run whose course page shows no close keeps `after_close` and the close; the next run with the close
    again sends no P12."""
    from datetime import timedelta
    u, r = panda
    scenario = quiz_scenario(r, [990171])
    dates = '<div><strong>Geschlossen:</strong> Montag, 2. November 2026, 23:59</div>'  # „Schließt“: see bugs.md
    scenario.activity_dates[QUIZ] = dates
    clock = Clock(net, CLOSE + timedelta(days=1))
    assert run(u, net, clock, fresh=False) == 0
    assert (reviews_of(u)['990171']['phase'], reviews_of(u)['990171']['close']) == ('after_close', '2026-11-02T22:59:00Z')
    scenario.activity_dates[QUIZ] = ''
    for events in (u.storage.root/'state/events/course-980011.json', folder(u, 'courses', 980011)/'events.json'):
        events.unlink()  # no close from the stored events either: this run knows none
    scenario.graded.add(QUIZ)
    count = len(net.server.requests)
    assert run(u, net, clock) == 0
    assert len(p12(net, count)) == 1
    entry = reviews_of(u)['990171']
    assert (entry['phase'], entry['close']) == ('after_close', '2026-11-02T22:59:00Z')
    scenario.activity_dates[QUIZ] = dates
    count = len(net.server.requests)
    assert run(u, net, clock) == 0
    assert p12(net, count) == []


# OC5, OC6 (plan operator-config §3.2–§3.4; D170–D172, D214): semester window and extra courses in the run.

TIMELINE = 'core_course_get_enrolled_courses_by_timeline_classification'
SUMMER = int(datetime(2026, 5, 4, tzinfo=UTC).timestamp())  # SS2026, before the window of NOW (WS2026-27)


def window_scenario(r, *, old=(980020,), running=(980011,)):
    """980011 (WS2026-27, inprogress), 980013 (unassigned) and old courses of SS2026 that are not in progress."""
    s = PandaScenario(r, four=False)
    for kid in old:
        sid, cmid = 9700010 + kid, 9800000 + kid % 1000
        s.courses[kid] = {'id': kid, 'shortname': f'Alt{kid}', 'fullname': f'Alter Kurs {kid}', 'startdate': SUMMER}
        s.statuses[kid] = {'course': {'id': str(kid), 'editmode': False, 'sectionlist': [str(sid)]},
                           'section': [{'id': str(sid), 'title': 'Abschnitt', 'visible': True, 'cmlist': [str(cmid)]}],
                           'cm': [{'id': str(cmid), 'name': 'Aktivität 1', 'module': 'page', 'sectionid': str(sid),
                                   'uservisible': True}]}
    r.functions[TIMELINE] = lambda a: {'courses': [c for k, c in s.courses.items()
                                                   if a['classification'] != 'inprogress' or k in running]
                                       if a['offset'] == 0 else [], 'nextoffset': 50}
    return s


def course_requests(server, kid):
    from urllib.parse import parse_qs, urlsplit
    cmids = {9800000 + kid % 1000}
    pages = [a for a in server.requests if not a.path.startswith('/lib/ajax/') and (
        parse_qs(urlsplit(a.path).query).get('id') in ([str(kid)], *([str(c)] for c in cmids)))]
    ajax = [a for a in ajax_calls(server) if a['args'].get('courseid') == kid]
    return pages + ajax


def skipped_lines(net, comparison='outside_window'):
    return [z for z in net.log_lines() if z.get('step') == 'course_skipped' and z.get('comparison') == comparison]


def test_course_outside_the_window_is_not_requested_oc5(panda, net):
    u, r = panda
    window_scenario(r, old=(980020, 980021))
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result) == 0
    assert course_requests(net.server, 980020) == [] and course_requests(net.server, 980021) == []
    assert course_requests(net.server, 980011) and course_requests(net.server, 980013)  # inprogress, unassigned
    lines = skipped_lines(net)
    assert [(z['level'], z['source'], z['ids']) for z in lines] == [('info', 'panda', [980020]),
                                                                     ('info', 'panda', [980021])]
    assert all('error' not in z for z in lines)
    assert not any(b.name.endswith((':980020', ':980021')) for b in result)
    state = load(u.storage)
    assert not {'980020', '980021'} & set(state.courses) and not {'980020', '980021'} & set(state.manifest['courses'])


def test_extra_course_of_an_old_semester_is_requested_under_its_semester_oc5(panda, net):
    u, r = panda
    window_scenario(r)
    result = PandaSource(now=NOW, extra=frozenset({980020})).sync(u)
    assert exit_code(result) == 0
    assert course_requests(net.server, 980020) and not skipped_lines(net)
    assert load(u.storage).manifest['courses']['980020']['path'].startswith('data/SS2026/')
    assert next(b for b in result if b.name == 'panda:course:980020').status == AreaStatus.COMPLETE


def test_wider_window_requests_the_older_semester_oc5(panda, net):
    u, r = panda
    window_scenario(r)
    assert exit_code(PandaSource(now=NOW, semesters=2).sync(u)) == 0
    assert course_requests(net.server, 980020) and not skipped_lines(net)


def test_unknown_extra_course_only_warns_oc5(panda, net):
    u, r = panda
    window_scenario(r)
    with_unknown = PandaSource(now=NOW, extra=frozenset({980099, 980020})).sync(u)
    assert exit_code(with_unknown) == 0
    (z,) = [z for z in net.log_lines() if z.get('step') == 'extra_course']
    assert (z['level'], z['source'], z['error'], z['ids']) == ('warning', 'panda', 'course_unknown', [980099])
    assert not any('980099' in b.name for b in with_unknown)


def test_incomplete_course_list_names_no_unknown_extra_course_oc5(panda, net):
    u, r = panda
    window_scenario(r)
    complete = r.functions[TIMELINE]
    r.functions[TIMELINE] = lambda a: {'courses': None} if a['classification'] == 'inprogress' else complete(a)
    PandaSource(now=NOW, extra=frozenset({980099})).sync(u)
    assert not any(z.get('step') == 'extra_course' for z in net.log_lines())


def test_pilot_requests_a_course_outside_the_window_but_no_extra_course_oc5(panda, net):
    u, r = panda
    window_scenario(r, old=(980020, 980021))
    assert exit_code(PandaSource(course=980020, now=NOW, extra=frozenset({980021})).sync(u)) == 0
    assert course_requests(net.server, 980020) and course_requests(net.server, 980021) == []
    assert not skipped_lines(net) and not any(z.get('step') == 'extra_course' for z in net.log_lines())


def test_extra_course_with_teaching_role_is_skipped_as_before_oc5(panda, net):
    u, r = panda
    s = window_scenario(r)
    s.roles[980020] = 'teaching'
    assert exit_code(PandaSource(now=NOW, extra=frozenset({980020})).sync(u)) == 0
    assert [z['ids'] for z in skipped_lines(net, 'role_teaching')] == [[980020]] and not skipped_lines(net)


def test_course_falling_out_of_the_window_keeps_everything_oc6(panda, net):
    u, r = panda
    window_scenario(r)
    assert exit_code(PandaSource(now=NOW, semesters=2).sync(u)) == 0
    root = u.storage.root
    state = load(u.storage)
    course_folder = root / state.manifest['courses']['980020']['path']
    kept = [p for p in course_folder.rglob('*')] + [course_folder, root / 'state/events/course-980020.json']
    assert (root / 'state/events/course-980020.json').is_file() and (course_folder / 'events.json').is_file()
    before = {p: (p.read_bytes() if p.is_file() else None, p.stat().st_mtime_ns) for p in kept}
    entries = (state.courses['980020'], state.manifest['courses']['980020'],
               {k: v for k, v in state.manifest['sections'].items() if v['path'].startswith(str(course_folder.relative_to(root)))})
    route = r.server.routes[('GET', HOST, '/calendar/export_execute.php')]
    route.body = route.body.replace(b'END:VCALENDAR', (
        'BEGIN:VEVENT\r\nUID:93009993@panda.uni-paderborn.de\r\nSUMMARY:Fensterfremd\r\nCATEGORIES:Alt980020\r\n'
        'DTSTART:20261108T100000Z\r\nDTEND:20261108T110000Z\r\nEND:VEVENT\r\n').encode() + b'END:VCALENDAR')
    start = len(net.server.requests)
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0
    assert course_requests(type('S', (), {'requests': net.server.requests[start:]})(), 980020) == []
    assert before == {p: (p.read_bytes() if p.is_file() else None, p.stat().st_mtime_ns) for p in kept}
    assert set(course_folder.rglob('*')) == set(kept) - {course_folder, root / 'state/events/course-980020.json'}
    state = load(u.storage)
    assert (state.courses['980020'], state.manifest['courses']['980020'],
            {k: v for k, v in state.manifest['sections'].items() if v['path'].startswith(str(course_folder.relative_to(root)))}) == entries
    written = [p for p in (*root.joinpath('data').rglob('*'), *root.joinpath('state').rglob('*')) if p.is_file()]
    assert not any(b'Fensterfremd' in p.read_bytes() for p in written)


def test_numbering_switch_moves_without_download_oc10(panda, net):
    """OC10 (plan operator-config §5): run 1 with prefix, run 2 all numbered → renamed, no download, same bytes."""
    import hashlib
    from helpers.media_course import MediaCourse, source
    from helpers.panda_routes import PANDA
    course = MediaCourse(panda, net)
    for n in (1, 2):
        course.serve(source(f'folie{n}.pdf', n), f'%PDF Folie {n}'.encode())
        course.pages[9900200 + n] = f'<a href="{PANDA}{source(f"folie{n}.pdf", n)}">Folie</a>'
    course.set([(9700201, 'General', []), (9700202, 'Teil', [(9900201, '01 A', 'page'), (9900202, 'Zwei', 'page')])])
    assert exit_code(course.run()) == 0
    root = u_root = course.u.storage.root
    state = load(course.u.storage)
    first = state.manifest['activities']['9900202']['path']
    assert first.endswith('/02 Teil/02 Zwei') and len(course.file_requests()) == 2
    digests = {f.local_path.rsplit('/', 1)[1]: f.sha256 for f in state.files}
    before = course.identities()
    start = len(net.server.requests)
    course.set([(9700201, 'General', []), (9700202, 'Teil', [(9900201, '01 A', 'page'), (9900202, '05 Zwei', 'page')])])
    assert exit_code(course.run()) == 0
    after = course.identities()  # moved, not loaded again: same inodes, mtimes and bytes
    assert {i: (m, b) for i, (_, m, b) in after.items()} == {i: (m, b) for i, (_, m, b) in before.items()}
    assert len(course.file_requests(start)) == 2  # the revalidation of both files only
    state = load(course.u.storage)
    assert state.manifest['activities']['9900202']['path'].endswith('/02 Teil/05 Zwei')
    assert state.manifest['activities']['9900201']['path'].endswith('/02 Teil/01 A')
    assert first.endswith('/02 Zwei')
    for f in state.files:
        assert hashlib.sha256((u_root / f.local_path).read_bytes()).hexdigest() == f.sha256 == digests[f.local_path.rsplit('/', 1)[1]]
        assert f.local_path.startswith(state.manifest['activities'][str(9900200 + int(f.local_path[-5]))]['path'])
    assert not (root / first).exists()


# OC17–OC19 (plan operator-config §5a; D217): single-file activities in whole runs with real downloads.

def _single(panda, net, *, text=True):
    """Course 980013: section `Teil` with the resource 9900301 `Lecture 1` → `lecture1.pdf`; optional course text."""
    from helpers.media_course import MediaCourse, source
    course = MediaCourse(panda, net)
    course.serve(source('lecture1.pdf'), b'%PDF Vorlesung 1' * 50)
    course.redirects[9900301] = source('lecture1.pdf')
    if text:
        course.texts[9900301] = '<p>Bitte vor der Vorlesung lesen.</p>'
    course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900301, 'Lecture 1', 'resource')])])
    return course


def _activity(course, cmid=9900301):
    return load(course.u.storage).manifest['activities'][str(cmid)]


def test_folder_then_flat_then_folder_without_download_oc19(panda, net):
    from helpers.media_course import source
    course = _single(panda, net)
    root = course.u.storage.root
    assert exit_code(course.run()) == 0
    folder = _activity(course)['path']
    assert folder.endswith('/02 Teil/01 Lecture 1') and 'file' not in _activity(course)
    assert (root / folder / 'lecture1.pdf').is_file() and (root / folder / 'instructions.md').is_file()
    before = course.identities()
    del course.texts[9900301]  # run 2: no course text → a single file
    assert exit_code(course.run()) == 0
    entry = _activity(course)
    assert entry['path'].endswith('/02 Teil/01 Lecture 1.pdf') and entry['file'] is True
    assert not (root / folder).exists()
    assert {i: (b,) for i, (_, _, b) in course.identities().items()} == {i: (b,) for i, (_, _, b) in before.items()}
    state = load(course.u.storage)
    assert [f.local_path for f in state.files] == [entry['path']]
    assert not list(root.rglob('.tmp-*'))
    # run 3: a second file in the course text → a folder again; the first file without download under its name
    course.serve(source('zusatz.pdf', 2), b'%PDF Zusatz')
    course.texts[9900301] = f'<p>Dazu <a href="https://panda.uni-paderborn.de{source("zusatz.pdf", 2)}">Zusatz</a></p>'
    flat_inode = (root / entry['path']).stat().st_ino
    assert exit_code(course.run()) == 0
    entry = _activity(course)
    assert entry['path'] == folder and 'file' not in entry
    assert (root / folder / 'lecture1.pdf').stat().st_ino == flat_inode
    assert (root / folder / 'zusatz.pdf').is_file() and not list(root.rglob('*.tmp-*'))


def test_flat_resource_has_no_instructions_and_a_deleted_file_comes_back_oc19(panda, net):
    course = _single(panda, net, text=False)
    root = course.u.storage.root
    assert exit_code(course.run()) == 0
    entry = _activity(course)
    flat = root / entry['path']
    assert entry['file'] is True and flat.read_bytes() == b'%PDF Vorlesung 1' * 50
    assert not list(flat.parent.glob('*/instructions.md')) and not (flat.parent / 'instructions.md').exists()
    flat.unlink()
    assert exit_code(course.run()) == 0
    assert flat.read_bytes() == b'%PDF Vorlesung 1' * 50 and _activity(course)['path'] == entry['path']


def test_deferred_while_the_old_folder_holds_more_oc17(panda, net):
    course = _single(panda, net)
    root = course.u.storage.root
    assert exit_code(course.run()) == 0
    folder = root / _activity(course)['path']
    (folder / 'notizen.txt').write_text('eigen')
    del course.texts[9900301]
    for extra in ('file', 'subfolder', 'temp'):
        if extra == 'subfolder':
            (folder / 'notizen.txt').unlink()
            (folder / 'unter').mkdir()
        if extra == 'temp':
            (folder / 'unter').rmdir()
            (folder / '.tmp-1234abcd').write_text('rest')
        start = len(net.log_lines())
        assert exit_code(course.run()) == 0
        assert 'file' not in _activity(course) and (folder / 'lecture1.pdf').is_file()
        (line,) = [z for z in net.log_lines()[start:] if z.get('step') == 'flatten_deferred']
        assert (line['level'], line['ids']) == ('info', [980013, 9900301])
    assert (folder / '.tmp-1234abcd').read_text() == 'rest'


def test_event_of_this_run_keeps_it_flat_until_the_next_run_oc17(panda, net):
    """D217 (3): an event that only this run brings keeps the activity flat without instructions; the next run
    reads it from the inventory and unfolds."""
    course = _single(panda, net, text=False)
    root = course.u.storage.root
    assert exit_code(course.run()) == 0
    flat = _activity(course)['path']
    course.dates[9900301] = '<div><strong>Fällig:</strong> Montag, 9. November 2026, 11:00</div>'
    assert exit_code(course.run()) == 0
    assert _activity(course) == {**_activity(course), 'path': flat, 'file': True}
    assert not list((root / flat).parent.rglob('instructions.md'))
    inventory = json.loads((root / 'state/events/course-980013.json').read_text())
    assert any(e.get('activity') == 9900301 for e in inventory['events'])
    assert exit_code(course.run()) == 0
    entry = _activity(course)
    assert 'file' not in entry and (root / entry['path'] / 'lecture1.pdf').is_file()
    assert '## Fristen' in (root / entry['path'] / 'instructions.md').read_text()


def _video(panda, net, clips, *, text=False, name='lecture.bin'):
    from helpers.media_course import MediaCourse, source
    course = MediaCourse(panda, net)
    course.serve(source(name), clips['aac'].read_bytes(), content_type='video/mp4')
    course.redirects[9900301] = source(name)
    if text:
        course.texts[9900301] = '<p>Aufzeichnung</p>'
    course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900301, 'Lecture', 'resource')])])
    return course


def _ok(result):
    """Every area complete but the encoding report: open jobs wait for the encoding service (exit 1 without it)."""
    assert all(a.status == AreaStatus.COMPLETE for a in result if a.name != 'panda:encoding'), result


def _targets(course):
    state = load(course.u.storage)
    jobs = [t for j in state.encoding_jobs.values()
            for t in [state.parts[j['inputs'][0]]['target'], *(c['target'] for c in j['copies'])]]
    return ([f.local_path for f in state.files], [p['target'] for p in state.parts.values() if p.get('target')], jobs)


def test_content_detected_video_binds_the_mp4_path_oc18(panda, net, clips):
    """OCAS-R2: the manifest path, the job target and the later file are one `01 Lecture.mp4`."""
    from helpers.encoding_service import encode_jobs
    course = _video(panda, net, clips)
    root = course.u.storage.root
    _ok(course.run())
    entry = _activity(course)
    assert entry['path'].endswith('/02 Teil/01 Lecture.mp4') and entry['file'] is True
    files, parts, copies = _targets(course)
    assert copies == [entry['path']] and not any(p.endswith('.bin') for p in files + parts + copies)
    encode_jobs(course.u.storage)
    assert (root / entry['path']).is_file()
    before = course.identities()
    _ok(course.run())  # no download, no move
    assert course.identities() == before and _activity(course)['path'] == entry['path']
    course.texts[9900301] = '<p>Aufzeichnung</p>'  # unfold: found through the bound path, moved without download
    _ok(course.run())
    folder = _activity(course)['path']
    assert 'file' not in _activity(course) and (root / folder / 'lecture.mp4').is_file()
    assert {i for i in course.identities()} == set(before)


def test_collision_with_an_existing_mp4_is_bound_and_renamed_once_oc18(panda, net, clips):
    from helpers.media_course import source
    course = _video(panda, net, clips)
    root = course.u.storage.root
    # the section text names another file `01 Lecture.mp4` (P4), so the detected video collides
    course.serve(source('01%20Lecture.mp4', 7), b'other')
    status = course.scenario.statuses[980013]
    original_course = course._course

    def with_section_text(request):
        reply = original_course(request)
        reply.body = reply.body.replace(b'<div class="summary">Abschnittstext</div>', (
            f'<div class="summary"><a href="https://panda.uni-paderborn.de{source("01%20Lecture.mp4", 7)}">x</a></div>'
        ).encode(), 2)
        return reply
    course._course = with_section_text
    del status
    _ok(course.run())
    entry = _activity(course)
    name = entry['path'].rsplit('/', 1)[1]
    assert entry['file'] is True and name.startswith('01 Lecture~') and name.endswith('.mp4')
    assert _targets(course)[2] == [entry['path']]
    _ok(course.run())  # one rename to the wish name with `.mp4` (the other file holds `01 Lecture.mp4`)
    after = _activity(course)
    assert after['path'].rsplit('/', 1)[1] == '01 Lecture (2).mp4' and _targets(course)[2] == [after['path']]
    _ok(course.run()) and _activity(course)['path'] == after['path']


def test_open_job_and_part_follow_both_ways_and_the_service_takes_over_oc19(panda, net, clips):
    from helpers.encoding_service import encode_jobs
    course = _video(panda, net, clips, text=True)
    root = course.u.storage.root
    _ok(course.run())
    folder = _activity(course)['path']
    assert _targets(course)[2] == [f'{folder}/lecture.mp4']
    del course.texts[9900301]
    _ok(course.run())  # fold with an open job
    flat = _activity(course)['path']
    assert flat.endswith('01 Lecture.mp4') and _targets(course)[2] == [flat] and not (root / folder).exists()
    course.texts[9900301] = '<p>Aufzeichnung</p>'
    _ok(course.run())  # unfold with the open job
    assert _activity(course)['path'] == folder and _targets(course)[2] == [f'{folder}/lecture.mp4']
    del course.texts[9900301]
    _ok(course.run())
    encode_jobs(course.u.storage)  # the encoding service takes over at the carried path
    assert (root / flat).is_file() and _targets(course)[2] == []
    assert [f.local_path for f in load(course.u.storage).files] == [flat]


def test_part_follows_the_fold_oc19(panda, net):
    from helpers.media_course import source
    from helpers.media_routes import range_route
    course = _single(panda, net)
    body = b'%PDF Vorlesung 1' * 4000
    course.files[source('lecture1.pdf')] = body
    course.r.server.routes[('GET', HOST, source('lecture1.pdf'))] = range_route(body, abort_after=20000)
    course.run()
    folder = _activity(course)['path']
    assert _targets(course)[1] == [f'{folder}/lecture1.pdf']
    del course.texts[9900301]
    course.run()
    flat = _activity(course)['path']
    assert flat.endswith('/01 Lecture 1.pdf') and _targets(course)[1] == [flat]
    course.r.server.routes[('GET', HOST, source('lecture1.pdf'))] = range_route(body)
    assert exit_code(course.run()) == 0
    assert (course.u.storage.root / flat).read_bytes() == body and _targets(course)[1] == []


def test_chain_free_flat_name_and_a_numbering_switch_with_a_fold_oc19(panda, net):
    """The flat name becomes free because its holder moves on; and a D174 switch together with a fold."""
    from helpers.media_course import MediaCourse, source
    course = MediaCourse(panda, net)
    root = course.u.storage.root
    for cmid, name in ((9900301, 'a.pdf'), (9900302, 'b.pdf')):
        course.serve(source(name, cmid), name.encode() * 100)
        course.redirects[cmid] = source(name, cmid)
    course.texts[9900302] = '<p>Text</p>'
    course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900301, 'Folie', 'resource'),
                                                              (9900302, 'Blatt', 'resource')])])
    assert exit_code(course.run()) == 0
    assert _activity(course, 9900301)['path'].endswith('/02 Teil/01 Folie.pdf')
    before = course.identities()
    # 9900302 takes the position 1, 9900301 moves to position 2; both flat, numbered → own names without `NN `
    del course.texts[9900302]
    course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900302, '01 Folie', 'resource'),
                                                              (9900301, '02 Folie', 'resource')])])
    assert exit_code(course.run()) == 0
    assert _activity(course, 9900302)['path'].endswith('/02 Teil/01 Folie.pdf')
    assert _activity(course, 9900301)['path'].endswith('/02 Teil/02 Folie.pdf')
    assert (root / _activity(course, 9900301)['path']).read_bytes() == b'a.pdf' * 100
    assert (root / _activity(course, 9900302)['path']).read_bytes() == b'b.pdf' * 100
    assert set(course.identities()) == set(before) and not list(root.rglob('.tmp-*'))



def _twins(panda, net, order):
    """OC23 (OCAS-R1): two resources of one section with the same pluginfile link, in both orders."""
    from helpers.media_course import MediaCourse, source
    course = MediaCourse(panda, net)
    course.serve(source('gemeinsam.pdf'), b'%PDF gemeinsam' * 30)
    for cmid in (9900301, 9900302):
        course.redirects[cmid] = source('gemeinsam.pdf')
    items = [(9900301, 'L1 Folie', 'resource'), (9900302, 'L2 Folie', 'resource')]
    course.set([(9700301, 'General', []), (9700302, 'Teil', items if order == 'up' else items[::-1])])
    return course


@pytest.mark.parametrize('order', ['up', 'down'])
def test_same_source_in_two_flat_activities_oc23(panda, net, order):
    from upb_sync_core.storage import manifest as manifest_module
    course = _twins(panda, net, order)
    root = course.u.storage.root
    assert exit_code(course.run()) == 0
    state = load(course.u.storage)
    manifest_module.check(state.manifest)
    one, two = (state.manifest['activities'][str(c)]['path'] for c in (9900301, 9900302))
    assert one != two and sorted(f.local_path for f in state.files) == sorted([one, two])
    assert (root / one).read_bytes() == (root / two).read_bytes() == b'%PDF gemeinsam' * 30
    before = course.identities()
    assert exit_code(course.run()) == 0 and course.identities() == before
    kept = ((root / two).read_bytes(), (root / two).stat().st_ino, load(course.u.storage).manifest['activities']['9900302'])
    # renaming, folding and unfolding the one leaves the other byte- and path-equal
    for change in ('rename', 'unfold', 'fold'):
        items = [(9900301, 'L1 Neu' if change != 'fold' else 'L1 Folie', 'resource'), (9900302, 'L2 Folie', 'resource')]
        if change == 'unfold':
            course.texts[9900301] = '<p>Text</p>'
        if change == 'fold':
            course.texts.pop(9900301)
        course.set([(9700301, 'General', []), (9700302, 'Teil', items if order == 'up' else items[::-1])])
        assert exit_code(course.run()) == 0, change
        state = load(course.u.storage)
        manifest_module.check(state.manifest)
        assert ((root / two).read_bytes(), (root / two).stat().st_ino, state.manifest['activities']['9900302']) == kept
        assert len(state.files) == 2 and all((root / f.local_path).is_file() for f in state.files)


def test_same_source_in_a_flat_activity_and_a_folder_oc23(panda, net):
    from upb_sync_core.storage import manifest as manifest_module
    course = _twins(panda, net, 'up')
    root = course.u.storage.root
    course.texts[9900302] = '<p>Text</p>'
    assert exit_code(course.run()) == 0
    state = load(course.u.storage)
    flat, folder = (state.manifest['activities'][str(c)] for c in (9900301, 9900302))
    assert flat['file'] is True and 'file' not in folder
    assert (root / folder['path'] / 'gemeinsam.pdf').is_file() and (root / flat['path']).is_file()
    before = course.identities()
    assert exit_code(course.run()) == 0 and course.identities() == before
    manifest_module.check(load(course.u.storage).manifest)


def test_skipped_activity_keeps_its_form_moodle_coverage(panda, net):
    """Preparation for moodle-coverage: an activity skipped in a run keeps its form, flat or folder."""
    from upb_sync.sources.panda import writing
    course = _single(panda, net, text=False)
    assert exit_code(course.run()) == 0
    flat = _activity(course)
    skipped = []
    original = writing.flatten

    def flatten_skipping(*args, **kwargs):
        destinations, pages = args[5], dict(args[7])
        pages.pop(9900301, None)  # the page of the skipped activity is not read: no link in this run
        return original(*args[:7], pages, *args[8:11], **{**kwargs, 'skipped': frozenset({9900301})})
    import upb_sync.sources.panda as panda_module
    panda_module.flatten = flatten_skipping
    try:
        assert exit_code(course.run()) == 0
        assert _activity(course) == flat
        course.texts[9900301] = '<p>Text</p>'  # would be a folder, but skipped
        assert exit_code(course.run()) == 0
        assert _activity(course) == flat
    finally:
        panda_module.flatten = original
    assert exit_code(course.run()) == 0 and 'file' not in _activity(course)
    panda_module.flatten = flatten_skipping
    try:
        del course.texts[9900301]  # would be flat, but skipped: stays a folder
        assert exit_code(course.run()) == 0 and 'file' not in _activity(course)
    finally:
        panda_module.flatten = original
    del skipped


# Code review round 1 (OCR-R1 to OCR-R3): folding while its section moves, a file of another source at the flat
# name, a foreign file at the flat name.

def _data_files(root):
    return sorted(p.relative_to(root / 'data').as_posix() for p in (root / 'data').rglob('*') if p.is_file())


@pytest.mark.parametrize('move', ['section renamed', 'subsection moved'])
def test_fold_while_its_section_moves_ocr_r1(panda, net, move):
    """OCR-R1: the fold finds its file and its old folder where the section move put them; no new download."""
    from helpers.media_course import MediaCourse, source
    course = MediaCourse(panda, net)
    course.serve(source('lecture1.pdf'), b'%PDF Vorlesung 1' * 50)
    course.redirects[9900301] = source('lecture1.pdf')
    course.texts[9900301] = '<p>Bitte lesen.</p>'
    resource = [(9900301, 'Lecture 1', 'resource')]
    if move == 'section renamed':
        course.set([(9700301, 'General', []), (9700302, 'Teil', resource)])
    else:
        course.set([(9700301, 'General', []), (9700302, 'Teil', []), (9700303, 'Zwei', []),
                    (9700304, 'Unter', resource, 9700302)])
    root = course.u.storage.root
    assert exit_code(course.run()) == 0
    folder = _activity(course)['path']
    inode = (root / folder / 'lecture1.pdf').stat().st_ino
    del course.texts[9900301]
    if move == 'section renamed':
        course.set([(9700301, 'General', []), (9700302, 'Kapitel', resource)])
    else:
        course.set([(9700301, 'General', []), (9700302, 'Teil', []), (9700303, 'Zwei', []),
                    (9700304, 'Unter', resource, 9700303)])
    assert exit_code(course.run()) == 0
    entry = _activity(course)
    flat = root / entry['path']
    assert entry['file'] is True and flat.stat().st_ino == inode  # moved, not downloaded again
    assert ('/02 Kapitel/' if move == 'section renamed' else '/03 Zwei/') in entry['path']
    assert [f for f in _data_files(root) if 'Lecture 1' in f] == [flat.relative_to(root / 'data').as_posix()]
    assert not [p for p in (root / 'data').rglob('*Lecture 1') if p.is_dir()]  # the old folder is gone
    assert [f.local_path for f in load(course.u.storage).files] == [entry['path']]
    assert not list(root.rglob('.tmp-*')) and not (root / 'state/placement.json').exists()


SECTION_FILE = '/pluginfile.php/960013/course/section/9700302/01%20Lecture%201.pdf'


@pytest.mark.parametrize('rename', [False, True])
def test_file_of_another_source_at_the_flat_name_ocr_r2(panda, net, rename):
    """OCR-R2: a section file `01 Lecture 1.pdf` beside the folder `01 Lecture 1/`; the fold never takes it, also
    when the section is renamed in the same run."""
    from helpers.media_course import MediaCourse, source
    course = MediaCourse(panda, net)
    original = course._course

    def with_section_file(request):
        reply = original(request)
        reply.body = reply.body.replace(
            b'<li class="section" data-id="9700302"><div class="summary">Abschnittstext</div>',
            f'<li class="section" data-id="9700302"><div class="summary">Abschnittstext '
            f'<a href="https://panda.uni-paderborn.de{SECTION_FILE}">Folien</a></div>'.encode())
        return reply
    course._course = with_section_file
    course.serve(SECTION_FILE, b'SECTIONFILE' * 20)
    course.serve(source('lecture1.pdf'), b'RESOURCE....' * 20)
    course.redirects[9900301] = source('lecture1.pdf')
    course.texts[9900301] = '<p>Bitte lesen.</p>'
    course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900301, 'Lecture 1', 'resource')])])
    root = course.u.storage.root
    assert exit_code(course.run()) == 0
    (section_file,) = [p for p in (root / 'data').rglob('01 Lecture 1.pdf')]
    inode = section_file.stat().st_ino
    del course.texts[9900301]
    course.set([(9700301, 'General', []), (9700302, 'Kapitel' if rename else 'Teil',
                                           [(9900301, 'Lecture 1', 'resource')])])
    for _ in range(2):
        assert exit_code(course.run()) == 0
        entry = _activity(course)
        section = root / entry['path'].rsplit('/', 1)[0]
        assert entry['file'] is True and entry['path'].endswith('/01 Lecture 1 (2).pdf')
        assert (section / '01 Lecture 1.pdf').read_bytes() == b'SECTIONFILE' * 20
        assert (section / '01 Lecture 1.pdf').stat().st_ino == inode
        assert (root / entry['path']).read_bytes() == b'RESOURCE....' * 20
        assert not [p for p in (root / 'data').rglob('*~*')]


def test_foreign_file_at_the_flat_name_defers_the_fold_ocr_r3(panda, net):
    """OCR-R3: a file outside the state at the flat name: the activity stays a folder (flatten_deferred), exit 0,
    its file stays visible; once the foreign file is gone, the fold follows."""
    course = _single(panda, net)
    root = course.u.storage.root
    assert exit_code(course.run()) == 0
    folder = root / _activity(course)['path']
    foreign = folder.parent / '01 Lecture 1.pdf'
    foreign.write_bytes(b'FOREIGN')
    del course.texts[9900301]
    for _ in range(2):
        start = len(net.log_lines())
        assert exit_code(course.run()) == 0
        assert 'file' not in _activity(course) and (folder / 'lecture1.pdf').is_file()
        assert foreign.read_bytes() == b'FOREIGN' and not list(root.rglob('.tmp-move-*'))
        assert [z['ids'] for z in net.log_lines()[start:] if z.get('step') == 'flatten_deferred'] == [[980013, 9900301]]
    foreign.unlink()
    assert exit_code(course.run()) == 0
    assert _activity(course)['file'] is True and not folder.exists()


# Plan moodle-coverage §3 (D234): an element that the run does not recognize skips only itself (MC1–MC5).

def _element_skips(net, course=None):
    return [z for z in net.log_lines() if z.get('step') == 'element_skipped' and (course is None or z['ids'][0] == course)]


def _area_of(result, name):
    return next(b for b in result if b.name == name)


def _serve_page_of(r, scenario, cmid, html):
    """The page of one activity in an unknown form; every other activity as before."""
    original = scenario.activity

    def activity(request):
        if f'id={cmid}' in request.path:
            return r.html(page(request.path.split('/')[2], 980011, cmid, html))
        return original(request)
    for module in ('page', 'assign', 'resource', 'url', 'folder', 'vimp'):
        r.server.routes[('GET', HOST, f'/mod/{module}/view.php')] = activity


def test_unknown_activity_page_skips_only_itself_mc1(panda, net):
    u, r = panda
    scenario = PandaScenario(r, four=False)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    text = folder(u, 'activities', 9900001) / 'instructions.md'
    old = text.read_text()
    assert 'Seitentext' in old
    _serve_page_of(r, scenario, 9900001, '<div class="neue-form"><p>Neu</p></div>')
    scenario.statuses[980011]['cm'][0]['name'] = 'Umbenannt'
    result = PandaSource(now=NOW).sync(fresh_run(u, net))
    assert exit_code(result) == 1
    area = _area_of(result, 'panda:course:980011')
    assert (area.status, area.error) == (AreaStatus.INCOMPLETE, ErrorCode.PAGE_UNRECOGNIZED)
    assert _area_of(result, 'panda:course:980013').status == AreaStatus.COMPLETE
    assert _area_of(result, 'panda:announcements:980011').status == AreaStatus.COMPLETE
    (z,) = _element_skips(net)
    assert (z['level'], z['source'], z['comparison'], z['error'], z['ids']) == \
        ('warning', 'panda', 'activity_page', 'page_unrecognized', [980011, 9900001])
    # the folder follows the new name, the head is new, the description stays (keep_description, B12)
    entry = load(u.storage).manifest['activities']['9900001']
    assert entry['name'] == 'Umbenannt' and entry['path'].endswith('Umbenannt')
    new = (u.storage.root / entry['path'] / 'instructions.md').read_text()
    assert new.startswith('# Umbenannt') and new.split('## Beschreibung')[1] == old.split('## Beschreibung')[1]
    assert 'Neu' not in new
    assert not any('9900001' in q.path for q in net.server.requests if q.path.startswith('/pluginfile.php/'))


def test_skipped_flat_resource_stays_flat_mc1(panda, net):
    course = _single(panda, net, text=False)
    root = course.u.storage.root
    assert exit_code(course.run()) == 0
    flat = _activity(course)
    assert flat['file'] is True
    before = course.identities()
    start = len(net.server.requests)
    del course.redirects[9900301]
    course.pages[9900301] = '<div class="unbekannt">kein Link</div>'
    course.texts[9900301] = '<p>Neuer Kurstext</p>'  # would make it a folder, but the activity is skipped
    result = course.run()
    assert exit_code(result) == 1
    assert _area_of(result, 'panda:course:980013').error == ErrorCode.PAGE_UNRECOGNIZED
    assert _activity(course) == flat
    assert course.identities() == before and not course.file_requests(start)
    assert not list(root.rglob('.tmp-*')) and not (root / 'state' / 'placement.json').exists()
    (z,) = _element_skips(net, 980013)
    assert (z['comparison'], z['ids']) == ('activity_page', [980013, 9900301])


@pytest.mark.parametrize('cause', ['timeout', 'policy'])
def test_request_error_skips_only_that_activity_mc2(panda, net, monkeypatch, cause):
    from helpers.media_course import source
    from upb_sync_core.net import policy
    course = _single(panda, net, text=False)
    course.pages[9900302] = '<p>Textseite</p>'
    course.set([(9700301, 'General', []),
                (9700302, 'Teil', [(9900301, 'Lecture 1', 'resource'), (9900302, 'Hinweise', 'page')])])
    if cause == 'timeout':
        net.server.route('GET', HOST, '/mod/resource/view.php', delay=.2)
        monkeypatch.setattr('upb_sync_core.net.client.DEFAULT_TIMEOUT', {'connect': .05, 'read': .05, 'write': .05, 'pool': .05})
        expected = ErrorCode.NET_TIMEOUT
    else:
        check = policy.check

        def rejecting(request, context, **kwargs):
            if request.url.path == '/mod/resource/view.php':
                return policy.Rejected('P5', ErrorCode.COURSE_ATTRIBUTION)
            return check(request, context, **kwargs)
        monkeypatch.setattr(policy, 'check', rejecting)
        expected = ErrorCode.COURSE_ATTRIBUTION
    result = course.run()
    assert exit_code(result) == 1
    assert _area_of(result, 'panda:course:980013').error == expected
    (z,) = _element_skips(net, 980013)
    assert (z['comparison'], z['error'], z['ids']) == ('activity_page', expected.value, [980013, 9900301])
    assert not course.file_requests() and source('lecture1.pdf') not in str(net.server.requests)
    state = load(course.u.storage)
    assert {'9900301', '9900302'} <= set(state.manifest['activities'])
    assert 'Textseite' in (course.u.storage.root / _activity(course, 9900302)['path'] / 'instructions.md').read_text()


def _news_forum(r, scenario, cmid=9900070):
    state = scenario.statuses[980011]
    state['section'][0]['cmlist'].append(str(cmid))
    state['cm'].append({'id': str(cmid), 'name': 'Ankündigungen', 'module': 'forum',
                        'sectionid': state['section'][0]['id'], 'uservisible': True})
    listing = f'<table class="discussion-list"><tr><td><a href="{PANDA}/mod/forum/discuss.php?d=950001">Thema</a></td></tr></table>'
    other = r.server.routes[('GET', HOST, '/mod/forum/view.php')]
    r.server.routes[('GET', HOST, '/mod/forum/view.php')] = lambda request: r.html(
        page('forum', 980011, cmid, listing).replace('class="course-', 'class="forumtype-news course-')) \
        if f'id={cmid}' in request.path else other(request)
    scenario.news[950001] = {'courseid': 980011, 'forumid': 940001, 'warnings': [], 'posts': [
        {'id': 930001, 'discussionid': 950001, 'parentid': None, 'subject': 'Raumänderung', 'message': '<p>Neuer Raum</p>',
         'timecreated': 1792576800, 'author': {'fullname': 'Person 01'}, 'attachments': []}]}


def test_unknown_forum_page_skips_only_the_announcements_mc3(panda, net):
    u, r = panda
    scenario = PandaScenario(r, four=False)
    _news_forum(r, scenario)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    manifest = load(u.storage).manifest['announcements']
    (entry,) = manifest.values()
    file = u.storage.root / entry['path']
    before = (file.read_bytes(), file.stat().st_mtime_ns)
    r.server.routes[('GET', HOST, '/mod/forum/view.php')] = lambda request: r.html(
        page('forum', 980011, 9900070, '<div class="neu"></div>').replace('class="course-', 'class="forumtype-news course-'))
    scenario.statuses[980011]['cm'][0]['name'] = 'Umbenannt'
    result = PandaSource(now=NOW).sync(fresh_run(u, net))
    assert exit_code(result) == 1
    assert _area_of(result, 'panda:course:980011').status == AreaStatus.COMPLETE
    area = _area_of(result, 'panda:announcements:980011')
    assert (area.status, area.error) == (AreaStatus.INCOMPLETE, ErrorCode.ANNOUNCEMENTS_UNKNOWN)
    (z,) = _element_skips(net)
    assert (z['comparison'], z['error'], z['ids']) == ('announcements', 'announcements_unknown', [980011, 9900070])
    assert load(u.storage).manifest['announcements'] == manifest
    assert (file.read_bytes(), file.stat().st_mtime_ns) == before
    assert load(u.storage).manifest['activities']['9900001']['name'] == 'Umbenannt'  # the rest is written


@pytest.mark.parametrize('case', ['get_state', 'foreign_module', 'vimp_key', 'secret_in_label'])
def test_exceptions_fail_the_whole_course_mc4(panda, net, monkeypatch, case):
    u, r = panda
    scenario = PandaScenario(r, four=False)
    fake_media(monkeypatch, net)
    original = scenario.course
    replacement = {
        'foreign_module': '<li id="module-9999999"></li>',
        'vimp_key': '<iframe src="https://videos.uni-paderborn.de/media/embed?key=ab"></iframe>',
        'secret_in_label': '<p><SESSKEY></p>',
    }.get(case)

    def course_page(request):
        route = original(request)
        if replacement is not None:
            route.body = route.body.replace(b'<p>Labeltext</p>', r.replace(replacement).encode())
        return route
    r.server.routes[('GET', HOST, '/course/view.php')] = course_page
    if case == 'get_state':
        scenario.statuses[980011]['course']['editmode'] = 'nein'
    result = PandaSource(now=NOW).sync(u)
    expected = {'get_state': ErrorCode.STRUCTURE_DEVIATION, 'foreign_module': ErrorCode.STRUCTURE_DEVIATION,
                'vimp_key': ErrorCode.PAGE_UNRECOGNIZED, 'secret_in_label': ErrorCode.SECRET_IN_OUTPUT}[case]
    assert exit_code(result) == 1
    assert _area_of(result, 'panda:course:980011').error == expected
    assert '980011' not in load(u.storage).manifest['courses']
    assert not _element_skips(net, 980011)
    assert _area_of(result, 'panda:course:980013').status == AreaStatus.COMPLETE



# Plan moodle-coverage §4, §5.2 (D235, D236, D240): restricted activities, pages without view link, course formats.

def _coverage(panda, net, monkeypatch, course_page='kurs_abdeckung'):
    from helpers.panda_routes import coverage_course
    u, r = panda
    scenario = PandaScenario(r, four=False)
    coverage_course(scenario, course_page)
    return u, r, scenario, fake_media(monkeypatch, net)


def _course_text(u, course=980013):
    return (u.storage.root / load(u.storage).manifest['courses'][str(course)]['path'] / 'instructions.md').read_text()


def _requested(net, part):
    return [q.path for q in net.server.requests if part in q.path]


def _media(calls, course=980013):
    return [l for c in calls if c[0] == 'verarbeite' for l in c[2] if l.course == course]


def test_restricted_activity_line_without_folder_mc6_mc7(panda, net, monkeypatch):
    u, r, scenario, calls = _coverage(panda, net, monkeypatch)
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result) == 0, [b for b in result if b.error]
    text = _course_text(u)
    (line,) = [l for l in text.splitlines() if l.startswith('- Abschlusstest')]
    assert line == ('- Abschlusstest (gesperrt): Nicht verfügbar, es sei denn: - Sie haben die Aktivität **Übung 1** '
                    'abgeschlossen - Ab **16. November 2026, 08:00**')
    assert '- Abgabe 3 (gesperrt)\n' in text + '\n'
    assert text.index('## Woche 1') < text.index('- Abschlusstest') < text.index('## Woche 2') < text.index('- Abgabe 3')
    manifest = load(u.storage).manifest['activities']
    assert not {'9900405', '9900411'} & set(manifest)
    assert manifest['9900416']['path'].endswith('/02 Woche 1/04 Übung 1')
    assert not _requested(net, 'id=9900405') and not _requested(net, 'id=9900411')
    assert not any(l.cmid in (9900405, 9900411) for l in _media(calls))
    # MC7: the restricted assignment becomes available: its folder at its position from the cmlist
    next(c for c in scenario.statuses[980013]['cm'] if c['id'] == '9900411')['uservisible'] = True
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0
    assert load(u.storage).manifest['activities']['9900411']['path'].endswith('/03 Woche 2/05 Abgabe 3')
    assert '- Abgabe 3 (gesperrt)' not in _course_text(u)


def test_folder_on_the_course_page_without_p5_mc8(panda, net, monkeypatch):
    u, r, scenario, calls = _coverage(panda, net, monkeypatch)
    source = PandaSource(now=NOW)
    assert exit_code(source.sync(u)) == 0
    # read from the course page: its files are due in the deletion phase like those of any read folder (plan deletion)
    assert load(u.storage).manifest['activities']['9900404']['path'] not in source.readings[980013].kept
    folder_path = folder(u, 'activities', 9900404)
    assert not _requested(net, '/mod/folder/') and not _requested(net, 'download_folder')
    files = {l.url.rsplit('/', 1)[1]: l for l in _media(calls) if l.cmid == 9900404}
    assert set(files) == {'blatt1.pdf?forcedownload=1', 'daten.csv?forcedownload=1'}
    assert all(l.dir == folder_path for l in files.values())
    text = (folder_path / 'instructions.md').read_text()
    assert 'Unterlagen zur Woche.' in text and 'blatt1' not in text and 'herunterladen' not in text


def test_one_section_per_page_loads_each_missing_section_once_mc10(panda, net, monkeypatch):
    u, r, scenario, calls = _coverage(panda, net, monkeypatch, 'kurs_einzelseite')
    seen = []
    from upb_sync_core.events import panda as c
    original = c.prepare_panda
    monkeypatch.setattr(c, 'prepare_panda', lambda e, raw, d, *, now: seen.extend(raw.courses) or original(e, raw, d, now=now))
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result) == 0, [b for b in result if b.error]
    assert _requested(net, '/course/section.php') == ['/course/section.php?id=9700402', '/course/section.php?id=9700403']
    text = _course_text(u)
    assert 'In Woche 2 vertiefen wir das Thema.' in text and '- Abschlusstest (gesperrt): Nicht verfügbar' in text
    assert {l.url.rsplit('/', 1)[1] for l in _media(calls) if l.cmid == 9900404} == {
        'blatt1.pdf?forcedownload=1', 'daten.csv?forcedownload=1'}
    raw = next(k for k in seen if k.course == 980013)
    assert raw.complete and [d.label for d in raw.payload if d.cmid == 9900416 and d.page == 'course'] == ['Fällig:']
    assert not _requested(net, '/course/section.php?id=9700401')


@pytest.mark.parametrize('reply', ['redirect', 'unknown', 'login'])
def test_skipped_section_page_keeps_the_course_text_mc11(panda, net, monkeypatch, reply):
    from helpers.testserver import Route
    u, r, scenario, calls = _coverage(panda, net, monkeypatch, 'kurs_einzelseite')
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    text = _course_text(u)
    section = r.server.routes[('GET', HOST, '/course/section.php')]
    replies = {'redirect': Route(status=303, header={'Location': PANDA + '/course/view.php?id=980013'}),
               'unknown': r.html(page('course', 980013, content='<p>neu</p>')),
               'login': Route(status=303, header={'Location': PANDA + '/login/index.php'})}
    r.server.routes[('GET', HOST, '/course/section.php')] = lambda request: (
        replies[reply] if 'id=9700403' in request.path else section(request))
    scenario.statuses[980013]['section'][2]['title'] = 'Woche zwei'
    result = PandaSource(now=NOW).sync(fresh_run(u, net))
    assert exit_code(result) == 1
    area = _area_of(result, 'panda:course:980013')
    if reply == 'login':
        assert area.error == ErrorCode.SESSION_LOST and not _element_skips(net, 980013)
        return
    assert area.error == ErrorCode.PAGE_UNRECOGNIZED
    (z,) = _element_skips(net, 980013)
    assert (z['comparison'], z['ids']) == ('section_page', [980013])
    assert _course_text(u) == text  # neither written anew nor removed
    assert len(_requested(net, '/mod/page/view.php?id=9900402')) == 2  # the activities are read
    assert len(_requested(net, '/mod/assign/view.php?id=9900416')) == 2
    assert load(u.storage).manifest['sections']['9700403']['title'] == 'Woche zwei'


def test_foreign_module_on_a_section_page_fails_the_course_mc12(panda, net, monkeypatch):
    u, r, scenario, calls = _coverage(panda, net, monkeypatch, 'kurs_einzelseite')
    section = r.server.routes[('GET', HOST, '/course/section.php')]

    def foreign(request):
        route = section(request)
        route.body = route.body.replace(b'id="module-9900412"', b'id="module-9999999"')
        return route
    r.server.routes[('GET', HOST, '/course/section.php')] = foreign
    result = PandaSource(now=NOW).sync(u)
    assert _area_of(result, 'panda:course:980013').error == ErrorCode.STRUCTURE_DEVIATION
    assert '980013' not in load(u.storage).manifest['courses']


@pytest.mark.parametrize('target', ['activity', 'other', 'login'])
def test_single_activity_format_mc13(panda, net, monkeypatch, target):
    from helpers.panda_routes import FIXTURES
    from helpers.testserver import Route
    u, r, scenario, calls = _coverage(panda, net, monkeypatch)
    redirect = json.loads((FIXTURES / 'http/kurs_einzelaktivitaet.json').read_text())
    location = {'activity': redirect['location'], 'other': PANDA + '/mod/forum/view.php?id=9900409&edit=1',
                'login': PANDA + '/login/index.php'}[target]
    course = r.server.routes[('GET', HOST, '/course/view.php')]
    r.server.routes[('GET', HOST, '/course/view.php')] = lambda request: (
        Route(status=redirect['status'], header={'Location': location}) if 'id=980013' in request.path else course(request))
    result = PandaSource(now=NOW).sync(u)
    area = _area_of(result, 'panda:course:980013')
    after = [q.path for q in net.server.requests][[q.path for q in net.server.requests].index('/course/view.php?id=980013') + 1:]
    assert not any(p.startswith('/mod/forum/view.php?id=9900409&edit') or p.startswith('/login/index.php') for p in after)
    if target == 'login':
        assert area.error == ErrorCode.SESSION_LOST
        return
    if target == 'other':
        assert area.error == ErrorCode.PAGE_UNRECOGNIZED and '980013' not in load(u.storage).manifest['courses']
        return
    # D255: without a course page the folder without `url` has no proof of its file tree; only it is skipped
    assert area.error == ErrorCode.STRUCTURE_DEVIATION, area
    assert [(z['comparison'], z['ids']) for z in _element_skips(net, 980013)] == [('activity_page', [980013, 9900404])]
    assert '9900416' in load(u.storage).manifest['activities']
    assert not _requested(net, '/course/section.php')
    course_dir = u.storage.root / load(u.storage).manifest['courses']['980013']['path']
    text = (course_dir / 'instructions.md').read_text()  # no course page texts, only the lines from `get_state`
    assert 'Willkommen' not in text and 'Bitte vor Woche 1' not in text and '- Abgabe 3 (gesperrt)' in text


# Plan moodle-coverage §5.3 (D230, D233, D244): a note for every activity that the run does not mirror.

def test_note_for_activities_that_are_not_mirrored_mc17_mc18(panda, net, monkeypatch):
    u, r, scenario, calls = _coverage(panda, net, monkeypatch)
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result) == 0, [b for b in result if b.error]
    expected = {9900407: ('wiki', 'Wiki'), 9900408: ('h5pactivity', 'H5P'), 9900409: ('forum', 'Forum'),
                9900410: ('other', 'foo_bar'), 9900412: ('lesson', 'Lektion'), 9900413: ('scorm', 'SCORM-Paket'),
                9900414: ('lti', 'Externes Tool'), 9900415: ('glossary', 'Glossar')}
    logged = {z['ids'][1]: z for z in net.log_lines() if z.get('step') == 'activity_unsupported'}
    assert set(logged) == set(expected)
    for cmid, (comparison, kind) in expected.items():
        assert (logged[cmid]['level'], logged[cmid]['comparison'], logged[cmid]['ids'][0]) == ('info', comparison, 980013)
        assert 'error' not in logged[cmid]
        text = (folder(u, 'activities', cmid) / 'instructions.md').read_text()
        assert f'## Hinweis\n\n{kind}: nicht gespiegelt (nur in PANDA).' in text, text
        if cmid != 9900409:
            assert not _requested(net, f'id={cmid}'), cmid
    # D230: the general forum only page 0 of P6, none of its posts
    assert _requested(net, 'id=9900409') == ['/mod/forum/view.php?id=9900409&p=0']
    assert not any(a['methodname'] == 'mod_forum_get_discussion_posts' for a in ajax_calls(net.server))
    assert not any('/mod/wiki/' in q or '/mod/lesson/' in q or '/mod/scorm/' in q or '/mod/lti/' in q or
                   '/h5p/' in q for q in (q.path for q in net.server.requests))
    assert not (folder(u, 'activities', 9900402) / 'instructions.md').read_text().count('## Hinweis')


def test_news_forum_unchanged_mc18(panda, net):
    u, r = panda
    scenario = PandaScenario(r, four=False)
    _news_forum(r, scenario)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    assert len(load(u.storage).manifest['announcements']) == 1
    assert not [z for z in net.log_lines() if z.get('step') == 'activity_unsupported']


def test_book_from_the_print_view_mc16(panda, net, monkeypatch):
    u, r, scenario, calls = _coverage(panda, net, monkeypatch)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    text = (folder(u, 'activities', 9900406) / 'instructions.md').read_text()
    assert text.startswith('# Skript\n\nBuch · ')
    assert '## Beschreibung' in text and 'Das Skript beginnt hier.' in text and '1.1. Begriffe' in text
    assert '## Hinweis' not in text
    files = [p for p in (u.storage.root / 'data').rglob('*') if p.is_file()]
    files += [p for p in (u.storage.root / 'state').rglob('*') if p.is_file()]
    assert not any('Erika Druckerin' in p.read_text(errors='replace') or 'November 2026, 09:41' in p.read_text(errors='replace')
                   for p in files)
    assert {l.url.rsplit('/', 1)[1] for l in _media(calls) if l.cmid == 9900406} == {'schema.png', 'daten.csv'}
    assert all(l.dir == folder(u, 'activities', 9900406) for l in _media(calls) if l.cmid == 9900406)
    assert not _requested(net, '/mod/book/view.php')
    assert _requested(net, '/mod/book/') == ['/mod/book/tool/print/index.php?id=9900406']


def test_unknown_print_view_skips_only_the_book_mc16(panda, net, monkeypatch):
    u, r, scenario, calls = _coverage(panda, net, monkeypatch)
    r.server.routes[('GET', HOST, '/mod/book/tool/print/index.php')] = lambda request: r.html(
        page('book', 980013, 9900406, '<p>Druckwerkzeug abgeschaltet</p>'))
    result = PandaSource(now=NOW).sync(u)
    assert _area_of(result, 'panda:course:980013').error == ErrorCode.PAGE_UNRECOGNIZED
    (z,) = _element_skips(net, 980013)
    assert (z['comparison'], z['ids']) == ('book', [980013, 9900406])
    assert '9900406' in load(u.storage).manifest['activities']


# Plan moodle-coverage §6.1 (D237; MC19, MC20, MC23): ViMP videos in course texts, text pages and announcements.

def _vimp_source(key):
    import hashlib
    return 'vimp/k' + hashlib.sha256(b'vimp-key-v1\0' + key.encode()).hexdigest()[:16]


def test_vimp_in_label_page_and_announcement_mc19_mc20(panda, net, monkeypatch):
    import httpx
    from helpers.panda_routes import FIXTURES
    from upb_sync_core.net import policy
    u, r, scenario, calls = _coverage(panda, net, monkeypatch)
    activity = r.server.routes[('GET', HOST, '/mod/page/view.php')]
    r.server.routes[('GET', HOST, '/mod/page/view.php')] = lambda request: (
        r.html((FIXTURES / 'html/page_zwei_vimp.html').read_text()) if 'id=9900402' in request.path else activity(request))
    _news_forum(r, scenario)
    posts = json.loads((FIXTURES / 'ajax/forum_posts_vimp.json').read_text())
    scenario.news = {950001: {**posts, 'posts': [{**posts['posts'][0], 'discussionid': 950001}]}}
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result) == 0, [b for b in result if b.error]
    vimp = [l for c in calls if c[0] == 'verarbeite' for l in c[2] if l.kind.value == 'vimp']
    key, key2 = r.secrets['VIMP_KEY'], r.secrets['VIMP_KEY2']
    label = [l for l in vimp if l.cmid == 9900401]
    assert [(l.source, l.dir, l.owner) for l in label] == [(_vimp_source(key), folder(u, 'sections', 9700401), 'Allgemein')]
    page_links = [l for l in vimp if l.cmid == 9900402]
    assert [l.source for l in page_links] == [_vimp_source(key), _vimp_source(key2)]
    assert all(l.dir == folder(u, 'activities', 9900402) for l in page_links)
    (news,) = [l for l in vimp if l.course == 980011]
    stem = u.storage.root / load(u.storage).manifest['announcements']['950001']['path'].removesuffix('.md')
    assert (news.source, news.dir, news.owner) == (_vimp_source(key), stem, stem.name)
    # V1 allowed with origin P4 and P11 of the same course; never for another course
    for link, course in ((label[0], 980013), (news, 980011)):
        assert isinstance(policy.check(httpx.Request('GET', link.url), u.context, course=course), policy.Allowed)
    assert isinstance(policy.check(httpx.Request('GET', label[0].url), u.context, course=980011), policy.Rejected)
    output = '\n'.join(p.read_text(errors='replace') for name in ('data', 'state', 'logs')
                       for p in (u.storage.root / name).rglob('*') if p.is_file())
    assert key not in output and key2 not in output


def test_vimp_with_unknown_parameter_fails_only_its_download_mc23(panda, net, monkeypatch):
    u, r = panda
    scenario = PandaScenario(r, four=False)
    original = scenario.course
    iframe = '<iframe src="https://videos.uni-paderborn.de/media/embed?key=<VIMP_KEY>&amp;fremd=1"></iframe>'

    def course_page(request):
        route = original(request)
        route.body = route.body.replace(b'<p>Labeltext</p>', r.replace(iframe).encode())
        return route
    r.server.routes[('GET', HOST, '/course/view.php')] = course_page
    result = PandaSource(now=NOW).sync(u)
    assert _area_of(result, 'panda:course:980011').error == ErrorCode.PARAMETER_UNKNOWN
    assert '980011' in load(u.storage).manifest['courses'] and not _element_skips(net)
    assert not any(q.host == 'videos.uni-paderborn.de' for q in net.server.requests)


def test_mixed_label_loads_the_image_and_skips_the_unknown_iframe_mc23(panda, net, monkeypatch):
    u, r = panda
    scenario = PandaScenario(r, four=False)
    calls = fake_media(monkeypatch, net)
    original = scenario.course
    text = ('<p><img src="https://panda.uni-paderborn.de/pluginfile.php/960001/mod_label/intro/bild.png" alt="Bild"></p>'
            '<iframe src="https://videos.uni-paderborn.de/media/embed?key=<VIMP_KEY>&amp;key=<VIMP_KEY2>"></iframe>')

    def course_page(request):
        route = original(request)
        route.body = route.body.replace(b'<p>Labeltext</p>', r.replace(text).encode())
        return route
    r.server.routes[('GET', HOST, '/course/view.php')] = course_page
    result = PandaSource(now=NOW).sync(u)
    assert _area_of(result, 'panda:course:980011').error == ErrorCode.VIMP_STRUCTURE
    (z,) = _element_skips(net, 980011)
    assert (z['comparison'], z['error'], z['ids']) == ('embedded_media', 'vimp_structure', [980011, 9900061])
    links = [l for c in calls if c[0] == 'verarbeite' for l in c[2] if l.cmid == 9900061]
    assert [l.url.rsplit('/', 1)[1] for l in links] == ['bild.png']
    assert '![Bild]' in _course_text(u, 980011) or '[Bild]' in _course_text(u, 980011)


def test_file_links_of_other_components_are_counted_mc26(panda, net, monkeypatch):
    u, r = panda
    scenario = PandaScenario(r, four=False)
    calls = fake_media(monkeypatch, net)
    original = scenario.course
    base = 'https://panda.uni-paderborn.de/pluginfile.php/960001/'
    text = (f'<p><img src="{base}mod_url/intro/a.png" alt="A"><a href="{base}contentbank/public/1/b.h5p">B</a>'
            f'<img src="{base}user/icon/boost/f1" alt="Profil"><a href="{base}block_html/content/c.pdf">C</a></p>')

    def course_page(request):
        route = original(request)
        route.body = route.body.replace(b'<p>Labeltext</p>', text.encode())
        return route
    r.server.routes[('GET', HOST, '/course/view.php')] = course_page
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result) == 0, [b for b in result if b.error]
    (z,) = [z for z in net.log_lines() if z.get('metric') == 'file_links_not_loaded']
    assert (z['level'], z['value'], z['ids']) == ('info', 3, [980011]) and 'error' not in z
    assert [l.url.removeprefix(base) for l in _media(calls, 980011) if l.cmid == 9900061] == ['mod_url/intro/a.png']
    assert '[B](https://panda.uni-paderborn.de/pluginfile.php/960001/contentbank/public/1/b.h5p)' in _course_text(u, 980011)


def test_missing_view_link_skips_the_activity_mcr_r2(panda, net, monkeypatch):
    """Review round 1, MCR-R2 (D255): `url` missing in `get_state` for an activity that has its own page is no proof of
    „no page“: a warning per activity, exit 1, its generated files stay. A folder that shows its file tree on the
    course page is the proven case of D236 and stays without warning."""
    u, r, scenario, calls = _coverage(panda, net, monkeypatch)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    text = (folder(u, 'activities', 9900402) / 'instructions.md').read_text()
    for cm in scenario.statuses[980013]['cm']:
        if cm['id'] in ('9900402', '9900409'):
            del cm['url']
        if cm['id'] == '9900402':
            cm['name'] = 'Organisation neu'
    start = len(net.server.requests)
    result = PandaSource(now=NOW).sync(fresh_run(u, net))
    assert exit_code(result) == 1
    assert _area_of(result, 'panda:course:980013').error == ErrorCode.STRUCTURE_DEVIATION
    assert _area_of(result, 'panda:announcements:980013').error == ErrorCode.STRUCTURE_DEVIATION
    skips = {z['ids'][1]: (z['comparison'], z['error']) for z in _element_skips(net, 980013)}
    assert skips == {9900402: ('activity_page', 'structure_deviation'), 9900409: ('announcements', 'structure_deviation')}
    after = [q.path for q in net.server.requests[start:]]
    assert not any('id=9900402' in q or 'id=9900409' in q for q in after)
    new = (folder(u, 'activities', 9900402) / 'instructions.md').read_text()
    assert new.startswith('# Organisation neu') and new.split('## Beschreibung')[1] == text.split('## Beschreibung')[1]
    assert '## Hinweis\n\nForum: nicht gespiegelt' in (folder(u, 'activities', 9900409) / 'instructions.md').read_text()


def test_failed_p6_of_a_general_forum_keeps_its_note_mcr_r4(panda, net, monkeypatch):
    """Review round 1, MCR-R4 (D234 (2)): a forum whose P6 fails this run keeps its instructions.md with the note."""
    u, r, scenario, calls = _coverage(panda, net, monkeypatch)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    path = folder(u, 'activities', 9900409) / 'instructions.md'
    old = path.read_text()
    assert '## Hinweis\n\nForum: nicht gespiegelt (nur in PANDA).' in old
    r.server.routes[('GET', HOST, '/mod/forum/view.php')] = lambda request: r.html(
        page('page', 980013, 9900409, '<div>neu</div>'))
    result = PandaSource(now=NOW).sync(fresh_run(u, net))
    assert _area_of(result, 'panda:announcements:980013').error == ErrorCode.PAGE_UNRECOGNIZED
    assert path.read_text() == old


# Plan deletion §3.3 (step 4): what each course read, for the deletion phase

def test_course_reading_reports_structure_targets_and_kept_subtrees(panda, net, monkeypatch):
    from upb_sync.deletion import CourseReading

    u,r = panda
    scenario = PandaScenario(r,four=False)
    scenario.graded.add(9900023)  # A1 closed: the assignment page is not read (D39)
    fake_media(monkeypatch,net)
    source = PandaSource(now=NOW)
    assert exit_code(source.sync(u))==0
    state = load(u.storage)
    reading = source.readings[980011]
    assert isinstance(reading, CourseReading) and reading.course == 980011 and reading.complete
    assert reading.sections == frozenset({9700010+980011})
    assert reading.activities == frozenset({9900001,9900023,9900003,9900004,9900061})
    assert reading.seen == frozenset({'data/download.pdf'})
    assert reading.announcements == frozenset()
    assert state.manifest['activities']['9900023']['path'] in reading.kept
    assert reading.metrics == {'sections': 1, 'activities': 4, 'files': 1}
    assert source.readings[980013].activities == frozenset({9900045})


def test_course_reading_kept_holds_reviews_not_loaded_again(panda, net, monkeypatch):
    from upb_sync_core.storage.state import save

    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net)
    assert exit_code(PandaSource(now=NOW).sync(u))==0
    state = load(u.storage)
    quiz = state.manifest['activities']['9900003']['path']
    state.manifest['reviews']['930001'] = {'course':980011,'cmid':9900003,'number':1,'path':quiz+'/review-1.md'}
    save(u.storage,state)
    source = PandaSource(now=NOW)
    assert exit_code(source.sync(fresh_run(u,net)))==0
    assert {quiz+'/review-1.md', quiz+'/review-1'} <= source.readings[980011].kept


# Plan deletion §5.1, §4.4 (DEL15 DS-R4, DEL14): the course list of a run for the deletion phase

def test_listing_takes_inprogress_and_semester_only_from_this_run_ds_r4_del15(panda, net):
    from upb_sync_core.storage.state import save

    u, r = panda
    window_scenario(r)
    assert exit_code(PandaSource(now=NOW, semesters=2).sync(u)) == 0  # 980020 synced while in the window
    state = load(u.storage)
    state.courses['980020']['inprogress'] = True  # an old stored value
    save(u.storage, state)
    source = PandaSource(now=NOW)
    assert exit_code(source.sync(fresh_run(u, net))) == 0
    listing = source.listing
    assert listing.listed == {980011, 980013, 980020} and listing.kept == {980011, 980013}
    assert listing.oldest == 'WS2026-27' and listing.before_window('SS2026') and not listing.before_window('WS2026-27')
    state = load(u.storage)
    assert state.courses['980020']['inprogress'] is False and state.courses['980020']['semester'] == 'SS2026'
    assert PandaSource(now=NOW, semesters=2).listing is None


def test_pilot_and_incomplete_list_report_no_listing_del15(panda, net):
    u, r = panda
    window_scenario(r)
    pilot = PandaSource(course=980011, now=NOW)
    pilot.sync(u)
    assert pilot.listing is None
    complete = r.functions[TIMELINE]
    r.functions[TIMELINE] = lambda a: {'courses': None} if a['classification'] == 'inprogress' else complete(a)
    source = PandaSource(now=NOW)
    source.sync(fresh_run(u, net))
    assert source.listing is None


def test_empty_course_list_without_baseline_is_incomplete_minimum_del14(panda, net):
    from upb_sync_core.storage.state import save

    u, r = panda
    s = PandaScenario(r, four=False)
    s.courses.clear()
    result = PandaSource(now=NOW).sync(u)
    area = next(b for b in result if b.name == 'panda:course-list')
    assert (area.status, area.error) == (AreaStatus.INCOMPLETE, ErrorCode.COURSE_LIST_INCOMPLETE)
    (line,) = [z for z in net.log_lines() if z.get('comparison') == 'minimum']
    assert (line['level'], line['error'], line['source']) == ('error', 'course_list_incomplete', 'panda')
    state = load(u.storage)
    state.health['panda:course-list:courses'] = 2
    save(u.storage, state)
    result = PandaSource(now=NOW).sync(fresh_run(u, net))
    assert next(b for b in result if b.name == 'panda:course-list').status == AreaStatus.COMPLETE


def test_unresolvable_links_skip_only_their_element_mcr_r6(panda, net, monkeypatch):
    """Review round 2 (MCR-R6 follow-up): a broken P5 `Location` skips only its activity, a broken link in the news
    forum listing only the announcements; the course is written."""
    from helpers.testserver import Route
    u, r = panda
    scenario = PandaScenario(r, four=False)
    fake_media(monkeypatch, net)
    _news_forum(r, scenario)
    state = scenario.statuses[980011]
    state['section'][0]['cmlist'].append('9900080')
    state['cm'].append({'id': '9900080', 'name': 'Datei', 'module': 'resource', 'sectionid': state['section'][0]['id'],
                        'uservisible': True})
    r.server.routes[('GET', HOST, '/mod/resource/view.php')] = lambda request: Route(
        status=303, header={'Location': 'https://[kaputt/x'})
    forum = r.server.routes[('GET', HOST, '/mod/forum/view.php')]

    def broken_forum(request):
        route = forum(request)
        route.body = route.body.replace(b'</table>', b'<tr><td><a href="https://[kaputt">x</a></td></tr></table>')
        return route
    r.server.routes[('GET', HOST, '/mod/forum/view.php')] = broken_forum
    result = PandaSource(now=NOW).sync(u)
    assert _area_of(result, 'panda:course:980011').error == ErrorCode.PAGE_UNRECOGNIZED
    assert _area_of(result, 'panda:announcements:980011').error == ErrorCode.ANNOUNCEMENTS_UNKNOWN
    assert {(z['comparison'], z['ids'][1]) for z in _element_skips(net, 980011)} == {
        ('activity_page', 9900080), ('announcements', 9900070)}
    assert '9900080' in load(u.storage).manifest['activities']


# CC19, KS6 (plan calendar-confirmation §6.3, §9.1; D323): `submitted` at the activity entry of the manifest

def _submitted(u):
    return load(u.storage).manifest['activities'][str(ASSIGN)].get('submitted')


def test_submitted_set_kept_removed_and_kept_while_not_read_cc19(panda, net):
    from datetime import timedelta
    from helpers.panda_routes import FIXTURES
    u, r = panda
    submitted_scenario(r)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    assert _submitted(u) == '2026-10-28T10:00:00Z'
    later = NOW + timedelta(days=1, seconds=42)
    assert exit_code(PandaSource(now=later).sync(fresh_run(u, net))) == 0
    assert _submitted(u) == '2026-10-28T10:00:00Z'  # the first time stays over runs
    r.get('/mod/assign/view.php', (FIXTURES/'html/assign.html').read_text(encoding='utf-8'))  # read, no class
    assert exit_code(PandaSource(now=later).sync(fresh_run(u, net))) == 0
    assert _submitted(u) is None
    scenario = submitted_scenario(r)
    assert exit_code(PandaSource(now=later).sync(fresh_run(u, net))) == 0
    assert _submitted(u) == '2026-10-29T10:00:00Z'  # the run time to the minute
    scenario.graded.add(ASSIGN)  # A1 closed: the page is not read, the stored value stays (D39)
    r.get('/mod/assign/view.php', (FIXTURES/'html/assign.html').read_text(encoding='utf-8'))
    assert exit_code(PandaSource(now=later + timedelta(days=1)).sync(fresh_run(u, net))) == 0
    assert _submitted(u) == '2026-10-29T10:00:00Z'


def test_kill_at_the_state_save_with_a_new_submitted_ks6(panda, net, monkeypatch):
    from helpers.kills import Killed
    from upb_sync.sources import panda as source_module
    u, r = panda
    PandaScenario(r, four=False)
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    assert _submitted(u) is None
    submitted_scenario(r)
    original = source_module.status.save

    def killed(storage, state):
        if state.manifest['activities'].get(str(ASSIGN), {}).get('submitted'):
            raise Killed
        return original(storage, state)
    monkeypatch.setattr(source_module.status, 'save', killed)
    with pytest.raises(Killed):
        PandaSource(now=NOW).sync(fresh_run(u, net))
    monkeypatch.setattr(source_module.status, 'save', original)
    assert _submitted(u) is None  # the old manifest: the task stays open
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0
    assert _submitted(u) == '2026-10-28T10:00:00Z'
