"""CS1, CS20 (plan calendar-sync §3, §3b; D96, D102, D115, D116): one named check per variable.

A check returns None or a fixed rule text; never the value.
"""

import base64

import pytest

from upb_sync_core import env_checks
from upb_sync_core.env_checks import CHECKS, DavServer, calendar_disabled, failures, parse_dav_server

VARIABLES = ['IMT_USER', 'IMT_PASS', 'SYNC_SOURCE', 'PANDA_COURSE', 'SYNC_SEMESTERS', 'SYNC_EXTRA_COURSES',
             'SYNC_FACULTIES', 'SYNC_SCHEDULE', 'VIDEO_PRESET', 'VIDEO_THREADS', 'SYNC_UID', 'SYNC_GID',
             'DAV_SERVER', 'DAV_USER', 'DAV_PASSWORD', 'SYNCTHING_DEVICES', 'VPN_CERTIFICATE',
             'VPN_CERTIFICATE_PASSWORD']
VALID = {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic-pass', 'SYNC_SOURCE': '', 'PANDA_COURSE': '',
         'SYNC_SEMESTERS': '1', 'SYNC_EXTRA_COURSES': '', 'SYNC_FACULTIES': 'non-kw', 'SYNC_SCHEDULE': '0 3 * * *',
         'VIDEO_PRESET': 'veryslow', 'VIDEO_THREADS': 'auto',
         'SYNC_UID': '1000', 'SYNC_GID': '1000',
         'DAV_SERVER': 'https://dav.example.org/', 'DAV_USER': 'upb-sync', 'DAV_PASSWORD': 'synthetic-dav',
         'SYNCTHING_DEVICES': '', 'VPN_CERTIFICATE': '', 'VPN_CERTIFICATE_PASSWORD': ''}


def test_one_named_check_per_variable():
    assert list(CHECKS) == VARIABLES
    assert all(callable(c) for c in CHECKS.values())
    assert failures(VALID, VARIABLES) == []


@pytest.mark.parametrize('name, good, bad', [
    ('IMT_USER', ['abcd', 'synthetic user ü'], ['', 'abc', 'syn\nthetic', 'syn\rthetic', 'syn\x00x', 'syn x']),
    ('IMT_PASS', ['abcd', 'a$b"c\\d #e\'f g=hü'], ['', 'abc', 'syn\tthetic', 'syn\x85x', 'syn x', 'x\x7fyz']),
    ('SYNC_SOURCE', ['', 'panda', 'paul', 'uni-web'], ['PANDA', 'all', 'panda ']),
    ('VIDEO_PRESET', ['', 'veryslow', 'medium'], ['fast', 'VERYSLOW']),
    ('VIDEO_THREADS', ['', 'auto', '1'], ['2', 'AUTO', '0']),
    ('SYNC_UID', ['1', '1000', '4294967294'], ['', '0', '-1', '4294967295', 'abc']),
    ('SYNC_GID', ['1', '1000', '4294967294'], ['', '0', '4294967295']),
])
def test_single_variable_rules(name, good, bad):
    for value in good:
        assert CHECKS[name]({**VALID, name: value}) is None, (name, value)
    for value in bad:
        rule = CHECKS[name]({**VALID, name: value})
        assert isinstance(rule, str) and rule, (name, value)
        assert value not in rule or len(value) < 2, (name, value)


def test_defaults_of_the_compose_expressions_apply_when_missing():
    for name in ('VIDEO_PRESET', 'VIDEO_THREADS', 'SYNC_UID', 'SYNC_GID', 'SYNC_SOURCE', 'PANDA_COURSE',
                 'SYNC_SEMESTERS', 'SYNC_EXTRA_COURSES', 'SYNC_FACULTIES', 'SYNC_SCHEDULE', 'SYNCTHING_DEVICES',
                 'VPN_CERTIFICATE', 'VPN_CERTIFICATE_PASSWORD'):
        assert CHECKS[name]({}) is None, name
    assert CHECKS['IMT_USER']({}) and CHECKS['IMT_PASS']({})


def test_panda_course_needs_a_positive_number_and_source_panda():
    assert CHECKS['PANDA_COURSE']({'PANDA_COURSE': '980011', 'SYNC_SOURCE': 'panda'}) is None
    for env in ({'PANDA_COURSE': '980011'}, {'PANDA_COURSE': '980011', 'SYNC_SOURCE': 'paul'},
                {'PANDA_COURSE': '0', 'SYNC_SOURCE': 'panda'}, {'PANDA_COURSE': 'x', 'SYNC_SOURCE': 'panda'}):
        assert CHECKS['PANDA_COURSE'](env), env


DAV_EMPTY = {'DAV_SERVER': '', 'DAV_USER': '', 'DAV_PASSWORD': ''}


@pytest.mark.parametrize('env', [{}, DAV_EMPTY, {'DAV_SERVER': ''}])
def test_all_three_dav_empty_or_missing_is_disabled_and_passes(env):
    assert calendar_disabled(env)
    assert failures(env, ['DAV_SERVER', 'DAV_USER', 'DAV_PASSWORD']) == []


@pytest.mark.parametrize('set_, missing', [
    ({'DAV_USER': 'upb-sync'}, ['DAV_SERVER', 'DAV_PASSWORD']),
    ({'DAV_SERVER': 'https://dav.example.org/'}, ['DAV_USER', 'DAV_PASSWORD']),
    ({'DAV_PASSWORD': 'synthetic-dav'}, ['DAV_SERVER', 'DAV_USER']),
    ({'DAV_USER': 'upb-sync', 'DAV_PASSWORD': 'synthetic-dav'}, ['DAV_SERVER']),
    ({'DAV_SERVER': 'https://dav.example.org/', 'DAV_USER': 'upb-sync'}, ['DAV_PASSWORD']),
])
def test_partly_set_dav_is_an_error_per_missing_variable(set_, missing):
    env = {**DAV_EMPTY, **set_}
    assert not calendar_disabled(env)
    assert [name for name, _ in failures(env, ['DAV_SERVER', 'DAV_USER', 'DAV_PASSWORD'])] == missing


@pytest.mark.parametrize('value, expected', [
    ('https://dav.example.org', DavServer('dav.example.org', 443, '/')),
    ('https://dav.example.org/', DavServer('dav.example.org', 443, '/')),
    ('https://DAV.Example.org:8443/radicale', DavServer('dav.example.org', 8443, '/radicale/')),
    ('https://dav.example.org/a/b/', DavServer('dav.example.org', 443, '/a/b/')),
    ('https://radicale:5232/', DavServer('radicale', 5232, '/')),
    ('https://dav.example.org:65535/', DavServer('dav.example.org', 65535, '/')),
])
def test_dav_server_valid_forms(value, expected):
    assert parse_dav_server(value) == expected
    assert CHECKS['DAV_SERVER']({**VALID, 'DAV_SERVER': value}) is None


@pytest.mark.parametrize('value', [
    'http://dav.example.org/', 'ftp://dav.example.org/', 'dav.example.org', 'https://',
    'https://192.0.2.10/', 'https://[2001:db8::1]/', 'https://localhost/', 'https://dav.localhost/',
    'https://user:pw@dav.example.org/', 'https://user@dav.example.org/', 'https://dav.example.org/?a=1',
    'https://dav.example.org/#x', 'https://dav.example.org:0/', 'https://dav.example.org:65536/',
    'https://dav.example.org:0443/', 'https://dav.example.org/a/../b/', 'https://dav.example.org//a/',
    'https://dav.example.org/a/./b/', 'https://dav.example.org/a%2f/', 'https://dav_x.example.org/',
    'https://-dav.example.org/', 'https://dav.example.org /', 'https://1.2.3.4/', 'https://dav.123/',
    'https://dav.example.org/a b/',
])
def test_dav_server_invalid_forms(value):
    with pytest.raises(ValueError) as error:
        parse_dav_server(value)
    assert value not in str(error.value)
    rule = CHECKS['DAV_SERVER']({**VALID, 'DAV_SERVER': value})
    assert rule and (value not in rule or value == 'https://')  # the rule text itself names the scheme


@pytest.mark.parametrize('host', ['panda.uni-paderborn.de', 'paul.uni-paderborn.de', 'www.uni-paderborn.de',
                                  'videos.uni-paderborn.de', 'paul-dsf.uni-paderborn.de', 'dav.uni-paderborn.de',
                                  'uni-paderborn.de', 'dav.upb.de', 'upb.de', 'www.youtube.com', 'youtube.com',
                                  'youtu.be', 'rr1.googlevideo.com', 'x.youtu.be'])
def test_dav_server_never_a_policy_host(host):
    rule = CHECKS['DAV_SERVER']({**VALID, 'DAV_SERVER': f'https://{host}/'})
    assert rule == 'must not name a host of PANDA, PAUL, the university web or YouTube'
    assert host not in rule
    assert CHECKS['DAV_SERVER']({**VALID, 'DAV_SERVER': 'https://notupb.de/'}) is None


@pytest.mark.parametrize('value', ['a', 'upb-sync', 'user.name@example_1', 'x' * 128])
def test_dav_user_valid(value):
    assert CHECKS['DAV_USER']({**VALID, 'DAV_USER': value}) is None


@pytest.mark.parametrize('value', ['x' * 129, 'user name', 'user/name', 'ü', 'user\n', 'a:b'])
def test_dav_user_invalid(value):
    rule = CHECKS['DAV_USER']({**VALID, 'DAV_USER': value})
    assert rule and value not in rule


@pytest.mark.parametrize('value', ['abc', 'syn\nthetic', 'syn\rthetic', 'syn\x00thetic', 'syn thetic'])
def test_dav_password_invalid(value):
    assert CHECKS['DAV_PASSWORD']({**VALID, 'DAV_PASSWORD': value})


def test_dav_password_special_characters_pass():
    assert CHECKS['DAV_PASSWORD']({**VALID, 'DAV_PASSWORD': 'a$b"c\\d #e\'f g=hü'}) is None


def test_rule_texts_are_fixed_and_english():
    rules = set()
    env_bad = {'IMT_USER': '', 'IMT_PASS': 'x', 'SYNC_SOURCE': 'x', 'PANDA_COURSE': 'x',
               'SYNC_SEMESTERS': 'x', 'SYNC_EXTRA_COURSES': 'x', 'SYNC_FACULTIES': 'x', 'SYNC_SCHEDULE': 'x',
               'VIDEO_PRESET': 'x', 'VIDEO_THREADS': 'x', 'SYNC_UID': 'x', 'SYNC_GID': 'x',
               'DAV_SERVER': 'x', 'DAV_USER': ' ', 'DAV_PASSWORD': 'x', 'SYNCTHING_DEVICES': 'x',
               'VPN_CERTIFICATE': 'x', 'VPN_CERTIFICATE_PASSWORD': 'x'}
    for name, rule in failures(env_bad, VARIABLES):
        rules.add(rule)
        assert rule.isascii() and 'x' not in rule.split(), (name, rule)
    assert len(failures(env_bad, VARIABLES)) == len(VARIABLES)
    assert env_checks.has_control('\x1b') and not env_checks.has_control('ü')


def test_old_selection_variables_are_not_checked_ud14():
    """D157: validate-env checks neither of the two old selection variables."""
    assert 'PANDA_QUELLE' not in CHECKS and 'PANDA_KURS' not in CHECKS


def test_video_max_mib_is_not_checked_ud22():
    """D159: no size limit; validate-env does not check VIDEO_MAX_MIB."""
    assert 'VIDEO_MAX_MIB' not in CHECKS


# OC1 (plan operator-config §3.1; D170, D171, D214): the semester window and the extra courses.

FIFTY = ','.join(str(n) for n in range(1001, 1051))


@pytest.mark.parametrize('value, valid', [
    *[(v, True) for v in ('1', '2', '9', '10', '99')],
    *[(v, False) for v in ('', '0', '00', '01', '100', '-1', ' 1', '1 ', '1.0', 'abc', '\u0661', '1\n', '+1')],
])
def test_sync_semesters_oc1(value, valid):
    rule = CHECKS['SYNC_SEMESTERS']({**VALID, 'SYNC_SEMESTERS': value})
    if valid:
        assert rule is None, value
    else:
        assert rule == 'must be a number from 1 to 99', value


@pytest.mark.parametrize('value, valid', [
    *[(v, True) for v in ('', '7', '12,345', FIFTY, '9' * 18, '1,' + '9' * 18)],
    *[(v, False) for v in ('0', '12,', ',12', '12,,13', '12 ,13', '12, 13', '12,12', FIFTY + ',2000', '9' * 19,
                          '1e3', ' ', '012', '12;13', '\u0661', '7\n', '-7')],
])
def test_sync_extra_courses_oc1(value, valid):
    rule = CHECKS['SYNC_EXTRA_COURSES']({**VALID, 'SYNC_EXTRA_COURSES': value})
    if valid:
        assert rule is None, value
    else:
        assert rule == 'must be empty or up to 50 different positive course IDs separated by commas', value


def test_course_selection_returns_the_checked_values_oc1():
    assert env_checks.course_selection({}) == (1, frozenset())
    assert env_checks.course_selection({'SYNC_SEMESTERS': '3', 'SYNC_EXTRA_COURSES': '12,345'}) == (
        3, frozenset({12, 345}))
    assert env_checks.course_selection({'SYNC_SEMESTERS': '99', 'SYNC_EXTRA_COURSES': ''}) == (99, frozenset())


@pytest.mark.parametrize('env', [{'SYNC_SEMESTERS': '0'}, {'SYNC_SEMESTERS': ''},
                                 {'SYNC_EXTRA_COURSES': '12,12'}, {'SYNC_EXTRA_COURSES': 'synthetic-secret-value'}])
def test_course_selection_raises_without_the_value_oc1(env):
    with pytest.raises(ValueError) as error:
        env_checks.course_selection(env)
    assert error.value.args == ()


# OC7 (plan operator-config §4, OC-R2): one table of defaults; a missing variable and its default act alike.

def test_defaults_table_names_every_checked_variable_oc7():
    assert set(env_checks.DEFAULTS) == set(CHECKS)
    assert all(isinstance(v, str) for v in env_checks.DEFAULTS.values())


@pytest.mark.parametrize('name', VARIABLES)
def test_missing_and_default_give_the_same_check_result_oc7(name):
    base = {**VALID}
    base.pop(name)
    assert CHECKS[name](base) == CHECKS[name]({**base, name: env_checks.DEFAULTS[name]})


def test_service_readers_read_missing_as_default_oc7():
    from upb_sync_core.secret.register import SecretRegister
    from upb_sync_calendar_sync import config
    from upb_sync_encode_videos import encoder_settings
    defaults = env_checks.DEFAULTS
    assert env_checks.course_selection({}) == env_checks.course_selection(
        {n: defaults[n] for n in ('SYNC_SEMESTERS', 'SYNC_EXTRA_COURSES')})
    assert encoder_settings.read({}) == encoder_settings.read(
        {n: defaults[n] for n in ('VIDEO_PRESET', 'VIDEO_THREADS')})
    assert encoder_settings.read({}) == encoder_settings.EncoderSettings(defaults['VIDEO_PRESET'], defaults['VIDEO_THREADS'])
    assert config.load({}, SecretRegister()) is None
    assert config.load({n: defaults[n] for n in env_checks.DAV}, SecretRegister()) is None


# SCH4 (plan scheduler §3.2; D190): SYNC_SCHEDULE with the parser of the scheduler, daily 03:00 by default.

def test_sync_schedule_default_is_daily_at_three_sch4():
    assert env_checks.DEFAULTS['SYNC_SCHEDULE'] == '0 3 * * *'
    for env in ({}, {'SYNC_SCHEDULE': ''}, {'SYNC_SCHEDULE': '0 3 * * *'}):
        assert env_checks.sync_schedule(env) is None, env
        assert env_checks.schedule(env) == env_checks.schedule({'SYNC_SCHEDULE': '0 3 * * *'})
    assert env_checks.schedule({'SYNC_SCHEDULE': '30 5 * * 0'}).minute == 30


@pytest.mark.parametrize('value, rule', [
    ('* * * * *', 'must name exactly one minute'),
    ('*/5 * * * *', 'must name exactly one minute'),
    ('0 3 * *', 'must be five cron fields: minute hour day month weekday'),
    ('0 3 * * SUN', 'must use numbers, *, a-b, lists and /n within the field limits'),
    ('0 0 30 2 *', 'never matches a calendar day'),
    ('0 3 * * 0' + ' ' * 112, 'must not be longer than 120 characters'),
])
def test_sync_schedule_rule_without_value_sch4(value, rule):
    assert env_checks.sync_schedule({'SYNC_SCHEDULE': value}) == rule
    assert CHECKS['SYNC_SCHEDULE']({**VALID, 'SYNC_SCHEDULE': value}) == rule
    from upb_sync_core.schedule import ScheduleInvalid
    with pytest.raises(ScheduleInvalid) as raised:
        env_checks.schedule({'SYNC_SCHEDULE': value})
    assert raised.value.args == (rule,)


# CT14 (plan calendar-tweaks §5.1; D342, D349): the faculties of the deadline rules, non-kw by default.

FACULTIES_RULE = 'must be non-kw, kw or both, comma-separated'


@pytest.mark.parametrize('value, expected', [
    ('', frozenset({'non-kw'})), ('non-kw', frozenset({'non-kw'})), ('kw', frozenset({'kw'})),
    ('non-kw,kw', frozenset({'non-kw', 'kw'})), ('kw,non-kw', frozenset({'non-kw', 'kw'})),
])
def test_sync_faculties_valid_ct14(value, expected):
    assert CHECKS['SYNC_FACULTIES']({**VALID, 'SYNC_FACULTIES': value}) is None
    assert env_checks.faculties({'SYNC_FACULTIES': value}) == expected


@pytest.mark.parametrize('value', ['KW', 'kw,kw', 'non-kw,non-kw', 'kw, non-kw', 'wiwi', ',kw', 'kw,', 'kw\n',
                                   'kw\x00', 'non-kw,kw,kw', ' kw', 'nonkw', 'non-kw;kw'])
def test_sync_faculties_invalid_without_the_value_ct14(value):
    assert CHECKS['SYNC_FACULTIES']({**VALID, 'SYNC_FACULTIES': value}) == FACULTIES_RULE
    with pytest.raises(ValueError) as error:
        env_checks.faculties({'SYNC_FACULTIES': value})
    assert error.value.args == ()


def test_sync_faculties_default_is_non_kw_ct14():
    assert env_checks.DEFAULTS['SYNC_FACULTIES'] == 'non-kw'
    assert env_checks.faculties({}) == frozenset({'non-kw'}) and CHECKS['SYNC_FACULTIES']({}) is None


# DS1 (plan device-sync §5.1; D394): SYNCTHING_DEVICES, empty or up to 20 different Syncthing device IDs.

# Real IDs from probe P1 (plan device-sync §11 step 0): `syncthing generate` in the pinned image, keys discarded.
P1_IDS = ['N3XOSHR-2VWR77S-TSUZJQS-NZ2MEP2-PJM32WI-FXFNIH6-6Z6XQSA-FS7TKAL',
          'J55VIPK-B4ZIHPO-7TRC4B3-LB46WJI-TA6R2SV-I2NHVNV-WJZGQO4-MKZ3UQC',
          'VPKIDQ6-R3NOKXA-LHPKE6J-ODSQHAY-3HAX47M-67UNBDK-X567SRT-DHNVFQT']
DEVICES_RULE = 'must be empty or up to 20 different device IDs (name=ID allowed), separated by commas'
ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'


def _check_character(block):
    """`luhn32` of lib/protocol/luhn.go, written out separately from env_checks; the P1 IDs confirm it."""
    total = 0
    for position, character in enumerate(block):
        addend = ALPHABET.index(character) * (2 if position % 2 else 1)
        total += addend // 32 + addend % 32
    return ALPHABET[-total % 32]


def _device_id(data):
    """The display form of 52 data characters: four blocks of 13 plus check character, groups of seven."""
    raw = ''.join(data[i:i + 13] + _check_character(data[i:i + 13]) for i in range(0, 52, 13))
    return '-'.join(raw[i:i + 7] for i in range(0, 56, 7))


def _with_check(device_id, block, character):
    """`device_id` with the check character of `block` (0–3) replaced."""
    raw = list(device_id.replace('-', ''))
    raw[block * 14 + 13] = character
    return '-'.join(''.join(raw[i:i + 7]) for i in range(0, 56, 7))


SYNTHETIC = [_device_id((ALPHABET[n] + ALPHABET[(n * 7) % 32]) * 26) for n in range(21)]


def test_the_check_character_helper_reproduces_the_probe_ids_ds1():
    for device_id in P1_IDS:
        assert _device_id(''.join(device_id.replace('-', '')[i:i + 13] for i in range(0, 56, 14))) == device_id
    assert len(set(SYNTHETIC)) == 21


@pytest.mark.parametrize('value', [
    '', P1_IDS[0], ','.join(P1_IDS), f'laptop={P1_IDS[0]}', f'laptop={P1_IDS[0]},{P1_IDS[1]},phone.2_x-y={P1_IDS[2]}',
    ','.join(SYNTHETIC[:20]), ','.join(f'd{n}={i}' for n, i in enumerate(SYNTHETIC[:20])), f'{"a" * 32}={P1_IDS[0]}',
    f'9={P1_IDS[0]}',
])
def test_syncthing_devices_valid_ds1(value):
    assert CHECKS['SYNCTHING_DEVICES']({**VALID, 'SYNCTHING_DEVICES': value}) is None, value


@pytest.mark.parametrize('value', [
    ','.join(SYNTHETIC),  # 21 entries
    P1_IDS[0].lower(), P1_IDS[0].replace('-', ''), P1_IDS[0] + '-AAAAAAA', P1_IDS[0][:-8],
    P1_IDS[0].replace('N3XOSHR', 'N3XOSH0'), P1_IDS[0].replace('N3XOSHR', 'N3XOSH1'),
    P1_IDS[0].replace('N3XOSHR', 'N3XOSH8'),
    *[_with_check(P1_IDS[0], block, 'A' if P1_IDS[0].replace('-', '')[block * 14 + 13] != 'A' else 'B')
      for block in range(4)],
    f' {P1_IDS[0]}', f'{P1_IDS[0]} ', f'{P1_IDS[0]}, {P1_IDS[1]}', f'{P1_IDS[0]},,{P1_IDS[1]}', f'{P1_IDS[0]},',
    f',{P1_IDS[0]}', ',', f'{P1_IDS[0]},{P1_IDS[0]}', f'a={P1_IDS[0]},b={P1_IDS[0]}', f'a={P1_IDS[0]},{P1_IDS[0]}',
    f'a={P1_IDS[0]},a={P1_IDS[1]}', f'my laptop={P1_IDS[0]}', f'{"a" * 33}={P1_IDS[0]}', f'={P1_IDS[0]}',
    f'-a={P1_IDS[0]}', f'.a={P1_IDS[0]}', f'lap=top={P1_IDS[0]}', f'laptöp={P1_IDS[0]}', f'laptop={P1_IDS[0]}=',
    'laptop', f'{P1_IDS[0]}\n', 'synthetic-secret-value',
])
def test_syncthing_devices_invalid_without_the_value_ds1(value):
    rule = CHECKS['SYNCTHING_DEVICES']({**VALID, 'SYNCTHING_DEVICES': value})
    assert rule == DEVICES_RULE, value
    for part in value.replace('=', ',').split(','):
        assert len(part) < 2 or part.strip() not in rule, value


def test_syncthing_devices_list_returns_the_checked_pairs_ds1():
    assert env_checks.syncthing_devices_list({}) == []
    assert env_checks.syncthing_devices_list({'SYNCTHING_DEVICES': ''}) == []
    value = f'laptop={P1_IDS[0]},{P1_IDS[1]},phone={P1_IDS[2]}'
    assert env_checks.syncthing_devices_list({'SYNCTHING_DEVICES': value}) == [
        ('laptop', P1_IDS[0]), (None, P1_IDS[1]), ('phone', P1_IDS[2])]


@pytest.mark.parametrize('value', [P1_IDS[0].lower(), f'{P1_IDS[0]},{P1_IDS[0]}', 'synthetic-secret-value'])
def test_syncthing_devices_list_raises_without_the_value_ds1(value):
    with pytest.raises(ValueError) as error:
        env_checks.syncthing_devices_list({'SYNCTHING_DEVICES': value})
    assert error.value.args == ()


def test_no_gui_password_variable_ds2():
    """DS2 (plan device-sync §5.2; D400): the GUI password is generated per start, never configured."""
    from upb_sync_util import validate_env
    assert 'SYNCTHING_GUI_PASSWORD' not in CHECKS and 'SYNCTHING_GUI_PASSWORD' not in env_checks.DEFAULTS
    assert 'SYNCTHING_GUI_PASSWORD' not in validate_env.SECRETS
    assert env_checks.DEFAULTS['SYNCTHING_DEVICES'] == ''


# VPN1 (plan vpn §4, §10; D434): VPN_CERTIFICATE and VPN_CERTIFICATE_PASSWORD, both empty or both valid.

CERTIFICATE_RULE = 'must be the network certificate (.p12) as one line of standard Base64, 1 to 65536 bytes'
VPN_MISSING = 'must be set when another VPN_* variable is set'
VPN = ['VPN_CERTIFICATE', 'VPN_CERTIFICATE_PASSWORD']


def _certificate(size):
    """Synthetic bytes of a DER sequence (first byte 0x30), as one line of standard Base64."""
    return base64.b64encode(bytes([0x30]) + bytes((n * 7 + 3) % 256 for n in range(size - 1))).decode()


SET_VPN = {'VPN_CERTIFICATE': _certificate(2600), 'VPN_CERTIFICATE_PASSWORD': 'synthetic-import-pass'}


@pytest.mark.parametrize('env', [{}, {'VPN_CERTIFICATE': '', 'VPN_CERTIFICATE_PASSWORD': ''}, {'VPN_CERTIFICATE': ''}])
def test_vpn_both_empty_is_valid_vpn1(env):
    assert failures(env, VPN) == []
    assert env_checks.DEFAULTS['VPN_CERTIFICATE'] == env_checks.DEFAULTS['VPN_CERTIFICATE_PASSWORD'] == ''


@pytest.mark.parametrize('set_, missing', [
    ({'VPN_CERTIFICATE': SET_VPN['VPN_CERTIFICATE']}, 'VPN_CERTIFICATE_PASSWORD'),
    ({'VPN_CERTIFICATE_PASSWORD': SET_VPN['VPN_CERTIFICATE_PASSWORD']}, 'VPN_CERTIFICATE'),
])
def test_vpn_only_one_set_names_the_missing_one_vpn1(set_, missing):
    assert failures({**VALID, **set_}, VPN) == [(missing, VPN_MISSING)]


@pytest.mark.parametrize('size', [1, 2, 3, 4, 2600, 65535, 65536])
def test_vpn_certificate_valid_vpn1(size):
    assert failures({**VALID, **SET_VPN, 'VPN_CERTIFICATE': _certificate(size)}, VPN) == []


@pytest.mark.parametrize('value', [
    _certificate(2600)[:100] + ' ' + _certificate(2600)[100:], ' ' + _certificate(30), _certificate(30) + ' ',
    _certificate(30) + '\n', _certificate(30)[:40] + '\n' + _certificate(30)[40:], _certificate(30) + '\r',
    '\t' + _certificate(30), 'MAAA-AAA', 'MAAA_AAA', 'MAAA.AAA',
    _certificate(48)[:-4] + 'AA*=', 'MA=', 'MA', 'MA===', 'MAA', 'M===', '====', '=', 'MDAw=', 'MD==MDAw',
    _certificate(65537), base64.b64encode(b'\x31' + bytes(40)).decode(), base64.b64encode(bytes(3)).decode(),
    'synthetic-certificate-value', 'ü' + _certificate(30), _certificate(30) + '\x00',
], ids=lambda value: f'length-{len(value)}')
def test_vpn_certificate_invalid_without_the_value_vpn1(value):
    rule = CHECKS['VPN_CERTIFICATE']({**VALID, **SET_VPN, 'VPN_CERTIFICATE': value})
    assert rule == CERTIFICATE_RULE, value[:20]
    assert CHECKS['VPN_CERTIFICATE_PASSWORD']({**VALID, **SET_VPN, 'VPN_CERTIFICATE': value}) is None
    for part in value.split():
        assert len(part) < 4 or part not in rule, value[:20]


@pytest.mark.parametrize('value', ['syn\tthetic', 'syn\x85x', 'syn\u2028x', 'x\x7fyz', 'abc', 'syn\nthetic'])
def test_vpn_certificate_password_like_imt_pass_vpn1(value):
    rule = CHECKS['VPN_CERTIFICATE_PASSWORD']({**VALID, **SET_VPN, 'VPN_CERTIFICATE_PASSWORD': value})
    assert rule == CHECKS['IMT_PASS']({**VALID, 'IMT_PASS': value}) and rule
    assert value not in rule


def test_vpn_certificate_password_special_characters_pass_vpn1():
    for value in ('a$b"c\\d #e\'f g=hü', 'abcd'):
        assert CHECKS['VPN_CERTIFICATE_PASSWORD']({**VALID, **SET_VPN, 'VPN_CERTIFICATE_PASSWORD': value}) is None
