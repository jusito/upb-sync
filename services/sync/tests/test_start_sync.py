"""Compose start adapter: selection and RAM check before the first CLI execution."""

import importlib.util

import pytest

from helpers.paths import SYNC_SCRIPTS


def load():
    spec=importlib.util.spec_from_file_location('start_sync',SYNC_SCRIPTS/'start_sync.py')
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def test_selection_and_dry_run_or_explicit_arguments():
    start=load()
    env={'SYNC_SOURCE':'panda','PANDA_COURSE':'980011','SYNC_DRY_RUN':'true'}
    assert start.arguments([],env)==['--source','panda','--course','980011','--dry-run']
    assert start.arguments(['--source','uni-web'],env)==['--source','uni-web']
    assert start.arguments([],{})==[]


@pytest.mark.parametrize('env', [
    {'SYNC_SOURCE':'bad'}, {'PANDA_COURSE':'0'}, {'PANDA_COURSE':'980011'},
    {'SYNC_SOURCE':'paul','PANDA_COURSE':'980011'}, {'SYNC_DRY_RUN':'yes'},
    {'VIDEO_MAX_MIB':'0'}, {'VIDEO_MAX_MIB':'-1'},
    {'VIDEO_MAX_MIB':'nan'}, {'VIDEO_MAX_MIB':'1.5'},
    {'SYNC_UID':'0'}, {'SYNC_GID':'0'}, {'SYNC_UID':'-1'}, {'SYNC_GID':'4294967295'},
])
def test_invalid_environment(env):
    with pytest.raises(ValueError):
        load().arguments([],env)


@pytest.mark.parametrize('args', [[], ['--source','panda','--course','980011']])
def test_ram_also_with_explicit_arguments_before_exec(monkeypatch,capsys,args):
    start=load(); monkeypatch.setenv('VIDEO_MAX_MIB','synthetic-invalid-secret')
    def forbidden(*a): raise AssertionError('CLI trotz falscher RAM-Grenze')
    monkeypatch.setattr(start.os,'execvp',forbidden)
    assert start.main(args)==4
    captured=capsys.readouterr()
    assert 'synthetic-invalid-secret' not in captured.out+captured.err
    assert 'invalid_call' in captured.err


@pytest.mark.parametrize('names', [('PANDA_QUELLE',), ('PANDA_KURS',), ('PANDA_QUELLE', 'PANDA_KURS')])
@pytest.mark.parametrize('args', [[], ['--source', 'paul']])
def test_renamed_environment_stops_before_exec_ec5(monkeypatch, capsys, names, args):
    """Plan english-contracts §4.2 (D77): old names are recognized, never used; no value is printed."""
    start = load()
    for name in names:
        monkeypatch.setenv(name, 'synthetic-old-value')
    def forbidden(*a): raise AssertionError('CLI trotz alter Variable')
    monkeypatch.setattr(start.os, 'execvp', forbidden)
    assert start.main(args) == 4
    err = capsys.readouterr().err
    assert err.splitlines() == [f'[upb-sync][ERROR] step=check_env error=env_renamed comparison={n.lower()}'
                                for n in names]
    assert 'synthetic-old-value' not in err


def test_empty_old_variables_are_allowed_ec5(monkeypatch):
    start = load()
    monkeypatch.setenv('PANDA_QUELLE', '')
    monkeypatch.setenv('PANDA_KURS', '')
    called = []
    monkeypatch.setattr(start.os, 'execvp', lambda *a: called.append(a))
    start.main([])
    assert called == [('upb-sync', ['upb-sync'])]



def test_old_environment_names_change_nothing():
    """Plan repo-layout RL12 (D133): neither read nor recognized; the default of the new name applies, no exit 4."""
    start = load()
    old = {'PANDA_SOURCE': 'bad', 'PANDA_DRY_RUN': 'true', 'PANDA_VIDEO_MAX_MIB': '0'}  # rl8: old-env-name
    assert start.arguments([], old) == [] and start.renamed_environment(old) == []


@pytest.mark.parametrize('args, code', [(['--source', 'panda', '--course', '1'], 4), (['--help'], 0)])
def test_old_mount_path_through_the_start_adapter(tmp_path, args, code):
    """Plan repo-layout §9.3 (RL13): upb-sync-start execs the CLI, which stops with old_mount_path; --help stays."""
    import os, subprocess, sys
    old, driver = tmp_path / 'old-mount', tmp_path / 'upb-sync'
    old.mkdir()
    driver.write_text(f"#!{sys.executable}\nimport sys, pathlib, upb_sync_core.run as run\nrun.OLD_MOUNT_PATH = "
                      f"pathlib.Path({str(old)!r})\nfrom upb_sync.cli import main\nsys.exit(main())\n")
    driver.chmod(0o755)
    env = {**os.environ, 'PATH': f"{tmp_path}{os.pathsep}{os.environ['PATH']}", 'SYNC_ROOT': str(tmp_path)}
    result = subprocess.run([sys.executable, str(SYNC_SCRIPTS / 'start_sync.py'), *args], env=env,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == code
    assert ('error=old_mount_path' in result.stderr) == (code == 4) and str(old) not in result.stderr
