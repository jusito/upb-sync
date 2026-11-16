"""Productive CLI in a subprocess, exclusively via loopback transport."""
from helpers.credentials_file import credentials_text
import json,os,secrets,subprocess,sys
import pytest
from upb_sync_core.secret.register import SecretRegister
from sources.test_uni_web_source import F
from helpers.paul_mock import DSF
from helpers.paths import DEADLINE_RULES, TESTS

CODE="""
import os,sys,socket
from datetime import UTC,datetime
from helpers.channel_adapter import _net_block
_net zsperre()
from helpers.testserver import RedirectingTransport
from upb_sync_core.net import transport
original=transport.Transport.__init__
transport.Transport.__init__=lambda self,base=None:original(self,RedirectingTransport(int(os.environ['TESTSERVER_PORT'])))
from upb_sync.sources import paul,uni_web
class Clock(datetime):
    @classmethod
    def now(cls,tz=None):return datetime(2026,10,28,10,tzinfo=UTC)
paul.datetime=uni_web.datetime=Clock
from upb_sync.cli import main
sys.exit(main())
""".replace('_net zsperre','_net_block')


def cli_run(tmp_path,testserver,source,credentials=None):
    root=tmp_path/'ablage'
    for n in ('data','state','config','logs'):(root/n).mkdir(parents=True,exist_ok=True)
    (root/'config/deadline-rules.yaml').write_bytes(DEADLINE_RULES.read_bytes())
    for path,name in [('/zv/3-3/studienorganisation/termine/','termine.html'),('/studium/paul-info/fristen-und-termine','fristen.html')]:testserver.route('GET','www.uni-paderborn.de',path,body=(F/'uniweb'/name).read_bytes())
    credentials=credentials or (secrets.token_urlsafe(24),secrets.token_urlsafe(24))
    file=tmp_path/'uni_credentials';file.write_text(credentials_text(credentials[0], credentials[1]))
    env={**os.environ,'SYNC_ROOT':str(root),'SYNC_CREDENTIALS_FILE':str(file),'TESTSERVER_PORT':str(testserver.port),'PYTHONPATH':str(TESTS)}
    args=['--source',source] if source else []
    r=subprocess.run([sys.executable,'-c',CODE,*args],capture_output=True,env=env,timeout=30)
    return r,root,credentials

@pytest.mark.parametrize('source',['uni-web','paul'])
def test_cli_full_run_and_secret_channels(tmp_path,testserver,paul_mock,source):
    r,root,credentials=cli_run(tmp_path,testserver,source)
    assert r.returncode==0 and not r.stdout
    register=SecretRegister()
    for v in (*credentials,paul_mock.session,paul_mock.token,paul_mock.returnurl,paul_mock.code,paul_mock.session_state,paul_mock.cookie,paul_mock.filetransfer,
              *(x[k] for x in paul_mock.module_rows for k in ('blob','third'))):register.remember(v)
    assert not register.contains(r.stdout+r.stderr)
    for p in root.rglob('*'):
        assert not register.contains(str(p.relative_to(root)))
        if p.is_file():assert not register.contains(p.read_bytes())
    assert list((root/'data').rglob('*.json'))
    assert all('url' not in t for f in (root/'data').rglob('*.json') for t in json.loads(f.read_text())['events'])
    from urllib.parse import urlsplit,parse_qs
    if source=='uni-web':assert [urlsplit(a.path).path for a in testserver.requests]==['/zv/3-3/studienorganisation/termine/','/studium/paul-info/fristen-und-termine']
    else:
        assert len(testserver.requests)==25  # 7 login + 2 lists + C4 + 6*(C5,C7) + C10 + 2*C11 (plan paul-modules).
        assert sum(a.method=='POST' and a.host==DSF for a in testserver.requests)==1
        assert sum(parse_qs(urlsplit(a.path).query).get('PRGNAME')==['EXAMREGISTRATION'] for a in testserver.requests)==2
        # L-MOD3 round 2: a PAUL-only run (no PANDA course in the manifest) writes general/modules.md too
        assert 'Keine PANDA-Kurse dieses Semesters im Bestand' in next((root/'data').glob('*/general/modules.md')).read_text()
    logs=[json.loads(z) for p in (root / 'logs').glob("*.log") for z in p.read_text().splitlines()]
    request_rules=[z['rule'] for z in logs if 'status' in z]
    assert request_rules==(['W1','W2'] if source=='uni-web' else ['A1','A2','A3','A4','C1','C2','C2','C3','C3','C4']+['C5','C7']*6+['C10','C11','C11'])
    assert not any(z.get('error') in ('policy_forbidden','policy_no_rule','internal_error') for z in logs)


def test_login_abort_prevents_subsequent_w1(tmp_path,testserver,paul_mock):
    # PANDA is deliberately skipped in the all-sources run; PAUL and Uni-Web stay productive.
    code=CODE.replace('from upb_sync.cli import main','from upb_sync import cli\ncli.SOURCES.pop("panda")\nfrom upb_sync.cli import main')
    from unittest.mock import patch
    paul_mock.a3_status=200
    with patch(__name__+'.CODE',code):r,root,_=cli_run(tmp_path,testserver,None)
    assert r.returncode==1 and b'login_failed' in r.stderr
    assert not any(a.host=='www.uni-paderborn.de' for a in testserver.requests)
    assert b'run_halted' in r.stderr and b'source=uni-web' in r.stderr



@pytest.mark.parametrize('source', ['uni-web','paul'])
def test_productive_report_discards_damaged_request_evidence(tmp_path,testserver,paul_mock,source):
    from upb_sync_core.output.pilot_report import evaluate
    r,root,_ = cli_run(tmp_path,testserver,source)
    assert r.returncode == 0
    (log,) = (root / 'logs').glob("*.log")
    report = evaluate(log,source=source)
    assert report['complete'] is True
    assert sum(report['requests'].values()) == len(testserver.requests)
    original = [json.loads(z) for z in log.read_text().splitlines()]
    diagnosis = {k:original[0][k] for k in ('time','run','level','source')}
    diagnosis.update(step='net_head', comparison='connect_error', ids=[])
    with_diagnosis = tmp_path/'diagnose.log'
    with_diagnosis.write_text('\n'.join(json.dumps(z) for z in [*original[:-1], diagnosis, original[-1]])+'\n')
    assert evaluate(with_diagnosis, source=source) == report
    for extra in ({'method':'GET'}, {'rule':'W1'}, {'status':200}, {'body':'SyntheticPrivateValue'}):
        with_diagnosis.write_text('\n'.join(json.dumps(z) for z in [*original[:-1], {**diagnosis, **extra}, original[-1]])+'\n')
        assert not evaluate(with_diagnosis, source=source)['complete']
    for fraction in ('method','host','rule','source','status','duration_ms','requests','fremdregel','doppelt','abschluss_fehlt','abschluss_doppelt','abschluss_zaehler','abschluss_ablehnungen'):
        lines = json.loads(json.dumps(original))
        requests = [z for z in lines if 'duration_ms' in z and 'method' in z]
        if fraction in ('method','host','rule','source','status','duration_ms'):
            for z in requests: del z[fraction]
        elif fraction == 'requests': lines = [z for z in lines if 'method' not in z]
        elif fraction == 'fremdregel': requests[0]['rule'] = 'A3' if source == 'uni-web' else 'W1'
        elif fraction == 'doppelt': lines.insert(1,dict(requests[0]))
        elif fraction == 'abschluss_fehlt': lines = [z for z in lines if z.get('step') != 'net_completion']
        elif fraction == 'abschluss_doppelt':
            completion = next((z for z in lines if z.get('step') == 'net_completion'), None)
            if completion: lines.insert(-1,dict(completion))
        elif fraction in ('abschluss_zaehler','abschluss_ablehnungen'):
            for z in lines:
                if z.get('step') == 'net_completion': z['value' if fraction == 'abschluss_zaehler' else 'count'] += 1
        copy_item = tmp_path/(fraction+'.log')
        copy_item.write_text('\n'.join(json.dumps(z) for z in lines)+'\n')
        assert evaluate(copy_item,source=source)['complete'] is False, fraction


@pytest.mark.parametrize('source,prefixes', [('paul', ('paul_exams_', 'paul_sessions_')), ('uni-web', ('uniweb_rows',))])
def test_metric_names_ec12(tmp_path, testserver, paul_mock, source, prefixes):
    """Plan english-contracts EC12: metric names from §3.6; Subsource values stay (state, package 4)."""
    from upb_sync_core.events.model import Subsource
    r, root, _ = cli_run(tmp_path, testserver, source)
    assert r.returncode == 0
    metrics = {z['metric'] for p in (root / 'logs').glob("*.log") for z in map(json.loads, p.read_text().splitlines())
               if 'metric' in z}
    assert all(any(m.startswith(p) for m in metrics) for p in prefixes)
    assert not any(m.startswith(('paul_pruefungen', 'paul_sitzungen', 'uniweb_zeilen')) for m in metrics)
    assert (Subsource.PANDA_MONTH_VIEW, Subsource.PAUL_EXAMS) == ('panda-month-view', 'paul-exams')


def test_panda_refusal_ends_with_3_without_paul_login_sch12(tmp_path,testserver,paul_mock):
    """SCH12 (plan scheduler §5.2): PANDA refuses at P2; PAUL sends no A1-A3; Uni-Web halts like after every abort
    (D35); exit 3, recorded in runs."""
    from helpers.panda_routes import PandaRoutes,PANDA
    from helpers.testserver import Route
    routes=PandaRoutes(testserver)
    routes.login_reply=Route(status=303,header={'Location':PANDA+'/login/index.php?loginredirect=1'})
    r,root,_=cli_run(tmp_path,testserver,None)
    assert r.returncode==3, r.stderr
    assert b'error=login_refused' in r.stderr
    hosts=[a.host for a in testserver.requests]
    assert hosts==['panda.uni-paderborn.de']*2
    state=json.loads((root/'state'/'state.json').read_text())
    assert state['runs'][-1]['exit_code']==3
    logs=[json.loads(z) for p in (root/'logs').glob('*.log') for z in p.read_text().splitlines()]
    assert [z['value'] for z in logs if z.get('step')=='run_end']==[3]
