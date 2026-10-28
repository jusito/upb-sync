"""Compose-Startadapter: Auswahl und RAM-Prüfung vor der ersten CLI-Ausführung."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load():
    spec=importlib.util.spec_from_file_location('start_sync',ROOT/'scripts/runtime/start_sync.py')
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def test_auswahl_und_dryrun_oder_explizite_argumente():
    start=load()
    env={'PANDA_QUELLE':'panda','PANDA_KURS':'980011','PANDA_DRY_RUN':'true'}
    assert start.argumente([],env)==['--quelle','panda','--kurs','980011','--dry-run']
    assert start.argumente(['--quelle','uni-web'],env)==['--quelle','uni-web']
    assert start.argumente([],{})==[]


@pytest.mark.parametrize('env', [
    {'PANDA_QUELLE':'bad'}, {'PANDA_KURS':'0'}, {'PANDA_KURS':'980011'},
    {'PANDA_QUELLE':'paul','PANDA_KURS':'980011'}, {'PANDA_DRY_RUN':'yes'},
    {'PANDA_VIDEO_MAX_MIB':'0'}, {'PANDA_VIDEO_MAX_MIB':'-1'},
    {'PANDA_VIDEO_MAX_MIB':'nan'}, {'PANDA_VIDEO_MAX_MIB':'1.5'},
    {'SYNC_UID':'0'}, {'SYNC_GID':'0'}, {'SYNC_UID':'-1'}, {'SYNC_GID':'4294967295'},
])
def test_ungueltige_umgebung(env):
    with pytest.raises(ValueError):
        load().argumente([],env)


@pytest.mark.parametrize('args', [[], ['--quelle','panda','--kurs','980011']])
def test_ram_auch_mit_expliziten_argumenten_vor_exec(monkeypatch,capsys,args):
    start=load(); monkeypatch.setenv('PANDA_VIDEO_MAX_MIB','synthetic-invalid-secret')
    def verboten(*a): raise AssertionError('CLI trotz falscher RAM-Grenze')
    monkeypatch.setattr(start.os,'execvp',verboten)
    assert start.main(args)==4
    captured=capsys.readouterr()
    assert 'synthetic-invalid-secret' not in captured.out+captured.err
    assert 'ungueltiger_aufruf' in captured.err
