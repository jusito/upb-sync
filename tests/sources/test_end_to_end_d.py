"""Produktive CLI im Unterprozess, ausschließlich über Loopback-Transport."""
import json,os,secrets,subprocess,sys
from pathlib import Path
import pytest
from panda_sync.secret.register import SecretRegister
from sources.test_uni_web_source import F
from helpers.paul_mock import DSF

CODE="""
import os,sys,socket
from datetime import UTC,datetime
from helpers.channel_adapter import _net_block
_net zsperre()
from helpers.testserver import RedirectingTransport
from panda_sync.net import transport
original=transport.Transport.__init__
transport.Transport.__init__=lambda self,base=None:original(self,RedirectingTransport(int(os.environ['TESTSERVER_PORT'])))
from panda_sync.sources import paul,uni_web
class Clock(datetime):
    @classmethod
    def now(cls,tz=None):return datetime(2026,10,28,10,tzinfo=UTC)
paul.datetime=uni_web.datetime=Clock
from panda_sync.cli import main
sys.exit(main())
""".replace('_net zsperre','_net_block')


def cli_run(tmp_path,testserver,quelle,dry=False,credentials=None):
    root=tmp_path/'ablage'
    for n in ('data','state','config','abgaben','logs'):(root/n).mkdir(parents=True,exist_ok=True)
    (root/'config/fristen-regeln.yaml').write_bytes((Path(__file__).parents[2]/'config/fristen-regeln.yaml').read_bytes())
    for path,name in [('/zv/3-3/studienorganisation/termine/','termine.html'),('/studium/paul-info/fristen-und-termine','fristen.html')]:testserver.route('GET','www.uni-paderborn.de',path,body=(F/'uniweb'/name).read_bytes())
    credentials=credentials or (secrets.token_urlsafe(24),secrets.token_urlsafe(24))
    file=tmp_path/'uni_zugang';file.write_text('benutzer='+credentials[0]+'\npasswort='+credentials[1]+'\n')
    env={**os.environ,'PANDA_ROOT':str(root),'PANDA_ZUGANG_DATEI':str(file),'TESTSERVER_PORT':str(testserver.port),'PYTHONPATH':str(Path(__file__).parents[1])}
    args=['--quelle',quelle] if quelle else []
    if dry:args.append('--dry-run')
    r=subprocess.run([sys.executable,'-c',CODE,*args],capture_output=True,env=env,timeout=30)
    return r,root,credentials

@pytest.mark.parametrize('quelle',['uni-web','paul'])
@pytest.mark.parametrize('dry',[False,True])
def test_cli_full_run_and_secret_channels(tmp_path,testserver,paul_mock,quelle,dry):
    r,root,credentials=cli_run(tmp_path,testserver,quelle,dry)
    assert r.returncode==0 and not r.stdout
    register=SecretRegister()
    for v in (*credentials,paul_mock.session,paul_mock.token,paul_mock.returnurl,paul_mock.code,paul_mock.session_state,paul_mock.cookie,paul_mock.filetransfer):register.remember(v)
    assert not register.contains(r.stdout+r.stderr)
    for p in root.rglob('*'):
        assert not register.contains(str(p.relative_to(root)))
        if p.is_file():assert not register.contains(p.read_bytes())
    if dry:assert not list((root/'data').rglob('*.json')) and not list((root/'state').rglob('*.json'))
    else:
        assert list((root/'data').rglob('*.json'))
        assert all('url' not in t for f in (root/'data').rglob('*.json') for t in json.loads(f.read_text())['termine'])
    from urllib.parse import urlsplit,parse_qs
    if quelle=='uni-web':assert [urlsplit(a.path).path for a in testserver.requests]==['/zv/3-3/studienorganisation/termine/','/studium/paul-info/fristen-und-termine']
    else:
        assert len(testserver.requests)==22  # 7 Login + 2 Listen + C4 + 6*(C5,C7).
        assert sum(a.method=='POST' and a.host==DSF for a in testserver.requests)==1
        assert sum(parse_qs(urlsplit(a.path).query).get('PRGNAME')==['EXAMREGISTRATION'] for a in testserver.requests)==2
    logs=[json.loads(z) for p in (root/'logs').iterdir() for z in p.read_text().splitlines()]
    request_rules=[z['regel'] for z in logs if 'status' in z]
    assert request_rules==(['W1','W2'] if quelle=='uni-web' else ['A1','A2','A3','A4','C1','C2','C2','C3','C3','C4']+['C5','C7']*6)
    assert not any(z.get('fehler') in ('policy_verboten','policy_keine_regel','interner_fehler') for z in logs)


def test_login_abort_prevents_subsequent_w1(tmp_path,testserver,paul_mock):
    # PANDA im Gesamtquellenlauf wird gezielt übersprungen; PAUL und Uni-Web bleiben produktiv.
    code=CODE.replace('from panda_sync.cli import main','from panda_sync import cli\ncli.SOURCES.pop("panda")\nfrom panda_sync.cli import main')
    from unittest.mock import patch
    paul_mock.a3_status=200
    with patch(__name__+'.CODE',code):r,root,_=cli_run(tmp_path,testserver,None)
    assert r.returncode==1 and b'login_fehlgeschlagen' in r.stderr
    assert not any(a.host=='www.uni-paderborn.de' for a in testserver.requests)
    assert b'lauf_abgebrochen' in r.stderr and b'quelle=uni-web' in r.stderr



@pytest.mark.parametrize('quelle', ['uni-web','paul'])
def test_productive_report_discards_damaged_request_evidence(tmp_path,testserver,paul_mock,quelle):
    from panda_sync.output.pilot_report import evaluate
    r,root,_ = cli_run(tmp_path,testserver,quelle)
    assert r.returncode == 0
    (log,) = (root/'logs').iterdir()
    report = evaluate(log,quelle=quelle)
    assert report['vollstaendig'] is True
    assert sum(report['requests'].values()) == len(testserver.requests)
    original = [json.loads(z) for z in log.read_text().splitlines()]
    diagnosis = {k:original[0][k] for k in ('zeit','lauf','stufe','quelle')}
    diagnosis.update(schritt='netz_kopf', vergleich='connect_error', ids=[])
    with_diagnosis = tmp_path/'diagnose.log'
    with_diagnosis.write_text('\n'.join(json.dumps(z) for z in [*original[:-1], diagnosis, original[-1]])+'\n')
    assert evaluate(with_diagnosis, quelle=quelle) == report
    for extra in ({'methode':'GET'}, {'regel':'W1'}, {'status':200}, {'body':'SyntheticPrivateValue'}):
        with_diagnosis.write_text('\n'.join(json.dumps(z) for z in [*original[:-1], {**diagnosis, **extra}, original[-1]])+'\n')
        assert not evaluate(with_diagnosis, quelle=quelle)['vollstaendig']
    for fraction in ('methode','host','regel','quelle','status','dauer_ms','requests','fremdregel','doppelt','abschluss_fehlt','abschluss_doppelt','abschluss_zaehler','abschluss_ablehnungen'):
        lines = json.loads(json.dumps(original))
        requests = [z for z in lines if 'dauer_ms' in z and 'methode' in z]
        if fraction in ('methode','host','regel','quelle','status','dauer_ms'):
            for z in requests: del z[fraction]
        elif fraction == 'requests': lines = [z for z in lines if 'methode' not in z]
        elif fraction == 'fremdregel': requests[0]['regel'] = 'A3' if quelle == 'uni-web' else 'W1'
        elif fraction == 'doppelt': lines.insert(1,dict(requests[0]))
        elif fraction == 'abschluss_fehlt': lines = [z for z in lines if z.get('schritt') != 'netz_abschluss']
        elif fraction == 'abschluss_doppelt':
            completion = next((z for z in lines if z.get('schritt') == 'netz_abschluss'), None)
            if completion: lines.insert(-1,dict(completion))
        elif fraction in ('abschluss_zaehler','abschluss_ablehnungen'):
            for z in lines:
                if z.get('schritt') == 'netz_abschluss': z['wert' if fraction == 'abschluss_zaehler' else 'anzahl'] += 1
        copy_item = tmp_path/(fraction+'.log')
        copy_item.write_text('\n'.join(json.dumps(z) for z in lines)+'\n')
        assert evaluate(copy_item,quelle=quelle)['vollstaendig'] is False, fraction
