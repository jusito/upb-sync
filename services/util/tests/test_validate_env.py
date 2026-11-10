"""CS20 (plan calendar-sync §3b; D115, D116): `validate-env` runs every check, names variables, never values."""

import base64

import pytest

from upb_sync_core import env_checks
from upb_sync_util import validate_env

VALID = {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic-pass', 'SYNC_SOURCE': '',
         'VIDEO_PRESET': 'veryslow', 'VIDEO_THREADS': 'auto',
         'SYNC_UID': '1000', 'SYNC_GID': '1000',
         'DAV_SERVER': '', 'DAV_USER': '', 'DAV_PASSWORD': ''}


def run(capsys, env, argv=()):
    code = validate_env.main(list(argv), dict(env))
    captured = capsys.readouterr()
    assert captured.out == ''
    # without a logs/ of this UID the console reports itself once (plan operator-config §6.2, tested in OC14–OC16)
    return code, [l for l in captured.err.splitlines() if l != '[upb-sync][WARN] step=console_unavailable']


def test_all_valid_calendar_disabled(capsys):
    code, lines = run(capsys, VALID)
    assert code == 0
    assert lines == [f'[validate-env] OK {n}' for n in env_checks.CHECKS if n not in env_checks.DAV] + [
        '[validate-env] OK DAV_*: calendar disabled']


def test_left_over_panda_course_is_ignored_d500(capsys):
    """D500 (plan readme-slim): an old PANDA_COURSE neither stops the project nor appears in a line."""
    code, lines = run(capsys, {**VALID, 'SYNC_SOURCE': 'paul', 'PANDA_COURSE': 'synthetic-old-course'})
    assert code == 0 and not any('PANDA_COURSE' in line or 'synthetic-old-course' in line for line in lines)


def test_all_valid_with_calendar(capsys):
    env = {**VALID, 'DAV_SERVER': 'https://dav.example.org/', 'DAV_USER': 'upb-sync',
           'DAV_PASSWORD': 'synthetic-dav-pass'}
    code, lines = run(capsys, env)
    assert code == 0 and lines == [f'[validate-env] OK {n}' for n in env_checks.CHECKS]


def test_every_check_runs_after_the_first_error_with_summary_and_without_values(capsys):
    env = {**VALID, 'IMT_PASS': '', 'SYNC_SOURCE': 'synthetic-wrong-source', 'DAV_SERVER': 'http://synthetic-host.example/',
           'DAV_USER': 'synthetic-dav-user', 'DAV_PASSWORD': 'synthetic-dav-secret'}
    code, lines = run(capsys, env)
    assert code == 4
    errors = [l for l in lines if ' ERROR ' in l]
    assert [l.split()[2].rstrip(':') for l in errors] == ['IMT_PASS', 'SYNC_SOURCE', 'DAV_SERVER'] * 2
    assert lines.index('[validate-env] 3 error(s):') == len(lines) - 4
    assert sum(' OK ' in l for l in lines) == len(env_checks.CHECKS) - 3
    for value in ('synthetic-wrong-source', 'synthetic-host', 'synthetic-dav-user', 'synthetic-dav-secret'):
        assert not any(value in l for l in lines)


@pytest.mark.parametrize('set_, missing', [
    ({'DAV_USER': 'upb-sync'}, ['DAV_SERVER', 'DAV_PASSWORD']),
    ({'DAV_USER': 'upb-sync', 'DAV_PASSWORD': 'synthetic-dav'}, ['DAV_SERVER']),
])
def test_partly_set_dav_stops_with_one_line_per_missing_variable(capsys, set_, missing):
    code, lines = run(capsys, {**VALID, **set_})
    assert code == 4
    first = [l for l in lines if ' ERROR ' in l][:len(missing)]
    assert first == [f'[validate-env] ERROR {n}: must be set when another DAV_* variable is set' for n in missing]
    assert 'calendar disabled' not in '\n'.join(lines)


def test_defaults_of_the_compose_expressions_pass(capsys):
    """A variable with a Compose default arrives as the default when the .env leaves it empty (§3a)."""
    env = {**VALID, 'VIDEO_PRESET': 'veryslow',
           'VIDEO_THREADS': 'auto', 'SYNC_UID': '1000', 'SYNC_GID': '1000'}
    assert run(capsys, env)[0] == 0


def test_arguments_are_refused(capsys):
    code, lines = run(capsys, VALID, ['--synthetic-argument'])
    assert code == 4 and lines == ['[validate-env] ERROR call: validate-env takes no arguments']


def test_reads_os_environ_by_default(monkeypatch, capsys):
    for name, value in VALID.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv('IMT_USER', '')
    assert validate_env.main([]) == 4
    assert '[validate-env] ERROR IMT_USER: must not be empty' in capsys.readouterr().err


def test_old_selection_variables_set_pass_ud14(capsys):
    """D157: set old selection variables are ignored; validate-env passes and names neither."""
    code, lines = run(capsys, {**VALID, 'PANDA_QUELLE': 'panda', 'PANDA_KURS': '980011'})
    assert code == 0 and not any('PANDA_QUELLE' in l or 'PANDA_KURS' in l for l in lines)


@pytest.mark.parametrize('name, bad, rule', [
    ('SYNC_SEMESTERS', '0', 'must be a number from 1 to 99'),
    ('SYNC_EXTRA_COURSES', '12,12', 'must be empty or up to 50 different positive course IDs separated by commas'),
])
def test_semester_window_and_extra_courses_oc2(capsys, name, bad, rule):
    """OC2 (plan operator-config §3.1): both variables are checked like every other one, without their value."""
    code, lines = run(capsys, {**VALID, 'SYNC_SEMESTERS': '2', 'SYNC_EXTRA_COURSES': '12,345'})
    assert code == 0
    assert '[validate-env] OK SYNC_SEMESTERS' in lines and '[validate-env] OK SYNC_EXTRA_COURSES' in lines
    code, lines = run(capsys, {**VALID, name: bad})
    assert code == 4
    assert lines.count(f'[validate-env] ERROR {name}: {rule}') == 2  # the line and the summary
    assert '[validate-env] 1 error(s):' in lines
    assert not any(bad in line.split(': ', 1)[-1] for line in lines if ' ERROR ' in line)



# OC14–OC16 (plan operator-config §6.2): the console file of validate-env, its secret filter and its owner rule.

def _process(tmp_path, env):
    import os
    import subprocess
    import sys
    return subprocess.run([sys.executable, "-c", "import sys; from upb_sync_util.validate_env import main; sys.exit(main())"],
                          capture_output=True, text=True, timeout=60,
                          env={**os.environ, **VALID, **env, "SYNC_ROOT": str(tmp_path)})


def test_console_file_equals_stderr_oc14(tmp_path):
    from helpers.console_lines import console_lines
    (tmp_path / "logs").mkdir()
    for env, code in (({}, 0), ({"SYNC_SEMESTERS": "0"}, 4)):
        result = _process(tmp_path, env)
        assert result.returncode == code
    lines = console_lines(tmp_path, "validate-env")
    assert lines and lines == [l for l in lines if l.startswith("[validate-env] ")]
    assert lines.count("[validate-env] ERROR SYNC_SEMESTERS: must be a number from 1 to 99") == 2


def test_secret_values_in_lines_are_filtered_oc15(tmp_path):
    """The name of a variable as its value: every line that would contain the value is replaced (no value out)."""
    from helpers.console_lines import console_lines
    (tmp_path / "logs").mkdir()
    plain = _process(tmp_path / "x", {})
    result = _process(tmp_path, {"IMT_PASS": "IMT_PASS", "IMT_USER": "OK SYNC"})
    assert result.returncode == plain.returncode == 0
    lines = result.stderr.splitlines()
    assert "[validate-env] ERROR secret_filtered" in lines
    assert not [l for l in lines if "IMT_PASS" in l or "OK SYNC" in l]
    assert console_lines(tmp_path, "validate-env") == lines


@pytest.mark.parametrize("case", ["root", "foreign owner"])
def test_no_console_file_as_root_or_with_a_foreign_owner_oc16(tmp_path, capsys, monkeypatch, case):
    from upb_sync_core.output import console
    (tmp_path / "logs").mkdir()
    monkeypatch.setenv("SYNC_ROOT", str(tmp_path))
    import os
    uid = os.geteuid()
    monkeypatch.setattr(console.os, "geteuid", (lambda: 0) if case == "root" else (lambda: uid + 1))
    code = validate_env.main([], dict(VALID))
    lines = capsys.readouterr().err.splitlines()
    assert code == 0 and lines.count("[upb-sync][WARN] step=console_unavailable") == 1
    assert [l for l in lines if "console_unavailable" not in l] == [f"[validate-env] OK {n}" for n in env_checks.CHECKS if n not in env_checks.DAV] + [
        "[validate-env] OK DAV_*: calendar disabled"]
    assert list((tmp_path / "logs").iterdir()) == []


@pytest.mark.parametrize('bad, rule', [
    ('*/5 * * * *', 'must name exactly one minute'),
    ('0 3 * * MON', 'must use numbers, *, a-b, lists and /n within the field limits'),
])
def test_sync_schedule_sch4(capsys, bad, rule):
    """SCH4 (plan scheduler §3.2): SYNC_SCHEDULE is checked like every other variable, without its value."""
    code, lines = run(capsys, {**VALID, 'SYNC_SCHEDULE': '30 5 * * *'})
    assert code == 0 and '[validate-env] OK SYNC_SCHEDULE' in lines
    code, lines = run(capsys, {**VALID, 'SYNC_SCHEDULE': bad})
    assert code == 4
    assert lines.count(f'[validate-env] ERROR SYNC_SCHEDULE: {rule}') == 2
    assert not any(bad in line for line in lines)


@pytest.mark.parametrize('bad', ['wiwi', 'KW', 'kw,kw', 'kw, non-kw', ',kw', 'kw\x01'])
def test_sync_faculties_checked_without_value_ct14(capsys, bad):
    """CT14 (plan calendar-tweaks §5.1; D342, D349): valid values pass; an invalid one names only the variable."""
    for good in ('', 'non-kw', 'kw', 'non-kw,kw', 'kw,non-kw'):
        code, lines = run(capsys, {**VALID, 'SYNC_FACULTIES': good})
        assert code == 0 and '[validate-env] OK SYNC_FACULTIES' in lines, good
    code, lines = run(capsys, {**VALID, 'SYNC_FACULTIES': bad})
    assert code == 4
    rule = 'must be non-kw, kw or both, comma-separated'
    assert lines.count(f'[validate-env] ERROR SYNC_FACULTIES: {rule}') == 2
    assert not any(bad in line.replace(rule, '') for line in lines if 'SYNC_FACULTIES' in line)


def test_syncthing_devices_checked_without_value_ds1(capsys):
    """DS1 (plan device-sync §5.1; D394): a wrong check character stops validate-env; the line names the variable."""
    bad = 'laptop=N3XOSHR-2VWR77S-TSUZJQS-NZ2MEP2-PJM32WI-FXFNIH6-6Z6XQSA-FS7TKAA'
    code, lines = run(capsys, {**VALID, 'SYNCTHING_DEVICES': bad})
    assert code == 4
    assert lines[-1] == ('[validate-env] ERROR SYNCTHING_DEVICES: must be empty or up to 20 different device IDs '
                         '(name=ID allowed), separated by commas')
    assert not any('N3XOSHR' in l or 'laptop' in l for l in lines)


# VPN2 (plan vpn §4, §10; D116, D434): both VPN values are secrets; validate-env names variables, never values.

# Synthetic PKCS#12 shape (SEQUENCE { INTEGER 3, … }, no MAC) as Base64.
VPN_CERTIFICATE = base64.b64encode(bytes([0x30, 0x82, 0x09, 0x03, 0x02, 0x01, 0x03]) + bytes(range(256)) * 9).decode()
VPN_PASSWORD = 'synthetic-vpn-import-pass'


def test_vpn_values_are_secrets_vpn2():
    assert {'VPN_CERTIFICATE', 'VPN_CERTIFICATE_PASSWORD'} <= set(validate_env.SECRETS)


def test_vpn_values_valid_and_never_in_the_output_vpn2(capsys):
    env = {**VALID, 'VPN_CERTIFICATE': VPN_CERTIFICATE, 'VPN_CERTIFICATE_PASSWORD': VPN_PASSWORD}
    code, lines = run(capsys, env)
    assert code == 0
    assert '[validate-env] OK VPN_CERTIFICATE' in lines and '[validate-env] OK VPN_CERTIFICATE_PASSWORD' in lines
    code, lines = run(capsys, {**env, 'SYNC_SEMESTERS': '0'})
    assert code == 4
    text = '\n'.join(lines)
    assert VPN_PASSWORD not in text and VPN_CERTIFICATE[:16] not in text and VPN_CERTIFICATE[-16:] not in text


@pytest.mark.parametrize('set_, missing', [
    ({'VPN_CERTIFICATE': VPN_CERTIFICATE},
     'VPN_CERTIFICATE_PASSWORD: must be set for a PKCS#12 file or an encrypted key (credentials_missing)'),
    ({'VPN_CERTIFICATE_PASSWORD': VPN_PASSWORD},
     'VPN_CERTIFICATE: must be set when another VPN_* variable is set (credentials_missing)'),
])
def test_only_one_vpn_value_stops_with_exit_4_vpn2(capsys, set_, missing):
    code, lines = run(capsys, {**VALID, **set_})
    assert code == 4
    assert lines[-2:] == ['[validate-env] 1 error(s):', f'[validate-env] ERROR {missing}']
    text = '\n'.join(lines)
    assert VPN_PASSWORD not in text and VPN_CERTIFICATE[:16] not in text


def test_certificate_with_line_breaks_passes_d511(capsys):
    wrapped = '\n'.join(VPN_CERTIFICATE[i:i + 76] for i in range(0, len(VPN_CERTIFICATE), 76)) + '\n'
    code, lines = run(capsys, {**VALID, 'VPN_CERTIFICATE': wrapped, 'VPN_CERTIFICATE_PASSWORD': VPN_PASSWORD})
    assert code == 0 and '[validate-env] OK VPN_CERTIFICATE' in lines


@pytest.mark.parametrize('value, rule', [
    ('synthetic-certificate-value', 'must be the Base64 of the certificate file (.p12, .pfx or .pem), 1 to 65536 '
     'bytes; spaces and line breaks are allowed (certificate_not_base64)'),
    (VPN_CERTIFICATE[:76], 'is cut off, the file is shorter than its header says; a value with line breaks must '
     'stand in double quotes (certificate_truncated)'),
    (base64.b64encode(bytes([0x30, 0x03, 0x02, 0x01, 0x02])).decode(), 'must be a PKCS#12 file (.p12, .pfx) or a '
     'PEM file with certificate and private key (certificate_format_unknown)'),
])
def test_invalid_certificate_named_with_its_class_without_its_value_d512(capsys, value, rule):
    code, lines = run(capsys, {**VALID, 'VPN_CERTIFICATE': value, 'VPN_CERTIFICATE_PASSWORD': VPN_PASSWORD})
    assert code == 4
    assert lines[-1] == f'[validate-env] ERROR VPN_CERTIFICATE: {rule}'
    text = '\n'.join(lines)
    assert VPN_PASSWORD not in text and value[:16] not in text


def test_wrong_password_of_a_real_p12_named_without_values_d512(capsys, tmp_path):
    from helpers import vpn_certificates
    if not vpn_certificates.available():
        pytest.skip('openssl not available')
    secret = 'synthetic-import $x'
    pki = vpn_certificates.make(tmp_path / 'pki', secret)
    value = base64.b64encode(pki['legacy.p12']).decode()
    code, lines = run(capsys, {**VALID, 'VPN_CERTIFICATE': value, 'VPN_CERTIFICATE_PASSWORD': secret})
    assert code == 0
    code, lines = run(capsys, {**VALID, 'VPN_CERTIFICATE': value, 'VPN_CERTIFICATE_PASSWORD': 'synthetic-import '})
    assert code == 4
    assert lines[-1] == ('[validate-env] ERROR VPN_CERTIFICATE_PASSWORD: does not open the PKCS#12 file; write every '
                         '$ as $$ (certificate_password_wrong)')
    text = '\n'.join(lines)
    assert secret not in text and 'synthetic-import' not in text and value[:16] not in text


def test_p12_with_an_empty_mac_reports_instead_of_crashing_vu_r2(capsys, tmp_path):
    """Review round 1 (VU-R2): a PKCS#12 head with an empty MacData is no statement of validate-env, not an IndexError;
    the service vpn names the fault with openssl."""
    from helpers import vpn_certificates
    if not vpn_certificates.available():
        pytest.skip('openssl not available')
    raw = vpn_certificates.make(tmp_path / 'pki', 'synthetic-import')['modern.p12']
    assert raw[:2] == raw[7:9] == b'\x30\x82'  # PFX and authSafe with two length bytes, as openssl writes them
    pfx = raw[4:11 + int.from_bytes(raw[9:11], 'big')] + b'\x30\x00'  # version, authSafe, empty MacData
    value = base64.b64encode(b'\x30\x82' + len(pfx).to_bytes(2, 'big') + pfx).decode()
    code, lines = run(capsys, {**VALID, 'VPN_CERTIFICATE': value, 'VPN_CERTIFICATE_PASSWORD': 'other-synthetic'})
    assert code == 0
    assert '[validate-env] OK VPN_CERTIFICATE_PASSWORD' in lines
    assert 'other-synthetic' not in '\n'.join(lines) and value[:16] not in '\n'.join(lines)
