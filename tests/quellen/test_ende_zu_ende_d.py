"""Produktive CLI im Unterprozess, ausschließlich über Loopback-Transport."""
import json,os,secrets,subprocess,sys
from pathlib import Path
import pytest
from panda_sync.geheim.register import SecretRegister
from quellen.test_uni_web_quelle import F
from hilfen.paul_mock import DSF

CODE="""
import os,sys,socket
from datetime import UTC,datetime
from hilfen.kanal_adapter import _netzsperre
_net zsperre()
from hilfen.testserver import UmbiegenderTransport
from panda_sync.netz import transport
original=transport.Transport.__init__
transport.Transport.__init__=lambda self,basis=None:original(self,UmbiegenderTransport(int(os.environ['TESTSERVER_PORT'])))
from panda_sync.quellen import paul,uni_web
class Uhr(datetime):
    @classmethod
    def now(cls,tz=None):return datetime(2026,10,28,10,tzinfo=UTC)
paul.datetime=uni_web.datetime=Uhr
from panda_sync.cli import main
sys.exit(main())
""".replace('_net zsperre','_netzsperre')


def cli_lauf(tmp_path,testserver,quelle,dry=False,zugang=None):
    root=tmp_path/'ablage'
    for n in ('data','state','config','abgaben','logs'):(root/n).mkdir(parents=True,exist_ok=True)
    (root/'config/fristen-regeln.yaml').write_bytes((Path(__file__).parents[2]/'config/fristen-regeln.yaml').read_bytes())
    for path,name in [('/zv/3-3/studienorganisation/termine/','termine.html'),('/studium/paul-info/fristen-und-termine','fristen.html')]:testserver.route('GET','www.uni-paderborn.de',path,body=(F/'uniweb'/name).read_bytes())
    zugang=zugang or (secrets.token_urlsafe(24),secrets.token_urlsafe(24))
    datei=tmp_path/'uni_zugang';datei.write_text('benutzer='+zugang[0]+'\npasswort='+zugang[1]+'\n')
    env={**os.environ,'PANDA_ROOT':str(root),'PANDA_ZUGANG_DATEI':str(datei),'TESTSERVER_PORT':str(testserver.port),'PYTHONPATH':str(Path(__file__).parents[1])}
    args=['--quelle',quelle] if quelle else []
    if dry:args.append('--dry-run')
    r=subprocess.run([sys.executable,'-c',CODE,*args],capture_output=True,env=env,timeout=30)
    return r,root,zugang

@pytest.mark.parametrize('quelle',['uni-web','paul'])
@pytest.mark.parametrize('dry',[False,True])
def test_cli_ganzlauf_und_secretkanäle(tmp_path,testserver,paul_mock,quelle,dry):
    r,root,zugang=cli_lauf(tmp_path,testserver,quelle,dry)
    assert r.returncode==0 and not r.stdout
    register=SecretRegister()
    for v in (*zugang,paul_mock.session,paul_mock.token,paul_mock.returnurl,paul_mock.code,paul_mock.session_state,paul_mock.cookie,paul_mock.filetransfer):register.merke(v)
    assert not register.enthaelt(r.stdout+r.stderr)
    for p in root.rglob('*'):
        assert not register.enthaelt(str(p.relative_to(root)))
        if p.is_file():assert not register.enthaelt(p.read_bytes())
    if dry:assert not list((root/'data').rglob('*.json')) and not list((root/'state').rglob('*.json'))
    else:
        assert list((root/'data').rglob('*.json'))
        assert all('url' not in t for f in (root/'data').rglob('*.json') for t in json.loads(f.read_text())['termine'])
    from urllib.parse import urlsplit,parse_qs
    if quelle=='uni-web':assert [urlsplit(a.pfad).path for a in testserver.anfragen]==['/zv/3-3/studienorganisation/termine/','/studium/paul-info/fristen-und-termine']
    else:
        assert len(testserver.anfragen)==22  # 7 Login + 2 Listen + C4 + 6*(C5,C7).
        assert sum(a.methode=='POST' and a.host==DSF for a in testserver.anfragen)==1
        assert sum(parse_qs(urlsplit(a.pfad).query).get('PRGNAME')==['EXAMREGISTRATION'] for a in testserver.anfragen)==2
    logs=[json.loads(z) for p in (root/'logs').iterdir() for z in p.read_text().splitlines()]
    requestregeln=[z['regel'] for z in logs if 'status' in z]
    assert requestregeln==(['W1','W2'] if quelle=='uni-web' else ['A1','A2','A3','A4','C1','C2','C2','C3','C3','C4']+['C5','C7']*6)
    assert not any(z.get('fehler') in ('policy_verboten','policy_keine_regel','interner_fehler') for z in logs)


def test_loginabbruch_verhindert_nachfolgendes_w1(tmp_path,testserver,paul_mock):
    # PANDA im Gesamtquellenlauf wird gezielt übersprungen; PAUL und Uni-Web bleiben produktiv.
    code=CODE.replace('from panda_sync.cli import main','from panda_sync import cli\ncli.QUELLEN.pop("panda")\nfrom panda_sync.cli import main')
    from unittest.mock import patch
    paul_mock.a3_status=200
    with patch(__name__+'.CODE',code):r,root,_=cli_lauf(tmp_path,testserver,None)
    assert r.returncode==1 and b'login_fehlgeschlagen' in r.stderr
    assert not any(a.host=='www.uni-paderborn.de' for a in testserver.anfragen)
    assert b'lauf_abgebrochen' in r.stderr and b'quelle=uni-web' in r.stderr



@pytest.mark.parametrize('quelle', ['uni-web','paul'])
def test_produktiver_bericht_verwirft_beschaedigte_requestbelege(tmp_path,testserver,paul_mock,quelle):
    from panda_sync.ausgabe.pilotbericht import auswerten
    r,root,_ = cli_lauf(tmp_path,testserver,quelle)
    assert r.returncode == 0
    (log,) = (root/'logs').iterdir()
    bericht = auswerten(log,quelle=quelle)
    assert bericht['vollstaendig'] is True
    assert sum(bericht['requests'].values()) == len(testserver.anfragen)
    original = [json.loads(z) for z in log.read_text().splitlines()]
    diagnose = {k:original[0][k] for k in ('zeit','lauf','stufe','quelle')}
    diagnose.update(schritt='netz_kopf', vergleich='connect_error', ids=[])
    mit_diagnose = tmp_path/'diagnose.log'
    mit_diagnose.write_text('\n'.join(json.dumps(z) for z in [*original[:-1], diagnose, original[-1]])+'\n')
    assert auswerten(mit_diagnose, quelle=quelle) == bericht
    for zusatz in ({'methode':'GET'}, {'regel':'W1'}, {'status':200}, {'body':'SyntheticPrivateValue'}):
        mit_diagnose.write_text('\n'.join(json.dumps(z) for z in [*original[:-1], {**diagnose, **zusatz}, original[-1]])+'\n')
        assert not auswerten(mit_diagnose, quelle=quelle)['vollstaendig']
    for bruch in ('methode','host','regel','quelle','status','dauer_ms','requests','fremdregel','doppelt','abschluss_fehlt','abschluss_doppelt','abschluss_zaehler','abschluss_ablehnungen'):
        zeilen = json.loads(json.dumps(original))
        requests = [z for z in zeilen if 'dauer_ms' in z and 'methode' in z]
        if bruch in ('methode','host','regel','quelle','status','dauer_ms'):
            for z in requests: del z[bruch]
        elif bruch == 'requests': zeilen = [z for z in zeilen if 'methode' not in z]
        elif bruch == 'fremdregel': requests[0]['regel'] = 'A3' if quelle == 'uni-web' else 'W1'
        elif bruch == 'doppelt': zeilen.insert(1,dict(requests[0]))
        elif bruch == 'abschluss_fehlt': zeilen = [z for z in zeilen if z.get('schritt') != 'netz_abschluss']
        elif bruch == 'abschluss_doppelt':
            abschluss = next((z for z in zeilen if z.get('schritt') == 'netz_abschluss'), None)
            if abschluss: zeilen.insert(-1,dict(abschluss))
        elif bruch in ('abschluss_zaehler','abschluss_ablehnungen'):
            for z in zeilen:
                if z.get('schritt') == 'netz_abschluss': z['wert' if bruch == 'abschluss_zaehler' else 'anzahl'] += 1
        kopie = tmp_path/(bruch+'.log')
        kopie.write_text('\n'.join(json.dumps(z) for z in zeilen)+'\n')
        assert auswerten(kopie,quelle=quelle)['vollstaendig'] is False, bruch
