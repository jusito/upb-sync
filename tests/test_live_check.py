import json
import importlib.util
import os
import shutil
import signal
import time
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('live_check', ROOT/'scripts/runtime/live_check.py')
live_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(live_check)


def test_bericht_startet_weder_netz_noch_secret(tmp_path, monkeypatch, capsys):
    def verboten(*a, **kw): raise AssertionError('Bericht darf keinen Prozess starten')
    monkeypatch.setattr(subprocess, 'Popen', verboten)
    assert live_check.main(['--quelle', 'panda', '--kurs', '980011', '--bericht', str(tmp_path/'fehlt')]) == 1
    assert json.loads(capsys.readouterr().out)['vollstaendig'] is False


@pytest.fixture
def facade(tmp_path):
    (tmp_path/'scripts/runtime').mkdir(parents=True)
    shutil.copy(ROOT/'scripts/runtime/live_check.py', tmp_path/'scripts/runtime/live_check.py')
    (tmp_path/'src').symlink_to(ROOT/'src', target_is_directory=True)
    (tmp_path/'bin').mkdir()
    docker = tmp_path/'bin/panda-start'
    docker.write_text("""#!/usr/bin/env python3
import json, os, signal, sys
from pathlib import Path
p = Path('aufrufe.json')
a = json.loads(p.read_text()) if p.exists() else []
a.append(sys.argv[1:]); p.write_text(json.dumps(a))
print('SynthetischerPrivatnameUndGeheimwert', file=sys.stderr)
print('SynthetischerPrivatnameUndGeheimwert')
if os.environ.get('FAKE_BELEG'):
    import io
    from panda_sync.ausgabe.log import Log
    from panda_sync.ausgabe.pilotbericht import protokolliere_bereiche
    from panda_sync.geheim.register import SecretRegister
    from panda_sync.lauf import Bereich, Zustand
    lauf = os.environ['PANDA_LAUF_ID']
    if os.environ['FAKE_BELEG'] == 'fremd':
        lauf = '0123456789abcdef'
    log = Log.oeffne(Path('logs'), SecretRegister(), streng=True, stderr=io.StringIO(), lauf=lauf)
    log.ereignis(schritt='lauf_start', quelle='panda', ids=[980011], vergleich='schreibend')
    bereiche = [Bereich('panda:'+n, Zustand.VOLLSTAENDIG) for n in (
        'kursliste','kurs:980011','bewertungen:980011','ankuendigungen:980011',
        'termine-ics','termine-monatsansicht','termine-html:980011','kodierung')]
    protokolliere_bereiche(log, 'panda', bereiche)
    log.ereignis(quelle='panda', schritt='kodierung_stand', kennzahl='auftraege', wert=0, anzahl=0,
                 vergleich='dienst_aktiv')
    log.ereignis(quelle='panda', kennzahl='bestaetigte_dateien', wert=0, ids=[980011])
    log.ereignis(quelle='panda', kennzahl='kodierung_ausstehend', wert=0, ids=[980011])
    if os.environ.get('FAKE_DIENSTLOG'):
        # Der laufende Kodierdienst legt während des F-Laufs ein eigenes Log an (Plan Medien-zweistufig §6.4).
        dienst = Log.oeffne(Path('logs'), SecretRegister(), streng=True, stderr=io.StringIO(), praefix='kodierung-')
        dienst.ereignis(schritt='dienst_start')
        dienst.schliessen()
    for regel in ('P1','P2','P3','P4','P8','P9','P10','P11','P13'):
        log.ereignis(quelle='panda', methode='POST' if regel in ('P2','P9','P11') else 'GET',
                     regel=regel, host='panda.uni-paderborn.de', status=200, dauer_ms=0)
    log.netz_abschluss('panda')
    log.ereignis(schritt='lauf_ende', kennzahl='exit_code', wert=0, anzahl=len(bereiche))
    log.schliessen()
code = int(os.environ.get('FAKE_EXIT', '0'))
if code < 0:
    os.kill(os.getpid(), -code)
if os.environ.get('FAKE_WAIT'):
    def stop(n, frame):
        Path('signal.json').write_text(json.dumps(n))
        sys.exit(128+n)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    Path('bereit').touch()
    signal.pause()
sys.exit(code)
""")
    docker.chmod(0o755)
    return tmp_path


def aufruf(root, *args, code=0):
    return subprocess.run([os.sys.executable, str(root/'scripts/runtime/live_check.py'), *args], cwd=root, capture_output=True, text=True,
        env={**os.environ, 'PATH': str(root/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_EXIT': str(code)}, timeout=10)


def test_hilfe_ohne_secret_und_prozess(facade):
    result = aufruf(facade, '--help')
    assert result.returncode == 0 and '--bericht' in result.stdout
    assert not (facade/'aufrufe.json').exists()


@pytest.mark.parametrize('args', [[], ['--quelle','panda'], ['--quelle','paul','--kurs','980011'],
    ['--quelle','panda','--kurs','0'], ['--unbekannt','SynthetischerPrivatnameUndGeheimwert']])
def test_fassade_aufruffehler_4_kein_prozess(facade, args):
    result = aufruf(facade, *args)
    assert result.returncode == 4
    assert 'SynthetischerPrivatnameUndGeheimwert' not in result.stdout+result.stderr
    assert not (facade/'aufrufe.json').exists()


@pytest.mark.parametrize('code,erwartet', [(0,1),(1,1),(4,4),(124,124),(-signal.SIGTERM,143),(-signal.SIGINT,130)])
def test_genau_ein_lauf_exit_und_rohausgabe_verworfen(facade, code, erwartet):
    result = aufruf(facade, '--quelle','panda','--kurs','980011','--dry-run',code=code)
    assert result.returncode == erwartet
    (args,) = json.loads((facade/'aufrufe.json').read_text())
    assert args == ['--quelle','panda','--kurs','980011','--dry-run']
    assert 'SynthetischerPrivatnameUndGeheimwert' not in result.stdout+result.stderr
    assert 'SynthetischerPrivatnameUndGeheimwert' not in ''.join(p.read_text() for p in facade.rglob('*.log'))


def test_paul_a3_fehler_ein_aufruf_kein_neustart(facade):
    result = aufruf(facade, '--quelle', 'paul', code=1)
    assert result.returncode == 1
    (args,) = json.loads((facade/'aufrufe.json').read_text())
    assert args == ['--quelle','paul']



@pytest.mark.parametrize('nummer', [signal.SIGTERM, signal.SIGINT])
def test_fassade_leitet_signal_an_genau_ihr_kind_weiter(facade, nummer):
    prozess = subprocess.Popen([os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--quelle','paul'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=facade,
        env={**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_WAIT': '1'})
    try:
        ende = time.monotonic()+5
        while not (facade/'bereit').exists() and time.monotonic()<ende:
            time.sleep(.01)
        assert (facade/'bereit').exists()
        prozess.send_signal(nummer)
        out, err = prozess.communicate(timeout=5)
        assert prozess.returncode == 128+nummer
        assert json.loads((facade/'signal.json').read_text()) == nummer
        assert len(json.loads((facade/'aufrufe.json').read_text())) == 1
        assert 'SynthetischerPrivatnameUndGeheimwert' not in out+err
    finally:
        if prozess.poll() is None:
            prozess.kill()
        prozess.wait()



@pytest.mark.parametrize('art,erwartet', [('eigen',0), ('fremd',1)])
def test_neues_log_muss_genau_den_eigenen_lauf_belegen(facade, art, erwartet):
    result = subprocess.run([os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--quelle','panda','--kurs','980011'],
        capture_output=True, text=True, timeout=10, cwd=facade,
        env={**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_BELEG': art})
    assert result.returncode == erwartet
    assert json.loads(result.stdout)['vollstaendig'] == (erwartet == 0)
    assert 'SynthetischerPrivatnameUndGeheimwert' not in result.stdout+result.stderr
    assert len(json.loads((facade/'aufrufe.json').read_text())) == 1


def test_vorhandenes_altes_log_keine_bestaetigung_eines_neuen_laufs(facade):
    # Ein früherer erfolgreicher Aufruf hinterlässt ein gültiges Log.
    env = {**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH']}
    args = [os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--quelle','panda','--kurs','980011']
    assert subprocess.run(args, cwd=facade, capture_output=True, env={**env,'FAKE_BELEG':'eigen'}, timeout=10).returncode == 0
    result = subprocess.run(args, cwd=facade, capture_output=True, text=True, env=env, timeout=10)
    assert result.returncode == 1 and json.loads(result.stdout)['vollstaendig'] is False
    assert len(json.loads((facade/'aufrufe.json').read_text())) == 2



def test_reiner_bericht_importiert_keinen_transport_oder_secretlader(tmp_path):
    code = """
import builtins, runpy, sys
original = builtins.__import__
def pruefe(name, *args, **kwargs):
    if name in ('panda_sync.netz.transport','panda_sync.geheim.zugang','panda_sync.cli'):
        raise AssertionError('Unzulaessiger Import')
    return original(name, *args, **kwargs)
builtins.__import__ = pruefe
modul = runpy.run_path(sys.argv[1])
assert modul['main'](['--quelle','panda','--kurs','980011','--bericht',sys.argv[2]]) == 1
"""
    result = subprocess.run([str(Path(os.sys.executable)), '-c', code,
        str(ROOT/'scripts/runtime/live_check.py'), str(tmp_path/'fehlt')],
        capture_output=True, text=True, timeout=10)
    assert result.returncode == 0
    assert result.stderr == ''
    assert json.loads(result.stdout)['vollstaendig'] is False



def test_f_kind_geht_durch_ram_pruefung_vor_requests(facade):
    shutil.copy(ROOT/'scripts/runtime/start_sync.py', facade/'bin/panda-start')
    # Der Image-Shebang ist absichtlich fest; Hosttest startet ihn über den Testinterpreter.
    p = facade/'bin/panda-start'
    p.write_text('#!'+os.sys.executable+'\n'+p.read_text().split('\n',1)[1])
    p.chmod(0o755)
    result = subprocess.run([os.sys.executable, str(facade/'scripts/runtime/live_check.py'),
        '--quelle','panda','--kurs','980011'], capture_output=True, text=True, timeout=10,
        env={**os.environ, 'PATH':str(facade/'bin')+os.pathsep+os.environ['PATH'], 'PANDA_VIDEO_MAX_MIB':'invalid'})
    assert result.returncode == 4
    assert json.loads(result.stdout)['vollstaendig'] is False
    assert not (facade/'aufrufe.json').exists()




def test_signal_waehrend_prozessstart_wird_nach_start_weitergeleitet(tmp_path):
    code = """
import os, runpy, signal, sys
modul = runpy.run_path(sys.argv[1])
class Prozess:
    def __init__(self, *args, **kwargs):
        self.code = 0
        os.kill(os.getpid(), signal.SIGTERM)
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def send_signal(self, n): self.code = -n
    def wait(self): return self.code
modul['subprocess'].Popen = Prozess
sys.exit(modul['main'](['--quelle','paul']))
"""
    result = subprocess.run([str(Path(os.sys.executable)), '-c', code, str(ROOT/'scripts/runtime/live_check.py')],
        capture_output=True, text=True, cwd=tmp_path, timeout=10)
    assert result.returncode == 143
    assert json.loads(result.stdout)['vollstaendig'] is False
    assert result.stderr == ''



def test_neue_dienstlogdatei_aendert_den_f_bericht_nicht(facade):
    """M14: `kodierung-<UTC>.log` passt nicht auf das Logmuster des F-Laufs."""
    env = {**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_BELEG': 'eigen'}
    args = [os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--quelle','panda','--kurs','980011']
    ohne = subprocess.run(args, cwd=facade, capture_output=True, text=True, env=env, timeout=10)
    mit = subprocess.run(args, cwd=facade, capture_output=True, text=True, env={**env, 'FAKE_DIENSTLOG': '1'},
                         timeout=10)
    assert ohne.returncode == mit.returncode == 0
    a, b = json.loads(ohne.stdout), json.loads(mit.stdout)
    for bericht in (a, b):
        del bericht['lauf'], bericht['wandzeit_ms']
    assert a == b and a['vollstaendig'] is True
    assert any(p.name.startswith('kodierung-') for p in (facade/'logs').iterdir())
