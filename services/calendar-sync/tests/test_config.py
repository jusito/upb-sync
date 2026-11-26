"""CS1 (plan calendar-sync §3; D96, D102, D114, D115): DAV configuration of the service."""

import base64

import pytest

from upb_sync_core.secret.register import SecretRegister
from upb_sync_calendar_sync import config

VALID = {"DAV_SERVER": "https://dav.example.org:8443/radicale", "DAV_USER": "upb-sync",
         "DAV_PASSWORD": "synthetic-dav-pass"}


def test_valid_registers_password_and_basic_value_and_removes_the_password():
    environ = dict(VALID, IMT_PASS="synthetic-imt-value")
    register = SecretRegister()
    c = config.load(environ, register)
    token = base64.b64encode(b"upb-sync:synthetic-dav-pass").decode()
    assert c.server.origin == "https://dav.example.org:8443" and c.server.path == "/radicale/"
    assert c.user == "upb-sync" and c.authorization == f"Basic {token}"
    assert "DAV_PASSWORD" not in environ and environ["IMT_PASS"] == "synthetic-imt-value"
    assert register.contains("synthetic-dav-pass") and register.contains(token)
    assert not register.contains("synthetic-imt-value")  # the service reads no IMT_* value
    assert "synthetic-dav-pass" not in repr(c) and token not in str(c)


@pytest.mark.parametrize("environ", [{}, {"DAV_SERVER": "", "DAV_USER": "", "DAV_PASSWORD": ""}])
def test_all_empty_is_disabled(environ):
    assert config.load(dict(environ), SecretRegister()) is None


@pytest.mark.parametrize("changes, error, variable", [
    ({"DAV_SERVER": "http://dav.example.org/"}, "dav_config_invalid", "DAV_SERVER"),
    ({"DAV_SERVER": "https://192.0.2.1/"}, "dav_config_invalid", "DAV_SERVER"),
    ({"DAV_SERVER": "https://u:p@dav.example.org/"}, "dav_config_invalid", "DAV_SERVER"),
    ({"DAV_SERVER": "https://dav.example.org/?x=1"}, "dav_config_invalid", "DAV_SERVER"),
    ({"DAV_SERVER": "https://panda.uni-paderborn.de/"}, "dav_config_invalid", "DAV_SERVER"),
    ({"DAV_SERVER": "https://www.youtube.com/"}, "dav_config_invalid", "DAV_SERVER"),
    ({"DAV_SERVER": ""}, "dav_config_invalid", "DAV_SERVER"),
    ({"DAV_USER": "user name"}, "dav_config_invalid", "DAV_USER"),
    ({"DAV_PASSWORD": ""}, "credentials_missing", "DAV_PASSWORD"),
    ({"DAV_PASSWORD": "abc"}, "secret_too_short", "DAV_PASSWORD"),
    ({"DAV_PASSWORD": "synthetic\npass"}, "credentials_missing", "DAV_PASSWORD"),
    ({"DAV_SERVER": "", "DAV_PASSWORD": ""}, "dav_config_invalid", "DAV_SERVER"),
])
def test_invalid_without_value_and_the_password_removed(changes, error, variable):
    environ = {**VALID, **changes}
    values = [v for v in environ.values() if len(v) >= 4]
    with pytest.raises(config.ConfigInvalid) as invalid:
        config.load(environ, SecretRegister())
    assert (invalid.value.error.value, invalid.value.variable) == (error, variable)
    assert not any(v in str(invalid.value) or v in repr(invalid.value.args) for v in values)
    assert "DAV_PASSWORD" not in environ


def test_uses_the_checks_of_validate_env_cs20(monkeypatch):
    from upb_sync_core import env_checks
    asked = []
    for name in env_checks.DAV:
        monkeypatch.setitem(env_checks.CHECKS, name, lambda env, name=name: asked.append(name))
    config.load(dict(VALID), SecretRegister())
    assert asked == list(env_checks.DAV)


SWITCHES = {"CALENDAR_SESSIONS": "sessions", "CALENDAR_TASKS": "tasks", "CALENDAR_REVIEW_TASKS": "review_tasks"}


@pytest.mark.parametrize("name", SWITCHES)
@pytest.mark.parametrize("value, expected", [(None, True), ("", True), ("on", True), ("off", False)])
def test_switch_eo(name, value, expected):
    """Plan env-options §G: every CALENDAR_* switch is on by default, empty counts as the default."""
    environ = dict(VALID) if value is None else {**VALID, name: value}
    assert getattr(config.load(environ, SecretRegister()).options, SWITCHES[name]) is expected


@pytest.mark.parametrize("name", SWITCHES)
@pytest.mark.parametrize("value", ["Off", "yes", "1", "on "])
def test_invalid_switch_names_only_the_variable_eo(name, value):
    with pytest.raises(config.ConfigInvalid) as invalid:
        config.load({**VALID, name: value}, SecretRegister())
    assert (invalid.value.error.value, invalid.value.variable) == ("dav_config_invalid", name)
    assert value not in str(invalid.value) + repr(invalid.value.args)


def test_options_are_not_read_while_the_calendar_is_disabled_eo():
    assert config.load({"CALENDAR_REVIEW_TASKS": "x"}, SecretRegister()) is None


@pytest.mark.parametrize("value, expected", [(None, "both"), ("", "both"), ("start", "start"), ("end", "end"),
                                             ("off", "off")])
def test_deadlines_mode_eo(value, expected):
    environ = dict(VALID) if value is None else {**VALID, "CALENDAR_DEADLINES": value}
    assert config.load(environ, SecretRegister()).options.deadlines == expected


@pytest.mark.parametrize("value", ["on", "Both", "begin", "start "])
def test_invalid_deadlines_mode_names_only_the_variable_eo(value):
    with pytest.raises(config.ConfigInvalid) as invalid:
        config.load({**VALID, "CALENDAR_DEADLINES": value}, SecretRegister())
    assert (invalid.value.error.value, invalid.value.variable) == ("dav_config_invalid", "CALENDAR_DEADLINES")


@pytest.mark.parametrize("value, expected", [(None, 1), ("", 1), ("0", 0), ("14", 14), ("30", 30)])
def test_reminder_days_eo(value, expected):
    environ = dict(VALID) if value is None else {**VALID, "CALENDAR_REMINDER_DAYS": value}
    assert config.load(environ, SecretRegister()).options.reminder_days == expected


@pytest.mark.parametrize("value", ["31", "-1", "01", "x", "1 "])
def test_invalid_reminder_days_name_only_the_variable_eo(value):
    with pytest.raises(config.ConfigInvalid) as invalid:
        config.load({**VALID, "CALENDAR_REMINDER_DAYS": value}, SecretRegister())
    assert (invalid.value.error.value, invalid.value.variable) == ("dav_config_invalid", "CALENDAR_REMINDER_DAYS")
