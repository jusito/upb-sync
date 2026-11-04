"""Compose start adapter: selection and RAM check before the first CLI execution."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load():
    spec=importlib.util.spec_from_file_location('start_sync',ROOT/'scripts/runtime/start_sync.py')
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def test_selection_and_dry_run_or_explicit_arguments():
    start=load()
    env={'PANDA_SOURCE':'panda','PANDA_COURSE':'980011','PANDA_DRY_RUN':'true'}
    assert start.arguments([],env)==['--source','panda','--course','980011','--dry-run']
    assert start.arguments(['--source','uni-web'],env)==['--source','uni-web']
    assert start.arguments([],{})==[]


@pytest.mark.parametrize('env', [
    {'PANDA_SOURCE':'bad'}, {'PANDA_COURSE':'0'}, {'PANDA_COURSE':'980011'},
    {'PANDA_SOURCE':'paul','PANDA_COURSE':'980011'}, {'PANDA_DRY_RUN':'yes'},
    {'PANDA_VIDEO_MAX_MIB':'0'}, {'PANDA_VIDEO_MAX_MIB':'-1'},
    {'PANDA_VIDEO_MAX_MIB':'nan'}, {'PANDA_VIDEO_MAX_MIB':'1.5'},
    {'SYNC_UID':'0'}, {'SYNC_GID':'0'}, {'SYNC_UID':'-1'}, {'SYNC_GID':'4294967295'},
])
def test_invalid_environment(env):
    with pytest.raises(ValueError):
        load().arguments([],env)


@pytest.mark.parametrize('args', [[], ['--source','panda','--course','980011']])
def test_ram_also_with_explicit_arguments_before_exec(monkeypatch,capsys,args):
    start=load(); monkeypatch.setenv('PANDA_VIDEO_MAX_MIB','synthetic-invalid-secret')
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
    assert err.splitlines() == [f'[panda-sync][ERROR] step=check_env error=env_renamed comparison={n.lower()}'
                                for n in names]
    assert 'synthetic-old-value' not in err


def test_empty_old_variables_are_allowed_ec5(monkeypatch):
    start = load()
    monkeypatch.setenv('PANDA_QUELLE', '')
    monkeypatch.setenv('PANDA_KURS', '')
    called = []
    monkeypatch.setattr(start.os, 'execvp', lambda *a: called.append(a))
    start.main([])
    assert called == [('panda-sync', ['panda-sync'])]
