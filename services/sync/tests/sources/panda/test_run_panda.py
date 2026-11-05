import json
from datetime import UTC, datetime

import pytest

from helpers.panda_routes import HOST, PandaScenario, ajax_calls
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


@pytest.mark.parametrize('fraction',['timeout','login','fremder_kurs','struktur'])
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


def test_dry_run_no_write(panda, net, monkeypatch):
    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net)
    u.dry_run = u.storage.dry_run = True
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result)==0
    assert not list((u.storage.root/'data').iterdir())
    assert not list((u.storage.root/'state').iterdir())
    assert not list((u.storage.root/'submissions').iterdir())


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


def _inventory(root):
    return {p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns)
            for name in ('data', 'state', 'submissions') for p in (root/name).rglob('*') if p.is_file()}


def test_pilot_only_chosen_course_global_calendar_general_repetition_dry_run(panda, net):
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
    v = _inventory(u.storage.root)
    dry = fresh_run(u, net)
    dry.dry_run = dry.storage.dry_run = True
    assert exit_code(PandaSource(course=980011, now=NOW).sync(dry)) == 0
    assert _inventory(u.storage.root) == v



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
    logs = [p for p in (u.storage.root/'logs').iterdir()
            if p.stat().st_size and json.loads(p.read_text().splitlines()[0])['run'] == 'fedcba9876543210']
    assert len(logs) == 1
    report = evaluate(logs[0], source='panda', course=980011, run='fedcba9876543210')
    assert report['complete'] is True
    assert report['requests']['P2'] == 1
    assert report['rejected'] == 0
    assert report['wall_time_ms'] >= 0
    assert report['mode'] == 'writing'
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
    cal_events = json.loads(foreign.read_text())['events']
    assert any(t['id'] == 'panda:event:93008881' for t in cal_events)
    # A fresh full run is the independent inventory/source ID check.
    control = tmp_path/'kontrolle'
    for name in ('data','state','submissions'): (control/name).mkdir(parents=True)
    fresh = replace(fresh_run(u,net), storage=Storage(control,u.register,u.log))
    assert exit_code(PandaSource(now=now).sync(fresh)) == 0
    control_events = json.loads((folder(fresh,'courses',980013)/'events.json').read_text())['events']
    assert cal_events == control_events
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
    _service_state(ku, discarded=[(1, 980011, None, 'ffmpeg_error'), (2, 980011, None, 'video_too_large')])
    b = encoding.encoding_state(ku, {980011})
    assert b.error == ErrorCode.VIDEO_TOO_LARGE and exit_code([b]) == 1
    assert [z['comparison'] for z in _lines(net, 'encoding_report')] == ['ffmpeg_error', 'video_too_large']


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


def test_dry_run_reports_marker_byte_identical(ku, net):
    _service_state(ku, discarded=[(1, 980011, None, 'ffmpeg_error')])
    status.save(ku.storage, load(ku.storage))
    before = (ku.storage.root/'state/state.json').read_bytes()
    ku.dry_run = ku.storage.dry_run = True
    assert encoding.encoding_state(ku, {980011}).error == ErrorCode.FFMPEG_ERROR
    assert (ku.storage.root/'state/state.json').read_bytes() == before
    assert len(_lines(net, 'encoding_state')) == 1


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
