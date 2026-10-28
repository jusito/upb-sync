"""Initializer verändert ausschließlich frische Wurzeln, nie enthaltene Dateien."""

import importlib.util
import os
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]


def load():
    spec=importlib.util.spec_from_file_location('initialize_storage',ROOT/'scripts/runtime/initialize_storage.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_passender_bestand_ohne_mutation(tmp_path):
    p=tmp_path/'data';p.mkdir(mode=0o750);(p/'nutzerdatei').write_text('preserve')
    vorher={f.name:(f.stat().st_uid,f.stat().st_gid,f.stat().st_mode,f.read_bytes()) for f in p.iterdir()}
    load().initialisiere(p,os.getuid(),os.getgid())
    assert vorher=={f.name:(f.stat().st_uid,f.stat().st_gid,f.stat().st_mode,f.read_bytes()) for f in p.iterdir()}


def test_symlink_ablehnen(tmp_path):
    p=tmp_path/'actual';p.mkdir();alias=tmp_path/'alias';alias.symlink_to(p)
    with pytest.raises(ValueError):load().initialisiere(alias,1000,1000)


def test_fremder_belegter_bestand_ablehnen(tmp_path):
    p=tmp_path/'data';p.mkdir();(p/'nutzerdatei').write_text('preserve')
    with pytest.raises(ValueError):load().initialisiere(p,os.getuid()+1,os.getgid()+1)
    assert (p/'nutzerdatei').read_text()=='preserve'


def test_besitzender_aber_falscher_modus_ablehnen(tmp_path):
    p=tmp_path/'data';p.mkdir(mode=0o777)
    with pytest.raises(ValueError):load().initialisiere(p,os.getuid(),os.getgid())
