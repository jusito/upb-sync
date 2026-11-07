"""The initializer changes only fresh roots, never contained files."""

import importlib.util
import os

import pytest

from helpers.paths import UTIL


def load():
    spec=importlib.util.spec_from_file_location('initialize_storage',UTIL/'initialize_storage.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_matching_inventory_without_mutation(tmp_path):
    p=tmp_path/'data';p.mkdir(mode=0o750);(p/'nutzerdatei').write_text('preserve')
    before={f.name:(f.stat().st_uid,f.stat().st_gid,f.stat().st_mode,f.read_bytes()) for f in p.iterdir()}
    load().initialize(p,os.getuid(),os.getgid())
    assert before=={f.name:(f.stat().st_uid,f.stat().st_gid,f.stat().st_mode,f.read_bytes()) for f in p.iterdir()}


def test_symlink_reject(tmp_path):
    p=tmp_path/'actual';p.mkdir();alias=tmp_path/'alias';alias.symlink_to(p)
    with pytest.raises(ValueError):load().initialize(alias,1000,1000)


def test_foreign_occupied_inventory_reject(tmp_path):
    p=tmp_path/'data';p.mkdir();(p/'nutzerdatei').write_text('preserve')
    with pytest.raises(ValueError):load().initialize(p,os.getuid()+1,os.getgid()+1)
    assert (p/'nutzerdatei').read_text()=='preserve'


def test_owning_but_wrong_mode_reject(tmp_path):
    p=tmp_path/'data';p.mkdir(mode=0o777)
    with pytest.raises(ValueError):load().initialize(p,os.getuid(),os.getgid())


def test_three_roots_without_submissions_ud9():
    module = load()
    assert [p.name for p in module.PATHS] == ['data', 'logs', 'state']


def test_error_line_uses_english_names(capsys):
    assert load().main(['--uid', '1000', '--gid', '1000']) == 4
    assert capsys.readouterr().err.strip() == \
        '{"level":"error","error":"directory_not_writable","step":"initialize_storage"}'


def test_help_is_english_ec6(capsys):
    """Plan english-contracts EC6, §4.3: description, environment and exit codes in English."""
    from helpers.help_words import GERMAN_HELP_WORDS
    import re
    with pytest.raises(SystemExit) as info:
        load().main(['--help'])
    assert info.value.code == 0
    out = capsys.readouterr().out
    assert 'Environment:' in out and 'Exit codes:' in out and '/srv/upb-sync' in out
    assert not [w for w in GERMAN_HELP_WORDS if re.search(rf'\b{w}\b', out)]



def test_no_console_file_oc14(tmp_path):
    """OC14 (plan operator-config §6.2): initialize-storage writes nothing below logs/."""
    import os
    import subprocess
    import sys
    (tmp_path / "logs").mkdir()
    result = subprocess.run([sys.executable, "-c", "import sys; from upb_sync_util.initialize_storage import main; "
                             "sys.exit(main(['--uid', '1000', '--gid', '1000']))"], capture_output=True, text=True,
                            env={**os.environ, "SYNC_ROOT": str(tmp_path)}, timeout=60)
    assert result.returncode == 4 and list((tmp_path / "logs").iterdir()) == []
