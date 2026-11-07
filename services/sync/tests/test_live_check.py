import json
import importlib.util
import os
import shutil
import signal
import time
import subprocess
from pathlib import Path

import pytest

from helpers.paths import SYNC_SCRIPTS
_spec = importlib.util.spec_from_file_location('live_check', SYNC_SCRIPTS/'live_check.py')
live_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(live_check)


def test_report_starts_neither_net_nor_secret(tmp_path, monkeypatch, capsys):
    def forbidden(*a, **kw): raise AssertionError('Bericht darf keinen Prozess starten')
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    assert live_check.main(['--source', 'panda', '--course', '980011', '--report', str(tmp_path/'missing')]) == 1
    assert json.loads(capsys.readouterr().out)['complete'] is False


@pytest.fixture
def facade(tmp_path):
    (tmp_path/'scripts/runtime').mkdir(parents=True)
    shutil.copy(SYNC_SCRIPTS/'live_check.py', tmp_path/'scripts/runtime/live_check.py')
    (tmp_path/'bin').mkdir()
    docker = tmp_path/'bin/upb-sync-start'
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
    from upb_sync_core.output.log import Log
    from upb_sync_core.output.pilot_report import log_areas
    from upb_sync_core.secret.register import SecretRegister
    from upb_sync_core.run import Area, AreaStatus
    run = os.environ['SYNC_RUN_ID']
    if os.environ['FAKE_BELEG'] == 'fremd':
        run = '0123456789abcdef'
    log = Log.open_in(Path('logs'), SecretRegister(), strict=True, stderr=io.StringIO(), run=run)
    log.event(step='run_start', source='panda', ids=[980011],
              version='0.1.0', commit='0123456789abcdef0123456789abcdef01234567')
    areas = [Area('panda:'+n, AreaStatus.COMPLETE) for n in (
        'course-list','course:980011','grades:980011','announcements:980011',
        'events-ics','events-month-view','events-html:980011','encoding')]
    log_areas(log, 'panda', areas)
    log.event(source='panda', step='encoding_state', metric='jobs', value=0, count=0,
                 comparison='service_active')
    log.event(source='panda', metric='confirmed_files', value=0, ids=[980011])
    log.event(source='panda', metric='encoding_pending', value=0, ids=[980011])
    if os.environ.get('FAKE_DIENSTLOG'):
        # Der laufende Kodierdienst legt während des F-Laufs ein eigenes Log an (Plan Medien-zweistufig §6.4).
        service = Log.open_in(Path('logs'), SecretRegister(), strict=True, stderr=io.StringIO(), prefix='encoding-')
        service.event(step='service_start')
        service.close()
    for rule in ('P1','P2','P3','P4','P8','P9','P10','P11','P13'):
        log.event(source='panda', method='POST' if rule in ('P2','P9','P11') else 'GET',
                     rule=rule, host='panda.uni-paderborn.de', status=200, duration_ms=0)
    log.net_completion('panda')
    log.event(step='run_end', metric='exit_code', value=0, count=len(areas))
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
    assert result.returncode == 0 and '--report' in result.stdout
    assert not (facade/'aufrufe.json').exists()


@pytest.mark.parametrize('args', [[], ['--source','panda'], ['--source','paul','--course','980011'],
    ['--source','panda','--course','0'], ['--unbekannt','SynthetischerPrivatnameUndGeheimwert']])
def test_facade_call_error_4_no_process(facade, args):
    result = call(facade, *args)
    assert result.returncode == 4
    assert 'SynthetischerPrivatnameUndGeheimwert' not in result.stdout+result.stderr
    assert not (facade/'aufrufe.json').exists()


@pytest.mark.parametrize('code,expected', [(0,1),(1,1),(3,3),(4,4),(124,124),(-signal.SIGTERM,143),(-signal.SIGINT,130)])
def test_exactly_one_run_exit_and_raw_output_discarded(facade, code, expected):
    result = call(facade, '--source','panda','--course','980011',code=code)
    assert result.returncode == expected
    (args,) = json.loads((facade/'aufrufe.json').read_text())
    assert args == ['--source','panda','--course','980011']
    assert 'SynthetischerPrivatnameUndGeheimwert' not in result.stdout+result.stderr
    assert 'SynthetischerPrivatnameUndGeheimwert' not in ''.join(p.read_text() for p in facade.rglob('*.log'))


def test_paul_a3_error_one_call_no_restart(facade):
    result = call(facade, '--source', 'paul', code=1)
    assert result.returncode == 1
    (args,) = json.loads((facade/'aufrufe.json').read_text())
    assert args == ['--source','paul']



@pytest.mark.parametrize('number', [signal.SIGTERM, signal.SIGINT])
def test_facade_forwards_signal_to_exactly_its_child(facade, number):
    process = subprocess.Popen([os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--source','paul'],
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
    result = subprocess.run([os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--source','panda','--course','980011'],
        capture_output=True, text=True, timeout=10, cwd=facade,
        env={**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_BELEG': kind})
    assert result.returncode == expected
    assert json.loads(result.stdout)['complete'] == (expected == 0)
    assert 'SynthetischerPrivatnameUndGeheimwert' not in result.stdout+result.stderr
    assert len(json.loads((facade/'aufrufe.json').read_text())) == 1


def test_present_old_log_no_confirmation_of_new_run(facade):
    # An earlier successful call leaves a valid log.
    env = {**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH']}
    args = [os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--source','panda','--course','980011']
    assert subprocess.run(args, cwd=facade, capture_output=True, env={**env,'FAKE_BELEG':'eigen'}, timeout=10).returncode == 0
    result = subprocess.run(args, cwd=facade, capture_output=True, text=True, env=env, timeout=10)
    assert result.returncode == 1 and json.loads(result.stdout)['complete'] is False
    assert len(json.loads((facade/'aufrufe.json').read_text())) == 2



def test_pure_report_imported_no_transport_or_secret_loader(tmp_path):
    code = """
import builtins, runpy, sys
original = builtins.__import__
def check(name, *args, **kwargs):
    if name in ('upb_sync_core.net.transport','upb_sync_core.secret.credentials','upb_sync.cli'):
        raise AssertionError('Unzulaessiger Import')
    return original(name, *args, **kwargs)
builtins.__import__ = check
module_name = runpy.run_path(sys.argv[1])
assert module_name['main'](['--source','panda','--course','980011','--report',sys.argv[2]]) == 1
"""
    result = subprocess.run([str(Path(os.sys.executable)), '-c', code,
        str(SYNC_SCRIPTS/'live_check.py'), str(tmp_path/'missing')],
        capture_output=True, text=True, timeout=10)
    assert result.returncode == 0
    assert result.stderr == ''
    assert json.loads(result.stdout)['complete'] is False



def test_f_child_goes_through_ram_check_before_requests(facade):
    shutil.copy(SYNC_SCRIPTS/'start_sync.py', facade/'bin/upb-sync-start')
    # The image shebang is fixed on purpose; the host test starts it via the test interpreter.
    p = facade/'bin/upb-sync-start'
    p.write_text('#!'+os.sys.executable+'\n'+p.read_text().split('\n',1)[1])
    p.chmod(0o755)
    result = subprocess.run([os.sys.executable, str(facade/'scripts/runtime/live_check.py'),
        '--source','panda','--course','980011'], capture_output=True, text=True, timeout=10,
        env={**os.environ, 'PATH':str(facade/'bin')+os.pathsep+os.environ['PATH'], 'SYNC_UID':'0'})
    assert result.returncode == 4
    assert json.loads(result.stdout)['complete'] is False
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
sys.exit(modul['main'](['--source','paul']))
"""
    result = subprocess.run([str(Path(os.sys.executable)), '-c', code, str(SYNC_SCRIPTS/'live_check.py')],
        capture_output=True, text=True, cwd=tmp_path, timeout=10)
    assert result.returncode == 143
    assert json.loads(result.stdout)['complete'] is False
    assert result.stderr == ''



def test_new_service_log_file_changes_the_f_report_not(facade):
    """M14: `encoding-<UTC>.log` does not match the log pattern of the F run."""
    env = {**os.environ, 'PATH': str(facade/'bin')+os.pathsep+os.environ['PATH'], 'FAKE_BELEG': 'eigen'}
    args = [os.sys.executable, str(facade/'scripts/runtime/live_check.py'), '--source','panda','--course','980011']
    without = subprocess.run(args, cwd=facade, capture_output=True, text=True, env=env, timeout=10)
    using = subprocess.run(args, cwd=facade, capture_output=True, text=True, env={**env, 'FAKE_DIENSTLOG': '1'},
                         timeout=10)
    assert without.returncode == using.returncode == 0
    a, b = json.loads(without.stdout), json.loads(using.stdout)
    for report in (a, b):
        del report['run'], report['wall_time_ms']
    assert a == b and a['complete'] is True
    assert any(p.name.startswith('encoding-') for p in (facade / 'logs').glob("*.log"))


def test_short_answer_for_invalid_call_ec8(capsys):
    assert live_check.main(['--source', 'panda']) == 4
    assert json.loads(capsys.readouterr().out) == {'complete': False, 'errors': ['invalid_call']}


def test_help_and_old_options_ec6(capsys):
    from helpers.help_words import GERMAN_HELP_WORDS
    import re
    assert live_check.main(['--help']) == 0
    out = capsys.readouterr().out
    assert '--report REPORT' in out and '--course COURSE' in out
    assert 'Environment:' in out and 'SYNC_ROOT' in out and 'SYNC_RUN_ID' in out and 'Exit codes:' in out
    assert not [w for w in GERMAN_HELP_WORDS if re.search(rf'\b{w}\b', out)]
    for args in (['--quelle', 'paul'], ['--source', 'uni-web', '--bericht', 'x']):
        assert live_check.main(args) == 4
        assert json.loads(capsys.readouterr().out) == {'complete': False, 'errors': ['invalid_call']}


def test_dry_run_option_is_gone_ud17(facade):
    """D158: `upb-sync-live-check --dry-run` is an unknown option: exit 4, no process."""
    result = call(facade, '--source', 'panda', '--course', '980011', '--dry-run')
    assert result.returncode == 4
    assert not (facade/'aufrufe.json').exists()
