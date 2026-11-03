import json
from datetime import UTC, datetime

import pytest

from helpers.panda_routes import HOST, PandaScenario, ajax_calls
from panda_sync.storage.state import load
from panda_sync.output.errors import ErrorCode
from panda_sync.run import Area, AreaStatus, exit_code
from panda_sync.media.job import MediaResult
from panda_sync.sources.panda import PandaSource

NOW = datetime(2026,10,28,10,tzinfo=UTC)


def fresh_run(u, net):
    from dataclasses import replace
    from panda_sync.net.client import PolicyClient
    from panda_sync.net.context import Context
    from panda_sync.net.transport import Transport

    context = Context()
    return replace(u, context=context, client=PolicyClient(context,u.log,u.register,Transport(net.redirected)))


class _Calls(list):
    kurse = None  # ausgewertete Kurse des letzten Kodierstands


def fake_media(monkeypatch, net, *, error_course=None):
    calls = _Calls()

    def process(links,u):
        links = tuple(links)
        calls.append(('verarbeite',len(net.server.requests),links))
        return MediaResult(True,frozenset({u.storage.root/'data/download.pdf'}),())

    def encoding_state(u, kurse, *, pilot=False):
        calls.append(('kodierstand',len(net.server.requests),()))
        calls.kurse = tuple(sorted(kurse))
        return Area('panda:kodierung', AreaStatus.INCOMPLETE if error_course in kurse else AreaStatus.COMPLETE,
                       ErrorCode.FFMPEG_ERROR if error_course in kurse else None)

    monkeypatch.setattr('panda_sync.media.sync.process',process)
    monkeypatch.setattr('panda_sync.media.encoding.encoding_state',encoding_state)
    return calls


def test_four_courses_positive_role_and_no_teachers_exit_error(panda, net, monkeypatch):
    u,r = panda
    scenario = PandaScenario(r,subtopics=True)
    calls = fake_media(monkeypatch,net)
    quelle = PandaSource(now=NOW)
    result = quelle.sync(u)
    assert exit_code(result) == 1
    assert next(b for b in result if b.name=='panda:kurs:980090').error == ErrorCode.ROLE_UNCLEAR
    assert not any('980012' in b.name for b in result)
    assert sum(p.name=='kurs.json' for p in (u.storage.root/'data').rglob('*')) == 2
    assert len(list((u.storage.root/'data').rglob('*__s*'))) >= 22
    state = load(u.storage)
    assert state.kurse['980012']['rolle'] == 'lehrend'
    assert state.kurse['980090']['rolle'] == 'unklar'
    assert state.kurse['980013']['inprogress']
    assert calls[-1][0] == 'kodierstand' and sum(c[0]=='kodierstand' for c in calls)==1
    assert calls[-1][1] == len(net.server.requests)
    assert calls.kurse == (980011, 980013)  # ausgewertete Kurse, ohne Lehrende und Unklare
    assert {'data/download.pdf'} <= {str(p.relative_to(u.storage.root)) for p in quelle.confirmed_files[980011]}
    assert not any(a.path.startswith(('/mod/quiz/','/mod/workshop/')) or 'lang=' in a.path for a in net.server.requests)
    assert all(a['args']['classification']!='all' for a in ajax_calls(net.server) if 'classification' in a['args'])
    assert not any(z.get('fehler') in ('rolle_fehlt','a1_fehlt','herkunft_fehlt') for z in net.log_lines())
    assert any(z.get('schritt')=='kurs_uebersprungen' and z.get('fehler')=='rolle_lehrend' for z in net.log_lines())


def test_simple_run_productive_ce_and_integrity(panda, net):
    u,r = panda
    scenario = PandaScenario(r,four=False)
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result)==0
    kurse = list((u.storage.root/'data').rglob('kurs.json'))
    assert len(kurse)==2
    assert list((u.storage.root/'data').rglob('termine.json'))
    request_logs = [z for z in net.log_lines() if z.get('methode') and z.get('status')]
    assert all(z['regel'] in {f'P{i}' for i in range(1,14)} for z in request_logs)
    assert not any(z.get('fehler') for z in request_logs)


def test_encoding_error_only_in_report_area(panda, net, monkeypatch):
    """Plan Medien-zweistufig §7.3: ein Kodierfehler macht den Kursbereich nicht mehr unvollständig."""
    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net,error_course=980011)
    result = PandaSource(now=NOW).sync(u)
    assert next(b for b in result if b.name=='panda:kurs:980011').status == AreaStatus.COMPLETE
    assert next(b for b in result if b.name=='panda:kodierung').error == ErrorCode.FFMPEG_ERROR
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
        monkeypatch.setattr('panda_sync.net.client.DEFAULT_TIMEOUT',{'connect':.03,'read':.03,'write':.03,'pool':.03})
    elif fraction=='login':
        r.get('/mod/page/view.php',page('login'))
    elif fraction=='fremder_kurs':
        r.get('/mod/page/view.php',page('page',980099,9900001,'<div class="box generalbox">x</div>'))
    else:
        r.get('/course/view.php',page('kurs',980011,'', '<li id="module-9999999"></li>'))
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result)==1
    assert before == {p.relative_to(old):(p.read_bytes(),p.stat().st_mtime_ns) for p in old.rglob('*') if p.is_file()}
    assert not any(p.name=='kurs.json' for p in old.rglob('*'))


def test_edit_switch_after_role_skips(panda, net, monkeypatch):
    u,r = panda
    scenario = PandaScenario(r,four=False)
    scenario.course_page_editmode.add(980011)
    fake_media(monkeypatch,net)
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result)==0
    assert not any(b.name=='panda:kurs:980011' for b in result)
    assert load(u.storage).kurse['980011']['rolle']=='lehrend'
    assert not list((u.storage.root/'data').rglob('*__980011'))


def test_dry_run_no_write(panda, net, monkeypatch):
    u,r = panda
    PandaScenario(r,four=False)
    fake_media(monkeypatch,net)
    u.dry_run = u.storage.dry_run = True
    result = PandaSource(now=NOW).sync(u)
    assert exit_code(result)==0
    assert not list((u.storage.root/'data').iterdir())
    assert not list((u.storage.root/'state').iterdir())
    assert not list((u.storage.root/'abgaben').iterdir())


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
    dir=next((u.storage.root/'data').rglob('*__m9900023'))
    own=dir/'eigene_abgabe/loesung.txt'
    own.parent.mkdir()
    own.write_text('Eigene Lösung')
    quiz=next((u.storage.root/'data').rglob('*__m9900003'))
    review=quiz/'review__a930001.md'
    review.write_text('Alter Review')
    inventory={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in (dir/'bewertung.json',dir/'feedback.md',own,review)}
    scenario.graded.clear()
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net)))==0
    assert inventory=={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in inventory}
    scenario.graded.add(9900023)
    scenario.grade_value='20'
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u,net)))==0
    assert json.loads((dir/'bewertung.json').read_text())['grade']=='20'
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
    assert '[Link entfernt]' in output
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


@pytest.mark.parametrize("fraction", ["unbekannt", "unvollstaendig"])
def test_pilot_without_complete_matching_census_no_course_requests(panda, net, fraction):
    u, r = panda
    s = PandaScenario(r, four=False)
    if fraction == "unvollstaendig":
        original = r.functions['core_course_get_enrolled_courses_by_timeline_classification']
        r.functions['core_course_get_enrolled_courses_by_timeline_classification'] = lambda a: (
            {'courses': None} if a['classification'] == 'inprogress' else original(a))
    result = PandaSource(kurs=980099 if fraction == 'unbekannt' else 980011, now=NOW).sync(u)
    assert exit_code(result) == 1
    assert not any(a['methodname'] != 'core_course_get_enrolled_courses_by_timeline_classification'
                   for a in ajax_calls(net.server))
    assert not any(a.path.startswith(('/course/', '/grade/', '/mod/', '/calendar/')) for a in net.server.requests)
    assert not list((u.storage.root/'data').iterdir())
    assert not list((u.storage.root/'state').iterdir())


def _inventory(root):
    return {p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns)
            for name in ('data', 'state', 'abgaben') for p in (root/name).rglob('*') if p.is_file()}


def test_pilot_only_chosen_course_global_calendar_general_repetition_dry_run(panda, net):
    from urllib.parse import parse_qs, urlsplit
    u, r = panda
    s = PandaScenario(r, four=False)
    # Fremden Bestand und Rolleninfo durch einen vollständigen Lauf anlegen.
    assert exit_code(PandaSource(now=NOW).sync(u)) == 0
    foreign = next((u.storage.root/'data').rglob('*__980013'))
    before = {p:(p.read_bytes(), p.stat().st_mtime_ns) for p in foreign.rglob('*') if p.is_file()}
    role = dict(load(u.storage).kurse['980013'])
    route = r.server.routes[('GET', HOST, '/calendar/export_execute.php')]
    def event(uid, titel, category):
        return (f'BEGIN:VEVENT\r\nUID:{uid}@panda.uni-paderborn.de\r\nSUMMARY:{titel}\r\n'
                f'CATEGORIES:{category}\r\nDTSTART:20261108T100000Z\r\nDTEND:20261108T110000Z\r\nEND:VEVENT\r\n').encode()
    route.body = route.body.replace(b'END:VCALENDAR',
        event(93009990, 'Ausgewaehlt', s.kurse[980011]['shortname']) +
        event(93009991, 'FremderKurs', 'Langzeitkurs') +
        event(93009992, 'AllgemeinesEvent', 'site') + b'END:VCALENDAR')
    start = len(net.server.requests)
    quelle = PandaSource(kurs=980011, now=NOW)
    assert exit_code(quelle.sync(fresh_run(u, net))) == 0
    requests = net.server.requests[start:]
    for a in requests:
        if a.path.startswith(('/course/', '/grade/')):
            assert parse_qs(urlsplit(a.path).query)['id'] == ['980011']
    assert all(a['args'].get('courseid', 980011) in (1, 980011) for req in requests if req.path.startswith('/lib/ajax/') for a in json.loads(req.body))
    assert load(u.storage).kurse['980013'] == role
    assert before == {p:(p.read_bytes(), p.stat().st_mtime_ns) for p in before}
    assert set(quelle.confirmed_files) <= {980011}
    texts = '\n'.join(p.read_text() for p in (u.storage.root/'data').rglob('termine.json'))
    assert 'Ausgewaehlt' in texts and 'AllgemeinesEvent' in texts and 'FremderKurs' not in texts
    assert any(a.path.startswith('/calendar/export') for a in requests)
    v = _inventory(u.storage.root)
    dry = fresh_run(u, net)
    dry.dry_run = dry.storage.dry_run = True
    assert exit_code(PandaSource(kurs=980011, now=NOW).sync(dry)) == 0
    assert _inventory(u.storage.root) == v



@pytest.mark.parametrize('url_redirect', [False, True])
def test_cli_pilot_through_productive_bce_to_validated_report(panda, net, monkeypatch, url_redirect):
    from panda_sync import cli
    from panda_sync.output.pilot_report import evaluate
    from panda_sync.net.transport import Transport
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
    monkeypatch.setenv('PANDA_ROOT', str(u.storage.root))
    monkeypatch.setenv('PANDA_LAUF_ID', 'fedcba9876543210')
    monkeypatch.setattr(cli, 'load_credentials', lambda path, register, **kw: u.credentials)
    monkeypatch.setattr(cli, 'Transport', lambda: Transport(net.redirected))
    monkeypatch.setitem(cli.SOURCES, 'panda', lambda kurs: PandaSource(kurs=kurs, now=NOW))
    assert cli.main(['--quelle', 'panda', '--kurs', '980011']) == 0
    logs = [p for p in (u.storage.root/'logs').iterdir()
            if p.stat().st_size and json.loads(p.read_text().splitlines()[0])['lauf'] == 'fedcba9876543210']
    assert len(logs) == 1
    report = evaluate(logs[0], quelle='panda', kurs=980011, run='fedcba9876543210')
    assert report['vollstaendig'] is True
    assert report['requests']['P2'] == 1
    assert report['abgelehnt'] == 0
    assert report['wandzeit_ms'] >= 0
    assert report['modus'] == 'schreibend'
    assert sum(report['requests'].values()) == len(net.server.requests)
    assert not list((u.storage.root/'data').rglob('*__980013'))
    lines = [json.loads(z) for z in logs[0].read_text().splitlines()]
    diagnosis = {k:lines[0][k] for k in ('zeit','lauf','stufe','quelle')}
    diagnosis.update(schritt='netz_body', vergleich='read_error', ids=[980011])
    with_diagnosis = u.storage.root/'diagnose.log'
    with_diagnosis.write_text('\n'.join(json.dumps(z) for z in [*lines[:-1], diagnosis, lines[-1]])+'\n')
    extended = evaluate(with_diagnosis, quelle='panda', kurs=980011)
    assert extended == report
    for extra in ({'methode':'GET'}, {'regel':'P7'}, {'status':200}, {'body':'SyntheticPrivateValue'}):
        with_diagnosis.write_text('\n'.join(json.dumps(z) for z in [*lines[:-1], {**diagnosis, **extra}, lines[-1]])+'\n')
        assert not evaluate(with_diagnosis, quelle='panda', kurs=980011)['vollstaendig']
    for fraction in ('methode','host','regel','quelle','status','dauer_ms','requests','fremdregel','doppelt',
                  'abschluss_fehlt','abschluss_doppelt','abschluss_zaehler','abschluss_ablehnungen'):
        copy_item = json.loads(json.dumps(lines))
        requests = [z for z in copy_item if 'methode' in z and 'dauer_ms' in z]
        if fraction in ('methode','host','regel','quelle','status','dauer_ms'):
            for z in requests: del z[fraction]
        elif fraction == 'requests': copy_item = [z for z in copy_item if 'methode' not in z]
        elif fraction == 'fremdregel': requests[0]['regel'] = 'W1'
        elif fraction == 'doppelt': copy_item.insert(1,dict(requests[0]))
        elif fraction == 'abschluss_fehlt': copy_item = [z for z in copy_item if z.get('schritt') != 'netz_abschluss']
        elif fraction == 'abschluss_doppelt':
            copy_item.insert(-1,dict(next(z for z in copy_item if z.get('schritt') == 'netz_abschluss')))
        elif fraction in ('abschluss_zaehler','abschluss_ablehnungen'):
            next(z for z in copy_item if z.get('schritt') == 'netz_abschluss')['wert' if fraction == 'abschluss_zaehler' else 'anzahl'] += 1
        path = u.storage.root/(fraction+'.log')
        path.write_text('\n'.join(json.dumps(z) for z in copy_item)+'\n')
        assert evaluate(path,quelle='panda',kurs=980011)['vollstaendig'] is False, fraction
    if url_redirect:
        assert any(z.get('schritt') == 'ziel_nur_gelesen' for z in lines)
        assert report['requests']['P5'] == sum(z.get('regel') == 'P5' and 'dauer_ms' in z for z in lines)
        # Derselbe produktive Quellpfad durch die F-Orchestrierung: Erfolg bleibt 0.
        import importlib.util
        from pathlib import Path
        spec = importlib.util.spec_from_file_location('live_check_probe', Path(__file__).resolve().parents[3]/'scripts/runtime/live_check.py')
        runner = importlib.util.module_from_spec(spec); spec.loader.exec_module(runner)
        def source_run(args, root, run):
            monkeypatch.setenv('PANDA_LAUF_ID', run)
            return cli.main(['--quelle','panda','--kurs','980011'])
        monkeypatch.setattr(runner, '_source_run', source_run)
        monkeypatch.chdir(u.storage.root)
        assert runner.main(['--quelle','panda','--kurs','980011']) == 0



def test_pilot_preserves_global_month_progress_for_later_full_run(panda, net, tmp_path):
    from dataclasses import replace
    from panda_sync.storage.storage import Storage
    u, r = panda
    PandaScenario(r, four=False)
    now = datetime(2026,11,10,10,tzinfo=UTC)
    event = {'id': 93008881, 'name': 'Nur im Oktober', 'timestart': 1791626400,
             'timeduration': 0, 'eventtype': 'course', 'modulename': '', 'course': {'id': 980013}}
    r.functions['core_calendar_get_calendar_monthly_view'] = lambda a: {
        'year': a['year'], 'month': a['month'], 'weeks': [{'days': [{'events': [event]}]}]
        if (a['year'],a['month']) == (2026,10) else []}
    assert exit_code(PandaSource(kurs=980011, now=now).sync(u)) == 0
    pilot_progress = load(u.storage).abrufe.get('panda-monatsansicht')
    start = len(net.server.requests)
    assert exit_code(PandaSource(now=now).sync(fresh_run(u, net))) == 0
    calls = [a for req in net.server.requests[start:] if req.path.startswith('/lib/ajax/')
               for a in json.loads(req.body) if a['methodname'] == 'core_calendar_get_calendar_monthly_view']
    assert (2026,10) in {(a['args']['year'],a['args']['month']) for a in calls}
    assert pilot_progress is None
    progress = load(u.storage).abrufe['panda-monatsansicht']
    foreign = next((u.storage.root/'data').rglob('*__980013'))/'termine.json'
    cal_events = json.loads(foreign.read_text())['termine']
    assert any(t['id'] == 'panda:event:93008881' for t in cal_events)
    # Frischer Gesamtlauf ist die unabhängige Bestands-/Quell-ID-Kontrolle.
    control = tmp_path/'kontrolle'
    for name in ('data','state','abgaben'): (control/name).mkdir(parents=True)
    fresh = replace(fresh_run(u,net), storage=Storage(control,u.register,u.log))
    assert exit_code(PandaSource(now=now).sync(fresh)) == 0
    control_events = json.loads((next((control/'data').rglob('*__980013'))/'termine.json').read_text())['termine']
    assert cal_events == control_events
    assert load(fresh.storage).abrufe['panda-monatsansicht'] == progress
    # Ein späterer Pilot darf einen vorhandenen globalen Fortschritt ebenfalls nicht verändern.
    assert exit_code(PandaSource(kurs=980011, now=datetime(2026,11,20,10,tzinfo=UTC)).sync(fresh_run(u,net))) == 0
    assert load(u.storage).abrufe['panda-monatsansicht'] == progress


# Kodierstand, Meldebereich panda:kodierung und Gemeldet-Marke (Plan Medien-zweistufig §4.3a, §7.3; M5, M6)

from datetime import timedelta

from panda_sync.storage import state as status
from panda_sync.media import encoding as kodierung

SINCE = '2026-11-03T09:00:00.000000Z'


def _job_in_state(u, k, kurs, *, cmid=None, copies=()):
    s = load(u.storage)
    s.kodierung[k] = {'eingaben':[k], 'quellinhalt_sha256':'1'*64, 'quellpfad':f'vimp/m{cmid or 1}',
                      'version':{'etag':None,'groesse':1,'last_modified':None}, 'quellidentitaet':None,
                      'spuren':[], 'audio':None, 'dauer':None, 'kurs':kurs, 'cmid':cmid,
                      'kopien':[dict(k) for k in copies], 'seit':SINCE}
    status.save(u.storage, s)


def _service_state(u, *, heartbeat=0, epoch='e'*32, discarded=(), retries=None):
    d = status.newer_service_state()
    d['epoche'] = epoch
    d['herzschlag'] = None if heartbeat is None else status.timestamp(datetime.now(UTC)-timedelta(minutes=heartbeat))
    d['verworfen'] = [{'nr':nr, 'auftrag':f'{nr:016x}', 'kurs':kurs, 'cmid':cmid, 'fehler':error, 'zeit':SINCE}
                      for nr, kurs, cmid, error in discarded]
    d['wiederholungen'] = {f'{nr:016x}':{'nr':nr, 'kurs':kurs, 'cmid':cmid, 'fehler':error, 'anzahl':count,
                                         'zuletzt':SINCE} for nr, kurs, cmid, error, count in (retries or ())}
    d['naechste_nr'] = 1 + max([m[0] for m in discarded] + [m[0] for m in (retries or ())] + [0])
    status.save_service_state(u.storage, d)


def _lines(net, step):
    return [z for z in net.log_lines() if z.get('schritt') == step]


@pytest.fixture
def ku(panda):
    u, _ = panda
    return u


def test_state_line_open_jobs_on_active_service_complete(ku, net):
    _job_in_state(ku, 'a'*16, 980011, cmid=5)
    _job_in_state(ku, 'b'*16, 980013)
    _service_state(ku, heartbeat=1)
    b = kodierung.encoding_state(ku, {980011, 980013})
    assert b == Area('panda:kodierung', AreaStatus.COMPLETE)
    (z,) = _lines(net, 'kodierung_stand')
    assert (z['kennzahl'], z['wert'], z['anzahl'], z['vergleich']) == ('auftraege', 2, 0, 'dienst_aktiv')
    assert z['quelle'] == 'panda'


@pytest.mark.parametrize('heart,expected', [('fehlt', 'kodierdienst_fehlt'), ('ungueltig', 'kodierdienst_fehlt'),
                                           (16, 'kodierdienst_still')])
def test_open_without_active_service_exit_1(ku, net, heart, expected):
    _job_in_state(ku, 'a'*16, 980011)
    if heart == 'ungueltig':
        (ku.storage.root/'state/kodierdienst.json').write_text('{"version": 1}')
    elif heart != 'fehlt':
        _service_state(ku, heartbeat=heart)
    b = kodierung.encoding_state(ku, {980011})
    assert b.status == AreaStatus.INCOMPLETE and b.error == ErrorCode(expected)
    assert exit_code([b]) == 1
    assert _lines(net, 'kodierung_stand')[0]['vergleich'] == expected.replace('kodierdienst', 'dienst')


def test_heartbeat_older_15_min_silent_with_patched_clock(ku, monkeypatch):
    """M11: hängt die Hauptschleife, altert der Herzschlag; nach 15 min meldet der Sync still."""
    _job_in_state(ku, 'a'*16, 980011)
    _service_state(ku, heartbeat=0)
    assert kodierung.encoding_state(ku, {980011}).status == AreaStatus.COMPLETE
    now = datetime.now(UTC)
    monkeypatch.setattr(kodierung, '_now', lambda: now + timedelta(minutes=14))
    assert kodierung.encoding_state(ku, {980011}).status == AreaStatus.COMPLETE
    monkeypatch.setattr(kodierung, '_now', lambda: now + timedelta(minutes=15, seconds=1))
    assert kodierung.encoding_state(ku, {980011}).error == ErrorCode.ENCODING_SERVICE_SILENT


def test_no_open_jobs_complete_without_service(ku, net):
    assert kodierung.encoding_state(ku, {980011}) == Area('panda:kodierung', AreaStatus.COMPLETE)
    assert _lines(net, 'kodierung_stand')[0]['vergleich'] == 'dienst_fehlt'


def test_discarded_message_once_reported_marker_set(ku, net):
    _service_state(ku, discarded=[(1, 980011, 5, 'ffmpeg_timeout'), (2, 980013, None, 'ffmpeg_fehler')],
                 retries=[(3, 980011, 6, 'kodierung_absturz', 2)])
    b = kodierung.encoding_state(ku, {980011, 980013})
    assert b.status == AreaStatus.INCOMPLETE and b.error == ErrorCode.FFMPEG_TIMEOUT
    lines = _lines(net, 'kodierung_meldung')
    assert [(z['stufe'], z['fehler'], z['ids'], z['vergleich']) for z in lines] == [
        ('fehler', 'auftrag_verworfen', [980011, 5], 'ffmpeg_timeout'),
        ('fehler', 'auftrag_verworfen', [980013], 'ffmpeg_fehler'),
        ('warnung', 'auftrag_wiederholung', [980011, 6], 'kodierung_absturz')]
    assert _lines(net, 'kodierung_stand')[0]['anzahl'] == 2
    assert load(ku.storage).kodiermeldungen == {'980011':{'epoche':'e'*32,'nr':3}, '980013':{'epoche':'e'*32,'nr':2}}
    # Nächster Lauf ohne neue Meldung: vollständig, Exit 0.
    assert kodierung.encoding_state(ku, {980011, 980013}) == Area('panda:kodierung', AreaStatus.COMPLETE)
    assert len(_lines(net, 'kodierung_meldung')) == 3


def test_repetition_alone_is_warning_exit_0(ku, net):
    _service_state(ku, retries=[(1, 980011, 6, 'ablage_schreibfehler', 1)])
    b = kodierung.encoding_state(ku, {980011})
    assert b.status == AreaStatus.COMPLETE and exit_code([b]) == 0
    assert _lines(net, 'kodierung_meldung')[0]['stufe'] == 'warnung'


def test_discard_after_evaluation_comes_in_next_run(ku, net):
    _service_state(ku, discarded=[(1, 980011, None, 'ffmpeg_fehler')])
    kodierung.encoding_state(ku, {980011})
    # Der Dienst verwirft zwischen Auswertung und Laufende einen weiteren Auftrag (höhere nr).
    _service_state(ku, discarded=[(1, 980011, None, 'ffmpeg_fehler'), (2, 980011, None, 'video_zu_gross')])
    b = kodierung.encoding_state(ku, {980011})
    assert b.error == ErrorCode.VIDEO_TOO_LARGE and exit_code([b]) == 1
    assert [z['vergleich'] for z in _lines(net, 'kodierung_meldung')] == ['ffmpeg_fehler', 'video_zu_gross']


def test_pilot_reports_only_own_course_and_counts_only_own_jobs(ku, net):
    _job_in_state(ku, 'a'*16, 980013)  # fremder offener Auftrag, Dienst fehlt
    _service_state(ku, heartbeat=None, discarded=[(1, 980013, None, 'ffmpeg_fehler')])
    (ku.storage.root/'state/kodierdienst.json').unlink()
    assert kodierung.encoding_state(ku, {980011}, pilot=True) == Area('panda:kodierung', AreaStatus.COMPLETE)
    assert _lines(net, 'kodierung_stand')[0]['wert'] == 0
    _service_state(ku, heartbeat=0, discarded=[(1, 980013, None, 'ffmpeg_fehler')])
    assert kodierung.encoding_state(ku, {980011}, pilot=True).status == AreaStatus.COMPLETE
    assert load(ku.storage).kodiermeldungen == {}
    # Der nächste Lauf mit Kurs 980013 meldet die Verwerfung.
    assert kodierung.encoding_state(ku, {980011, 980013}).error == ErrorCode.FFMPEG_ERROR
    # Eine Kopie im Pilotkurs zählt als eigener Auftrag.
    _job_in_state(ku, 'c'*16, 980013, copies=[{'ziel':'data/k.mp4','kurs':980011,'cmid':None}])
    kodierung.encoding_state(ku, {980011}, pilot=True)
    assert _lines(net, 'kodierung_stand')[-1]['wert'] == 1


def test_new_epoch_reports_all_reports_the_course_new(ku, net):
    _service_state(ku, discarded=[(1, 980011, None, 'ffmpeg_fehler')])
    kodierung.encoding_state(ku, {980011})
    _service_state(ku, epoch='f'*32, discarded=[(1, 980011, None, 'ffmpeg_fehler')])
    assert kodierung.encoding_state(ku, {980011}).error == ErrorCode.FFMPEG_ERROR
    assert load(ku.storage).kodiermeldungen['980011'] == {'epoche':'f'*32, 'nr':1}


def test_dry_run_reports_marker_byte_identical(ku, net):
    _service_state(ku, discarded=[(1, 980011, None, 'ffmpeg_fehler')])
    status.save(ku.storage, load(ku.storage))
    before = (ku.storage.root/'state/state.json').read_bytes()
    ku.dry_run = ku.storage.dry_run = True
    assert kodierung.encoding_state(ku, {980011}).error == ErrorCode.FFMPEG_ERROR
    assert (ku.storage.root/'state/state.json').read_bytes() == before
    assert len(_lines(net, 'kodierung_stand')) == 1


def test_panda_run_with_open_job_without_service(panda, net):
    """M5/M6 durch B: Standzeile genau einmal, Bereich panda:kodierung, Kursbereich bleibt vollständig."""
    u, r = panda
    PandaScenario(r, four=False)
    _job_in_state(u, 'a'*16, 980011)
    result = PandaSource(now=NOW).sync(u)
    enc = next(b for b in result if b.name == 'panda:kodierung')
    assert enc.error == ErrorCode.ENCODING_SERVICE_MISSING and exit_code(result) == 1
    assert all(b.status == AreaStatus.COMPLETE for b in result if b.name != 'panda:kodierung')
    assert len(_lines(net, 'kodierung_stand')) == 1
    _service_state(u, heartbeat=0)
    assert exit_code(PandaSource(now=NOW).sync(fresh_run(u, net))) == 0
