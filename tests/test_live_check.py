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


def test_report_starts_neither_net_nor_secret(tmp_path, monkeypatch, capsys):
    def forbidden(*a, **kw): raise AssertionError('Bericht darf keinen Prozess starten')
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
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
    from panda_sync.output.log import Log
    from panda_sync.output.pilot_report import log_areas
    from panda_sync.secret.register import SecretRegister
    from panda_sync.run import Area, AreaStatus
    run = os.environ['PANDA_LAUF_ID']
    if os.environ['FAKE_BELEG'] == 'fremd':
        run = '0123456789abcdef'
    log = Log.open_in(Path('logs'), SecretRegister(), strict=True, stderr=io.StringIO(), run=run)
    log.event(schritt='lauf_start', quelle='panda', ids=[980011], vergleich='schreibend')
    areas = [Area('panda:'+n, AreaStatus.COMPLETE) for n in (
        'kursliste','kurs:980011','bewertungen:980011','ankuendigungen:980011',
        'termine-ics','termine-monatsansicht','termine-html:980011','kodierung')]
    log_areas(log, 'panda', areas)
    log.event(quelle='panda', schritt='kodierung_stand', kennzahl='auftraege', wert=0, anzahl=0,
                 vergleich='dienst_aktiv')
    log.event(quelle='panda', kennzahl='bestaetigte_dateien', wert=0, ids=[980011])
    log.event(quelle='panda', kennzahl='kodierung_ausstehend', wert=0, ids=[980011])
    if os.environ.get('FAKE_DIENSTLOG'):
        # Der laufende Kodierdienst legt während des F-Laufs ein eigenes Log an (Plan Medien-zweistufig §6.4).
        service = Log.open_in(Path('logs'), SecretRegister(), strict=True, stderr=io.StringIO(), prefix='kodierung-')
        service.event(schritt='dienst_start')
        service.close()
    for rule in ('P1','P2','P3','P4','P8','P9','P10','P11','P13'):
        log.event(quelle='panda', methode='POST' if rule in ('P2','P9','P11') else 'GET',
                     regel=rule, host='panda.uni-paderborn.de', status=200, dauer_ms=0)
    log.net_completion('panda')
    log.event(schritt='lauf_ende', kennzahl='exit_code', wert=0, anzahl=len(areas))
    log.close()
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


def call(root, *args, code=0):
    return subprocess.run([os.sys.executable, str(root/'scripts/runtime/live_check.py'), *args], cwd=root, capture_output=True, text=True,
        env={**os.environ, 'PATH': str(root/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_EXIT': str(code)}, timeout=10)


def test_help_without_secret_and_process(facade):
    result = call(facade, '--help')
    assert result.returncode == 0 and '--bericht' in result.stdout
    assert not (facade/'aufrufe.json').exists()


@pytest.mark.parametrize('args', [[], ['--quelle','panda'], ['--quelle','paul','--kurs','980011'],
    ['--quelle','panda','--kurs','0'], ['--unbekannt','SynthetischerPrivatnameUndGeheimwert']])
def test_facade_call_error_4_no_process(facade, args):
    result = call(facade, *args)
    assert result.returncode == 4
    assert 'SynthetischerPrivatnameUndGeheimwert' not in result.stdout+result.stderr
    assert not (facade/'aufrufe.json').exists()


@pytest.mark.parametrize('code,expected', [(0,1),(1,1),(4,4),(124,124),(-signal.SIGTERM,143),(-signal.SIGINT,130)])
def test_exactly_one_run_exit_and_raw_output_discarded(facade, code, expected):
    result = call(facade, '--quelle','panda','--kurs','980011','--dry-run',code=code)
    assert result.returncode == expected
    (args,) = json.loads((facade/'aufrufe.json').read_text())
    assert args == ['--quelle','panda','--kurs','980011','--dry-run']
    assert 'SynthetischerPrivatnameUndGeheimwert' not in result.stdout+result.stderr
    assert 'SynthetischerPrivatnameUndGeheimwert' not in ''.join(p.read_text() for p in facade.rglob('*.log'))


def test_paul_a3_error_one_call_no_restart(facade):
    result = call(facade, '--quelle', 'paul', code=1)
    assert result.returncode == 1
    (args,) = json.loads((facade/'aufrufe.json').read_text())
    assert args == ['--quelle','paul']



@pytest.mark.parametrize('number', [signal.SIGTERM, signal.SIGINT])
def test_facade_forwards_signal_to_exactly_its_child(facade, number):
    process = subprocess.Popen([os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--quelle','paul'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=facade,
        env={**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_WAIT': '1'})
    try:
        finish = time.monotonic()+5
        while not (facade/'bereit').exists() and time.monotonic()<finish:
            time.sleep(.01)
        assert (facade/'bereit').exists()
        process.send_signal(number)
        out, err = process.communicate(timeout=5)
        assert process.returncode == 128+number
        assert json.loads((facade/'signal.json').read_text()) == number
        assert len(json.loads((facade/'aufrufe.json').read_text())) == 1
        assert 'SynthetischerPrivatnameUndGeheimwert' not in out+err
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()



@pytest.mark.parametrize('kind,expected', [('eigen',0), ('fremd',1)])
def test_new_log_must_prove_exactly_own_run(facade, kind, expected):
    result = subprocess.run([os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--quelle','panda','--kurs','980011'],
        capture_output=True, text=True, timeout=10, cwd=facade,
        env={**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_BELEG': kind})
    assert result.returncode == expected
    assert json.loads(result.stdout)['vollstaendig'] == (expected == 0)
    assert 'SynthetischerPrivatnameUndGeheimwert' not in result.stdout+result.stderr
    assert len(json.loads((facade/'aufrufe.json').read_text())) == 1


def test_present_old_log_no_confirmation_of_new_run(facade):
    # An earlier successful call leaves a valid log.
    env = {**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH']}
    args = [os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--quelle','panda','--kurs','980011']
    assert subprocess.run(args, cwd=facade, capture_output=True, env={**env,'FAKE_BELEG':'eigen'}, timeout=10).returncode == 0
    result = subprocess.run(args, cwd=facade, capture_output=True, text=True, env=env, timeout=10)
    assert result.returncode == 1 and json.loads(result.stdout)['vollstaendig'] is False
    assert len(json.loads((facade/'aufrufe.json').read_text())) == 2



def test_pure_report_imported_no_transport_or_secret_loader(tmp_path):
    code = """
import builtins, runpy, sys
original = builtins.__import__
def check(name, *args, **kwargs):
    if name in ('panda_sync.net.transport','panda_sync.secret.credentials','panda_sync.cli'):
        raise AssertionError('Unzulaessiger Import')
    return original(name, *args, **kwargs)
builtins.__import__ = check
module_name = runpy.run_path(sys.argv[1])
assert module_name['main'](['--quelle','panda','--kurs','980011','--bericht',sys.argv[2]]) == 1
"""
    result = subprocess.run([str(Path(os.sys.executable)), '-c', code,
        str(ROOT/'scripts/runtime/live_check.py'), str(tmp_path/'fehlt')],
        capture_output=True, text=True, timeout=10)
    assert result.returncode == 0
    assert result.stderr == ''
    assert json.loads(result.stdout)['vollstaendig'] is False



def test_f_child_goes_through_ram_check_before_requests(facade):
    shutil.copy(ROOT/'scripts/runtime/start_sync.py', facade/'bin/panda-start')
    # The image shebang is fixed on purpose; the host test starts it via the test interpreter.
    p = facade/'bin/panda-start'
    p.write_text('#!'+os.sys.executable+'\n'+p.read_text().split('\n',1)[1])
    p.chmod(0o755)
    result = subprocess.run([os.sys.executable, str(facade/'scripts/runtime/live_check.py'),
        '--quelle','panda','--kurs','980011'], capture_output=True, text=True, timeout=10,
        env={**os.environ, 'PATH':str(facade/'bin')+os.pathsep+os.environ['PATH'], 'PANDA_VIDEO_MAX_MIB':'invalid'})
    assert result.returncode == 4
    assert json.loads(result.stdout)['vollstaendig'] is False
    assert not (facade/'aufrufe.json').exists()




def test_signal_during_process_start_is_after_start_forwarded(tmp_path):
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



def test_new_service_log_file_changes_the_f_report_not(facade):
    """M14: `kodierung-<UTC>.log` does not match the log pattern of the F run."""
    env = {**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_BELEG': 'eigen'}
    args = [os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--quelle','panda','--kurs','980011']
    without = subprocess.run(args, cwd=facade, capture_output=True, text=True, env=env, timeout=10)
    using = subprocess.run(args, cwd=facade, capture_output=True, text=True, env={**env, 'FAKE_DIENSTLOG': '1'},
                         timeout=10)
    assert without.returncode == using.returncode == 0
    a, b = json.loads(without.stdout), json.loads(using.stdout)
    for report in (a, b):
        del report['lauf'], report['wandzeit_ms']
    assert a == b and a['vollstaendig'] is True
    assert any(p.name.startswith('kodierung-') for p in (facade/'logs').iterdir())
