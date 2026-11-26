"""Compose start adapter: selection and RAM check before the first CLI execution."""

import importlib.util

import pytest

from helpers.paths import SYNC_SCRIPTS


def load():
    spec=importlib.util.spec_from_file_location('start_sync',SYNC_SCRIPTS/'start_sync.py')
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def test_selection_or_explicit_arguments():
    start=load()
    env={'SYNC_SOURCE':'panda'}
    assert start.arguments([],env)==['--source','panda']
    assert start.arguments(['--source','uni-web'],env)==['--source','uni-web']
    assert start.arguments(['--source','panda','--course','980011'],{})==['--source','panda','--course','980011']
    assert start.arguments([],{})==[]


@pytest.mark.parametrize('env', [{'PANDA_COURSE':'980011'}, {'PANDA_COURSE':'0'},
                                 {'SYNC_SOURCE':'paul','PANDA_COURSE':'x'}])
def test_panda_course_is_gone_and_ignored_d500(env):
    """D500 (plan readme-slim): PANDA_COURSE is neither read nor checked; a course only via --course."""
    assert load().arguments([],env)==(['--source','paul'] if 'SYNC_SOURCE' in env else [])


@pytest.mark.parametrize('env', [
    {'SYNC_SOURCE':'bad'},
    {'SYNC_UID':'0'}, {'SYNC_GID':'0'}, {'SYNC_UID':'-1'}, {'SYNC_GID':'4294967295'},
    {'SYNC_VIDEOS':'maybe'}, {'SYNC_VIDEOS':'ON'},
])
def test_invalid_environment(env):
    with pytest.raises(ValueError):
        load().arguments([],env)


@pytest.mark.parametrize('args', [[], ['--source','panda','--course','980011']])
def test_ids_also_with_explicit_arguments_before_exec(monkeypatch,capsys,args):
    start=load(); monkeypatch.setenv('SYNC_UID','synthetic-invalid-secret')
    def forbidden(*a): raise AssertionError('CLI trotz falscher ID')
    monkeypatch.setattr(start.os,'execvp',forbidden)
    assert start.main(args)==4
    captured=capsys.readouterr()
    assert 'synthetic-invalid-secret' not in captured.out+captured.err
    assert 'invalid_call' in captured.err


def test_new_environment_names_select_with_the_same_defaults():
    """Plan repo-layout RL12 (D129, D133)."""
    start = load()
    env = {'SYNC_SOURCE': 'panda', 'VIDEO_MAX_MIB': 'ignored'}  # D159: no effect
    assert start.arguments([], env) == ['--source', 'panda']
    for env in ({'SYNC_SOURCE': 'bad'}, {'SYNC_UID': '0'}):
        with pytest.raises(ValueError):
            start.arguments([], env)


def test_old_environment_names_change_nothing(monkeypatch):
    """Plan repo-layout RL12 (D133): neither read nor recognized; the default of the new name applies, no exit 4."""
    start = load()
    old = {'PANDA_SOURCE': 'bad', 'PANDA_DRY_RUN': 'true', 'PANDA_VIDEO_MAX_MIB': '0'}  # rl8: old-env-name
    assert start.arguments([], old) == []
    for name, val in old.items():
        monkeypatch.setenv(name, val)
    called = []
    monkeypatch.setattr(start.os, 'execvp', lambda *a: called.append(a))
    start.main([])
    assert called == [('upb-sync', ['upb-sync'])]


@pytest.mark.parametrize('args, code', [(['--source', 'panda', '--course', '1'], 4), (['--help'], 0)])
def test_old_mount_path_through_the_start_adapter(tmp_path, args, code):
    """Plan repo-layout §9.3 (RL13): upb-sync-start execs the CLI, which stops with old_mount_path; --help stays."""
    import os
    import subprocess
    import sys

    old = tmp_path / 'old-mount'
    old.mkdir()
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    driver = bin_dir / 'upb-sync'
    driver.write_text(f"#!{sys.executable}\nimport sys\nfrom pathlib import Path\nimport upb_sync_core.run as run\n"
                      f"run.OLD_MOUNT_PATH = Path({str(old)!r})\nfrom upb_sync.cli import main\nsys.exit(main())\n")
    driver.chmod(0o755)
    env = {**os.environ, 'PATH': f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}",
           'SYNC_ROOT': str(tmp_path)}
    result = subprocess.run([sys.executable, str(SYNC_SCRIPTS / 'start_sync.py'), *args], env=env,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == code
    assert ('error=old_mount_path' in result.stderr) == (code == 4) and str(old) not in result.stderr


def test_uses_the_checks_of_validate_env_cs20(monkeypatch):
    """Plan calendar-sync §3b (CS20): the start adapter checks its values with the shared functions."""
    from upb_sync_core import env_checks
    start = load()
    asked = []
    for name in ('SYNC_UID', 'SYNC_GID', 'SYNC_SEMESTERS', 'SYNC_EXTRA_COURSES', 'SYNC_FACULTIES', 'SYNC_SOURCE'):
        monkeypatch.setitem(env_checks.CHECKS, name, lambda env, name=name: asked.append(name))
    assert start.arguments([], {}) == []
    assert asked == ['SYNC_UID', 'SYNC_GID', 'SYNC_SEMESTERS', 'SYNC_EXTRA_COURSES', 'SYNC_FACULTIES', 'SYNC_SOURCE']
    monkeypatch.setitem(env_checks.CHECKS, 'SYNC_SOURCE', lambda env: 'rule')
    with pytest.raises(ValueError):
        start.arguments([], {})
    assert not {'IMT_USER', 'IMT_PASS', 'DAV_SERVER', 'VIDEO_PRESET'} & set(asked)


def test_old_variables_change_nothing_ud14(monkeypatch, capsys):
    """D157: the two selection variables from before the English names have no effect any more (like D133)."""
    start = load()
    monkeypatch.setenv('PANDA_QUELLE', 'panda')
    monkeypatch.setenv('PANDA_KURS', '980011')
    called = []
    monkeypatch.setattr(start.os, 'execvp', lambda *a: called.append(a))
    start.main([])
    assert called == [('upb-sync', ['upb-sync'])] and capsys.readouterr().err == ''
    assert not hasattr(start, 'RENAMED_ENV')


def test_sync_dry_run_has_no_effect_ud17():
    """D158: SYNC_DRY_RUN is gone; set in the environment it changes nothing."""
    start = load()
    assert start.arguments([], {'SYNC_DRY_RUN': 'true'}) == []
    assert start.arguments([], {'SYNC_DRY_RUN': 'yes'}) == []


@pytest.mark.parametrize('env', [{'SYNC_SEMESTERS': '0'}, {'SYNC_SEMESTERS': ''},
                                 {'SYNC_EXTRA_COURSES': 'synthetic-invalid-secret'}, {'SYNC_EXTRA_COURSES': '7,7'},
                                 {'SYNC_FACULTIES': 'synthetic-invalid-secret'}, {'SYNC_FACULTIES': 'kw,kw'}])
@pytest.mark.parametrize('args', [[], ['--source', 'panda'], ['--source', 'panda', '--course', '980011']])
def test_window_variables_are_checked_also_with_explicit_arguments_oc3(monkeypatch, capsys, env, args):
    """OC3 (plan operator-config §3.1): second line in upb-sync-start, whether arguments are given or not."""
    start = load()
    with pytest.raises(ValueError):
        start.arguments(args, env)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(start.os, 'execvp', lambda *a: pytest.fail('CLI despite an invalid window'))
    assert start.main(args) == 4
    captured = capsys.readouterr()
    assert 'synthetic-invalid-secret' not in captured.out + captured.err and 'invalid_call' in captured.err


def test_valid_window_variables_pass_oc3():
    start = load()
    env = {'SYNC_SEMESTERS': '3', 'SYNC_EXTRA_COURSES': '12,345', 'SYNC_FACULTIES': 'kw,non-kw'}
    assert start.arguments([], env) == [] and start.arguments(['--source', 'uni-web'], env) == ['--source', 'uni-web']


def test_console_file_equals_stderr_oc14(tmp_path):
    """OC14 (plan operator-config §6.2): a start error of upb-sync-start goes to logs/sync/ as well."""
    import os
    import subprocess
    import sys
    from helpers.console_lines import console_lines
    (tmp_path / 'logs').mkdir()
    result = subprocess.run([sys.executable, str(SYNC_SCRIPTS / 'start_sync.py')], capture_output=True, text=True,
                            env={**os.environ, 'SYNC_ROOT': str(tmp_path), 'SYNC_UID': '0'}, timeout=60)
    assert result.returncode == 4 and result.stderr.splitlines() == ['[upb-sync][ERROR] error=invalid_call']
    assert console_lines(tmp_path, 'sync') == result.stderr.splitlines()
