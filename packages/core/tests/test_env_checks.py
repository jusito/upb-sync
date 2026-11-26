"""CS1, CS20 (plan calendar-sync §3, §3b; D96, D102, D115, D116): one named check per variable.

A check returns None or a fixed rule text; never the value.
"""

import base64

import pytest

from upb_sync_core import env_checks
from upb_sync_core.env_checks import CHECKS, DavServer, calendar_disabled, failures, parse_dav_server

VARIABLES = ['IMT_USER', 'IMT_PASS', 'SYNC_SOURCE', 'SYNC_SEMESTERS', 'SYNC_EXTRA_COURSES',
             'SYNC_FACULTIES', 'SYNC_SCHEDULE', 'SYNC_VIDEOS', 'VIDEO_PRESET', 'VIDEO_THREADS', 'SYNC_UID', 'SYNC_GID',
             'DAV_SERVER', 'DAV_USER', 'DAV_PASSWORD', 'CALENDAR_SESSIONS', 'CALENDAR_DEADLINES', 'CALENDAR_TASKS',
             'CALENDAR_REVIEW_TASKS', 'CALENDAR_REMINDER_DAYS', 'SYNCTHING_DEVICES', 'VPN_CERTIFICATE', 'VPN_CERTIFICATE_PASSWORD']
VALID = {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic-pass', 'SYNC_SOURCE': '',
         'SYNC_SEMESTERS': '1', 'SYNC_EXTRA_COURSES': '', 'SYNC_FACULTIES': 'non-kw', 'SYNC_SCHEDULE': '0 3 * * *',
         'SYNC_VIDEOS': 'on', 'VIDEO_PRESET': 'veryslow', 'VIDEO_THREADS': 'auto',
         'SYNC_UID': '1000', 'SYNC_GID': '1000',
         'DAV_SERVER': 'https://dav.example.org/', 'DAV_USER': 'upb-sync', 'DAV_PASSWORD': 'synthetic-dav',
         'CALENDAR_SESSIONS': 'on', 'CALENDAR_DEADLINES': 'both', 'CALENDAR_TASKS': 'on',
         'CALENDAR_REVIEW_TASKS': 'on', 'CALENDAR_REMINDER_DAYS': '1', 'SYNCTHING_DEVICES': '', 'VPN_CERTIFICATE': '', 'VPN_CERTIFICATE_PASSWORD': ''}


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
    for name in ('VIDEO_PRESET', 'VIDEO_THREADS', 'SYNC_UID', 'SYNC_GID', 'SYNC_SOURCE',
                 'SYNC_SEMESTERS', 'SYNC_EXTRA_COURSES', 'SYNC_FACULTIES', 'SYNC_SCHEDULE', 'SYNC_VIDEOS', 'SYNCTHING_DEVICES',
                 'CALENDAR_SESSIONS', 'CALENDAR_DEADLINES', 'CALENDAR_TASKS', 'CALENDAR_REVIEW_TASKS',
                 'CALENDAR_REMINDER_DAYS', 'VPN_CERTIFICATE', 'VPN_CERTIFICATE_PASSWORD'):
        assert CHECKS[name]({}) is None, name
    assert CHECKS['IMT_USER']({}) and CHECKS['IMT_PASS']({})


def test_panda_course_is_gone_d500():
    """D500 (plan readme-slim): no check and no default; a left-over value passes every check."""
    assert 'PANDA_COURSE' not in CHECKS and 'PANDA_COURSE' not in env_checks.DEFAULTS
    assert failures({**VALID, 'PANDA_COURSE': 'x', 'SYNC_SOURCE': 'paul'}, VARIABLES) == []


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
    env_bad = {'IMT_USER': '', 'IMT_PASS': 'x', 'SYNC_SOURCE': 'x',
               'SYNC_SEMESTERS': 'x', 'SYNC_EXTRA_COURSES': 'x', 'SYNC_FACULTIES': 'x', 'SYNC_SCHEDULE': 'x',
               'SYNC_VIDEOS': 'x', 'VIDEO_PRESET': 'x', 'VIDEO_THREADS': 'x', 'SYNC_UID': 'x', 'SYNC_GID': 'x',
               'DAV_SERVER': 'x', 'DAV_USER': ' ', 'DAV_PASSWORD': 'x', 'CALENDAR_SESSIONS': 'x', 'CALENDAR_DEADLINES': 'x', 'CALENDAR_TASKS': 'x', 'CALENDAR_REVIEW_TASKS': 'x', 'CALENDAR_REMINDER_DAYS': 'x',
               'SYNCTHING_DEVICES': 'x',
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


# env-options (plan env-options §F, D590): SYNC_VIDEOS, on by default; empty is the default.

@pytest.mark.parametrize('value, expected', [('', True), ('on', True), ('off', False)])
def test_sync_videos_valid_eo6(value, expected):
    assert CHECKS['SYNC_VIDEOS']({**VALID, 'SYNC_VIDEOS': value}) is None
    assert env_checks.videos({'SYNC_VIDEOS': value}) is expected


@pytest.mark.parametrize('value', ['ON', 'Off', 'yes', '0', 'false', 'on ', 'off\n'])
def test_sync_videos_invalid_without_the_value_eo6(value):
    assert CHECKS['SYNC_VIDEOS']({**VALID, 'SYNC_VIDEOS': value}) == 'must be on or off'
    with pytest.raises(ValueError) as error:
        env_checks.videos({'SYNC_VIDEOS': value})
    assert error.value.args == ()


def test_sync_videos_default_is_on_eo6():
    assert env_checks.DEFAULTS['SYNC_VIDEOS'] == 'on' and env_checks.videos({}) is True


# env-options (plan env-options §G, D586): the switches of the calendar service, on by default; empty is the default.

SWITCHES = {'CALENDAR_SESSIONS': 'sessions', 'CALENDAR_TASKS': 'tasks', 'CALENDAR_REVIEW_TASKS': 'review_tasks'}


@pytest.mark.parametrize('name', SWITCHES)
@pytest.mark.parametrize('value, expected', [('', True), ('on', True), ('off', False)])
def test_calendar_switch_valid_eo1(name, value, expected):
    assert CHECKS[name]({**VALID, name: value}) is None
    assert getattr(env_checks.calendar_options({name: value}), SWITCHES[name]) is expected


@pytest.mark.parametrize('name', SWITCHES)
@pytest.mark.parametrize('value', ['ON', 'Off', 'yes', '1', 'true', 'on ', ' off', 'on\n', 'auto'])
def test_calendar_switch_invalid_without_the_value_eo1(name, value):
    assert CHECKS[name]({**VALID, name: value}) == 'must be on or off'
    with pytest.raises(ValueError) as error:
        env_checks.calendar_options({name: value})
    assert error.value.args == ()


def test_calendar_options_default_eo1():
    for name in SWITCHES:
        assert env_checks.DEFAULTS[name] == 'on' and CHECKS[name]({}) is None
    assert env_checks.calendar_options({}) == env_checks.CalendarOptions(sessions=True, deadlines='both',
                                                                         tasks=True, review_tasks=True,
                                                                         reminder_days=1)


@pytest.mark.parametrize('value, expected', [('', 'both'), ('both', 'both'), ('start', 'start'), ('end', 'end'),
                                             ('off', 'off')])
def test_calendar_deadlines_valid_eo3(value, expected):
    assert CHECKS['CALENDAR_DEADLINES']({**VALID, 'CALENDAR_DEADLINES': value}) is None
    assert env_checks.calendar_options({'CALENDAR_DEADLINES': value}).deadlines == expected


@pytest.mark.parametrize('value, expected', [('', 1), ('0', 0), ('1', 1), ('7', 7), ('30', 30)])
def test_calendar_reminder_days_valid_eo5(value, expected):
    assert CHECKS['CALENDAR_REMINDER_DAYS']({**VALID, 'CALENDAR_REMINDER_DAYS': value}) is None
    assert env_checks.calendar_options({'CALENDAR_REMINDER_DAYS': value}).reminder_days == expected


@pytest.mark.parametrize('value', ['31', '-1', '01', '00', '1.5', '1 ', ' 1', 'x', 'off', '3\n', '٣', '100'])
def test_calendar_reminder_days_invalid_without_the_value_eo5(value):
    assert CHECKS['CALENDAR_REMINDER_DAYS']({**VALID, 'CALENDAR_REMINDER_DAYS': value}) == 'must be a number from 0 to 30'
    with pytest.raises(ValueError) as error:
        env_checks.calendar_options({'CALENDAR_REMINDER_DAYS': value})
    assert error.value.args == ()


@pytest.mark.parametrize('value', ['on', 'BOTH', 'Start', 'begin', 'both ', 'start,end', 'none', '1'])
def test_calendar_deadlines_invalid_without_the_value_eo3(value):
    assert CHECKS['CALENDAR_DEADLINES']({**VALID, 'CALENDAR_DEADLINES': value}) == 'must be both, start, end or off'
    with pytest.raises(ValueError) as error:
        env_checks.calendar_options({'CALENDAR_DEADLINES': value})
    assert error.value.args == ()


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


# VPN1 (plan vpn §4, §10; D434) and plan vpn-usability (D511, D512): VPN_CERTIFICATE is the Base64 of a PKCS#12 or
# PEM file, whitespace allowed; the checks name a fixed class like the halt reasons of the service vpn, never a value.

NOT_BASE64 = ('must be the Base64 of the certificate file (.p12, .pfx or .pem), 1 to 65536 bytes; spaces and line '
              'breaks are allowed (certificate_not_base64)')
TRUNCATED = ('is cut off, the file is shorter than its header says; a value with line breaks must stand in double '
             'quotes (certificate_truncated)')
FORMAT_UNKNOWN = ('must be a PKCS#12 file (.p12, .pfx) or a PEM file with certificate and private key '
                  '(certificate_format_unknown)')
KEY_MISSING = 'the PEM file has no private key (certificate_key_missing)'
PASSWORD_WRONG = 'does not open the PKCS#12 file; write every $ as $$ (certificate_password_wrong)'
VPN_MISSING = 'must be set when another VPN_* variable is set (credentials_missing)'
PASSWORD_MISSING = 'must be set for a PKCS#12 file or an encrypted key (credentials_missing)'
VPN = ['VPN_CERTIFICATE', 'VPN_CERTIFICATE_PASSWORD']
IMPORT_SECRET = 'synthetic-import $x "y" ü'


def _pfx(size):
    """Synthetic PKCS#12 shape without MAC: SEQUENCE { INTEGER 3, ContentInfo }, `size` bytes in total."""
    body = bytes([0x02, 0x01, 0x03]) + bytes((n * 7 + 3) % 256 for n in range(max(size - 7, 0)))
    head = bytes([0x30, 0x82]) + len(body).to_bytes(2, 'big') if len(body) > 127 else bytes([0x30, len(body)])
    return head + body


def _b64(raw):
    return base64.b64encode(raw).decode()


SET_VPN = {'VPN_CERTIFICATE': _b64(_pfx(2600)), 'VPN_CERTIFICATE_PASSWORD': 'synthetic-import-pass'}


@pytest.fixture(scope='module')
def pki(tmp_path_factory):
    from helpers import vpn_certificates
    if not vpn_certificates.available():
        pytest.skip('openssl not available')
    return vpn_certificates.make(tmp_path_factory.mktemp('pki'), IMPORT_SECRET)


def _with(raw, secret=IMPORT_SECRET):
    return {**VALID, 'VPN_CERTIFICATE': _b64(raw), 'VPN_CERTIFICATE_PASSWORD': secret}


@pytest.mark.parametrize('env', [{}, {'VPN_CERTIFICATE': '', 'VPN_CERTIFICATE_PASSWORD': ''}, {'VPN_CERTIFICATE': ''}])
def test_vpn_both_empty_is_valid_vpn1(env):
    assert failures(env, VPN) == []
    assert env_checks.DEFAULTS['VPN_CERTIFICATE'] == env_checks.DEFAULTS['VPN_CERTIFICATE_PASSWORD'] == ''


@pytest.mark.parametrize('set_, missing', [
    ({'VPN_CERTIFICATE': SET_VPN['VPN_CERTIFICATE']}, ('VPN_CERTIFICATE_PASSWORD', PASSWORD_MISSING)),
    ({'VPN_CERTIFICATE_PASSWORD': SET_VPN['VPN_CERTIFICATE_PASSWORD']}, ('VPN_CERTIFICATE', VPN_MISSING)),
])
def test_vpn_only_one_set_names_the_missing_one_vpn1(set_, missing):
    assert failures({**VALID, **set_}, VPN) == [missing]


@pytest.mark.parametrize('size', [8, 9, 130, 2600, 65535, 65536])
def test_vpn_certificate_valid_shape_vpn1(size):
    assert failures({**VALID, **SET_VPN, 'VPN_CERTIFICATE': _b64(_pfx(size))}, VPN) == []


@pytest.mark.parametrize('value', [
    _b64(_pfx(2600))[:100] + ' ' + _b64(_pfx(2600))[100:], ' ' + _b64(_pfx(30)), _b64(_pfx(30)) + ' ',
    _b64(_pfx(30)) + '\n', _b64(_pfx(30))[:40] + '\n' + _b64(_pfx(30))[40:], _b64(_pfx(30)) + '\r\n',
    '\t' + _b64(_pfx(30)), '\n'.join(_b64(_pfx(3000))[i:i + 76] for i in range(0, 4000, 76)),
    '\n'.join(_b64(_pfx(3000))[i:i + 64] for i in range(0, 4000, 64)) + '\n',
], ids=lambda value: f'length-{len(value)}')
def test_vpn_certificate_whitespace_and_line_breaks_allowed_d511(value):
    assert CHECKS['VPN_CERTIFICATE']({**VALID, **SET_VPN, 'VPN_CERTIFICATE': value}) is None


@pytest.mark.parametrize('value', [
    'MAAA-AAA', 'MAAA_AAA', 'MAAA.AAA', _b64(_pfx(48))[:-4] + 'AA*=', 'MA=', 'MA', 'MA===', 'MAA', 'M===', '====',
    '=', 'MDAw=', 'MD==MDAw', _b64(_pfx(65537)), 'synthetic-certificate-value', 'ü' + _b64(_pfx(30)),
    _b64(_pfx(30)) + '\x00', '-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----',
], ids=lambda value: f'length-{len(value)}')
def test_vpn_certificate_not_base64_without_the_value_d512(value):
    rule = CHECKS['VPN_CERTIFICATE']({**VALID, **SET_VPN, 'VPN_CERTIFICATE': value})
    assert rule == NOT_BASE64, value[:20]
    assert CHECKS['VPN_CERTIFICATE_PASSWORD']({**VALID, **SET_VPN, 'VPN_CERTIFICATE': value}) is None
    for part in value.split():
        assert len(part) < 4 or part not in rule, value[:20]


@pytest.mark.parametrize('raw', [
    _pfx(2600)[:1500], _pfx(2600)[:57], bytes([0x30, 0x82, 0x0a]), bytes([0x30, 0x84, 0, 1, 0, 0, 2, 1, 3]),
], ids=['half', 'first-line', 'header', 'long'])
def test_vpn_certificate_cut_off_d512(raw):
    """GNU base64 wraps at 76 characters; unquoted in the .env, Compose keeps only the first line."""
    assert CHECKS['VPN_CERTIFICATE']({**VALID, **SET_VPN, 'VPN_CERTIFICATE': _b64(raw)}) == TRUNCATED


@pytest.mark.parametrize('raw', [
    bytes([0x31]) + bytes(40), bytes(3), bytes([0x30, 0x03, 0x02, 0x01, 0x02]), bytes([0x30, 0x03, 0x30, 0x01, 0x03]),
    bytes([0x30, 0x85, 1, 0, 0, 0, 0]), b'Bag Attributes\n-----BEGIN PRIVATE KEY-----\nMIIB\n-----END PRIVATE KEY-----\n',
    b'synthetic text without any block',
], ids=['set', 'zeros', 'version-2', 'sequence', 'length-5', 'pem-key-only', 'text'])
def test_vpn_certificate_format_unknown_d512(raw):
    assert CHECKS['VPN_CERTIFICATE']({**VALID, **SET_VPN, 'VPN_CERTIFICATE': _b64(raw)}) == FORMAT_UNKNOWN


@pytest.mark.parametrize('value', ['syn\tthetic', 'syn\x85x', 'syn x', 'x\x7fyz', 'abc', 'syn\nthetic'])
def test_vpn_certificate_password_like_imt_pass_vpn1(value):
    rule = CHECKS['VPN_CERTIFICATE_PASSWORD']({**VALID, **SET_VPN, 'VPN_CERTIFICATE_PASSWORD': value})
    assert rule == CHECKS['IMT_PASS']({**VALID, 'IMT_PASS': value}) and rule
    assert value not in rule


def test_vpn_certificate_password_special_characters_pass_vpn1():
    for value in ('a$b"c\\d #e\'f g=hü', 'abcd'):
        assert CHECKS['VPN_CERTIFICATE_PASSWORD']({**VALID, **SET_VPN, 'VPN_CERTIFICATE_PASSWORD': value}) is None


# Real files of the local openssl (helpers.vpn_certificates): every input form of D511.

@pytest.mark.parametrize('name', ['modern.p12', 'legacy.p12', 'plain.pem', 'encrypted.pem', 'traditional.pem',
                                  'expired.p12', 'expired.pem', 'certonly.p12'])
def test_vpn_input_forms_pass_d511(pki, name):
    """Expiry and a missing key in a .p12 are left to the service vpn (D512: no clock, no decryption here)."""
    assert failures(_with(pki[name]), VPN) == [], name


def test_vpn_wrapped_like_gnu_base64_passes_d511(pki):
    wrapped = '\n'.join(_b64(pki['legacy.p12'])[i:i + 76] for i in range(0, len(_b64(pki['legacy.p12'])), 76))
    assert failures({**_with(pki['legacy.p12']), 'VPN_CERTIFICATE': wrapped + '\n'}, VPN) == []


@pytest.mark.parametrize('name', ['modern.p12', 'legacy.p12', 'certonly.p12', 'expired.p12'])
@pytest.mark.parametrize('secret', ['synthetic-import $x "y" ', 'synthetic-import x "y" ü', 'other-synthetic'])
def test_vpn_wrong_password_for_a_p12_d512(pki, name, secret):
    """A single `$` that Compose swallowed changes the password; the MAC of the .p12 shows it without decryption."""
    assert failures(_with(pki[name], secret), VPN) == [('VPN_CERTIFICATE_PASSWORD', PASSWORD_WRONG)]


def test_vpn_wrong_password_for_a_pem_is_left_to_the_service_d512(pki):
    assert failures(_with(pki['encrypted.pem'], 'other-synthetic'), VPN) == []


def test_vpn_unencrypted_pem_needs_no_password_d511(pki):
    assert failures(_with(pki['plain.pem'], ''), VPN) == []
    assert failures(_with(pki['plain.pem'], 'ignored-synthetic'), VPN) == []


@pytest.mark.parametrize('name', ['modern.p12', 'legacy.p12', 'encrypted.pem', 'traditional.pem'])
def test_vpn_p12_and_encrypted_pem_need_the_password_d511(pki, name):
    assert failures(_with(pki[name], ''), VPN) == [('VPN_CERTIFICATE_PASSWORD', PASSWORD_MISSING)]


@pytest.mark.parametrize('name, rule', [('certonly.pem', KEY_MISSING), ('keyonly.pem', FORMAT_UNKNOWN),
                                        ('client.der', FORMAT_UNKNOWN), ('garbage', FORMAT_UNKNOWN)])
def test_vpn_broken_files_d512(pki, name, rule):
    assert failures(_with(pki[name]), VPN) == [('VPN_CERTIFICATE', rule)]


def test_vpn_mismatch_pem_is_left_to_the_service_d512(pki):
    """Whether a certificate belongs to the key needs the key itself; the service vpn checks that."""
    assert failures(_with(pki['mismatch.pem']), VPN) == []


# Review round 1 (VU-R1, VU-R2): the MAC check of a .p12 reads only a well-formed structure with a bounded iteration
# count; anything else is no statement (None), the service vpn decides with openssl.

def _split(data):
    """(tag, value) of each DER element in `data` (definite lengths, as openssl writes them)."""
    out, pos = [], 0
    while pos < len(data):
        tag, size, pos = data[pos], data[pos + 1], pos + 2
        if size & 0x80:
            count = size & 0x7F
            size, pos = int.from_bytes(data[pos:pos + count], 'big'), pos + count
        out.append((tag, data[pos:pos + size]))
        pos += size
    return out


def _encoded(tag, value):
    """One DER element with definite length (values below 64 KiB)."""
    size = len(value)
    return bytes([tag]) + (bytes([size]) if size < 0x80 else bytes([0x82]) + size.to_bytes(2, 'big')) + value


def _parts(raw):
    """(version, authSafe, MacData) as complete DER elements, and the three fields of MacData."""
    (_, pfx), = _split(raw)
    version, auth, mac = (_encoded(*part) for part in _split(pfx))
    return version, auth, [_encoded(*field) for field in _split(_split(mac)[0][1])]


def _pfx_of(*elements):
    return _encoded(0x30, b''.join(elements))


def _with_mac(raw, *fields):
    version, auth, _ = _parts(raw)
    return _pfx_of(version, auth, _encoded(0x30, b''.join(fields)))


def _iterations(raw, count):
    _, _, (digest, salt, _) = _parts(raw)
    return _with_mac(raw, digest, salt, _encoded(0x02, count.to_bytes((count.bit_length() + 8) // 8, 'big')))


def _within(seconds, call):
    import threading
    result = []
    worker = threading.Thread(target=lambda: result.append(call()), daemon=True)
    worker.start()
    worker.join(seconds)
    assert result, f'not done within {seconds} s'
    return result[0]


@pytest.fixture(scope='module')
def many_iterations(pki, tmp_path_factory):
    """Real .p12 files of the local openssl with the MAC iteration count at the bound and just above it."""
    import subprocess
    from upb_sync_core.vpn_certificate import MAX_MAC_ITERATIONS
    folder = tmp_path_factory.mktemp('iterations')
    (folder / 'plain.pem').write_bytes(pki['plain.pem'])
    (folder / 'secret').write_text(IMPORT_SECRET, encoding='utf-8')
    files = {}
    for count in (MAX_MAC_ITERATIONS, MAX_MAC_ITERATIONS + 1):
        subprocess.run(['openssl', 'pkcs12', '-export', '-in', 'plain.pem', '-iter', str(count), '-passout',
                        'file:secret', '-out', f'{count}.p12'], cwd=folder, check=True, capture_output=True,
                       stdin=subprocess.DEVNULL)
        files[count] = (folder / f'{count}.p12').read_bytes()
    return files


def test_vpn_mac_iteration_bound_covers_real_defaults_vu_r1():
    """OpenSSL writes 2048 iterations (PKCS12_DEFAULT_ITER), Java keytool 10000, before JDK 12 100000."""
    from upb_sync_core.vpn_certificate import MAX_MAC_ITERATIONS
    assert MAX_MAC_ITERATIONS == 1_000_000


@pytest.mark.parametrize('count', [2 ** 64, 2 ** 31, 1_000_001])
def test_vpn_mac_iterations_above_the_bound_are_no_statement_vu_r1(pki, count):
    """A crafted count must not block validate-env (and with it the whole project, D116)."""
    raw = _iterations(pki['modern.p12'], count)
    assert _within(5, lambda: failures(_with(raw, 'other-synthetic'), VPN)) == []


def test_vpn_mac_iterations_of_a_real_p12_at_and_above_the_bound_vu_r1(many_iterations):
    """Up to the bound the MAC shows a wrong password; above it validate-env says nothing and openssl decides."""
    from upb_sync_core.vpn_certificate import MAX_MAC_ITERATIONS
    at, above = many_iterations[MAX_MAC_ITERATIONS], many_iterations[MAX_MAC_ITERATIONS + 1]
    assert failures(_with(at), VPN) == []
    assert failures(_with(at, 'other-synthetic'), VPN) == [('VPN_CERTIFICATE_PASSWORD', PASSWORD_WRONG)]
    assert failures(_with(above), VPN) == []
    assert failures(_with(above, 'other-synthetic'), VPN) == []


def _malformed(raw):
    version, auth, (digest, salt, count) = _parts(raw)
    (_, algorithm), (_, expected) = _split(_split(digest)[0][1])
    (_, oid), (_, wrapped) = _split(_split(auth)[0][1])
    return {
        'mac-empty': _pfx_of(version, auth, _encoded(0x30, b'')),
        'mac-digest-only': _with_mac(raw, digest),
        'mac-digest-empty': _with_mac(raw, _encoded(0x30, b''), salt, count),
        'mac-digest-without-value': _with_mac(raw, _encoded(0x30, _encoded(0x30, algorithm)), salt, count),
        'mac-algorithm-empty': _with_mac(raw, _encoded(0x30, _encoded(0x30, b'') + _encoded(0x04, expected)), salt,
                                         count),
        'mac-algorithm-null-only': _with_mac(raw, _encoded(0x30, _encoded(0x30, b'\x05\x00')
                                                           + _encoded(0x04, expected)), salt, count),
        'mac-salt-as-integer': _with_mac(raw, digest, _encoded(0x02, b'\x01'), count),
        'mac-count-empty': _with_mac(raw, digest, salt, _encoded(0x02, b'')),
        'mac-count-negative': _with_mac(raw, digest, salt, _encoded(0x02, b'\x80')),
        'mac-count-zero': _with_mac(raw, digest, salt, _encoded(0x02, b'\x00')),
        'mac-extra-field': _with_mac(raw, digest, salt, count, _encoded(0x02, b'\x01')),
        'mac-not-a-sequence': _pfx_of(version, auth, _encoded(0x31, digest + salt + count)),
        'auth-empty': _pfx_of(version, _encoded(0x30, b''), _encoded(0x30, digest + salt + count)),
        'auth-oid-only': _pfx_of(version, _encoded(0x30, _encoded(0x06, oid)), _encoded(0x30, digest + salt + count)),
        'auth-content-empty': _pfx_of(version, _encoded(0x30, _encoded(0x06, oid) + _encoded(0xA0, b'')),
                                      _encoded(0x30, digest + salt + count)),
        'auth-content-twice': _pfx_of(version, _encoded(0x30, _encoded(0x06, oid) + _encoded(0xA0, wrapped + wrapped)),
                                      _encoded(0x30, digest + salt + count)),
        'pfx-extra-element': _pfx_of(version, auth, _encoded(0x30, digest + salt + count), _encoded(0x05, b'')),
    }


@pytest.mark.parametrize('case', [
    'mac-empty', 'mac-digest-only', 'mac-digest-empty', 'mac-digest-without-value', 'mac-algorithm-empty',
    'mac-algorithm-null-only', 'mac-salt-as-integer', 'mac-count-empty', 'mac-count-negative', 'mac-count-zero',
    'mac-extra-field', 'mac-not-a-sequence', 'auth-empty', 'auth-oid-only', 'auth-content-empty',
    'auth-content-twice', 'pfx-extra-element'])
def test_vpn_malformed_p12_structure_is_no_statement_vu_r2(pki, capsys, case):
    """A PKCS#12 head with a broken inside: no crash, no finding of the password; the service vpn names the fault."""
    from upb_sync_core import vpn_certificate
    raw = _malformed(pki['modern.p12'])[case]
    assert vpn_certificate.inspect(_b64(raw)).reason is None
    assert vpn_certificate.password_opens(raw, 'other-synthetic') is None
    assert failures(_with(raw, 'other-synthetic'), VPN) == []
    assert capsys.readouterr() == ('', '')


RULES = {NOT_BASE64, TRUNCATED, FORMAT_UNKNOWN, KEY_MISSING, PASSWORD_WRONG, PASSWORD_MISSING}


def _no_exception_no_value(capsys, raw, secret):
    found = failures(_with(raw, secret), VPN)
    assert {rule for _, rule in found} <= RULES, found
    out, err = capsys.readouterr()
    assert out == err == ''
    for _, rule in found:
        assert secret not in rule and _b64(raw)[:16] not in rule
    return found


@pytest.mark.parametrize('secret', [IMPORT_SECRET, 'other-synthetic'])
def test_vpn_cut_and_damaged_p12_never_raises_vu_r2(pki, capsys, secret):
    """Fuzz: each cut of the whole file, of its body and of its MacData under a correct outer length, and each byte of
    the MacData zeroed or set to 0xff; validate-env always ends with fixed rules and prints nothing."""
    raw = pki['modern.p12']
    (_, body), = _split(raw)
    version, auth, mac = (_encoded(*part) for part in _split(body))
    (_, mac_fields), = _split(mac)
    for cut in range(len(raw)):
        _no_exception_no_value(capsys, raw[:cut + 1], secret)
    for cut in range(len(body)):
        _no_exception_no_value(capsys, _encoded(0x30, body[:cut]) if cut else b'\x30\x00', secret)
    for cut in range(len(mac_fields)):
        _no_exception_no_value(capsys, _pfx_of(version, auth, _encoded(0x30, mac_fields[:cut])), secret)
    for index in range(len(mac_fields)):
        for byte in (0x00, 0xFF):
            damaged = mac_fields[:index] + bytes([byte]) + mac_fields[index + 1:]
            _within(10, lambda: _no_exception_no_value(capsys, _pfx_of(version, auth, _encoded(0x30, damaged)), secret))
