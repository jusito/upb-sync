"""CS17 (plan calendar-sync §3a, D113, D114): IMT credentials from the environment, format `env`.

Compose resolves the quoting of the `.env`; the loader interprets nothing, registers both values and removes them
from the environment it read.
"""

import pytest

from upb_sync_core.secret.credentials import CredentialsMissing, load, load_env_credentials
from upb_sync_core.secret.register import SecretRegister


@pytest.mark.parametrize('value', [
    'synthetic$HOME#hash"double\'single', 'synthetic\\middle', 'synthetic-end\\', 'synthetic\\\\',
    'synthetic${HOME}-$UNSET-$$-\\n-\\r-\\t', 'synthetic üñî = with space', 'syn"th', "syn'th", 'syn #th',
])
def test_values_byte_exact_registered_and_removed(value):
    environ = {'IMT_USER': 'synthetic-user', 'IMT_PASS': value, 'SYNC_SOURCE': 'paul'}
    register = SecretRegister()
    credentials = load_env_credentials(environ, register)
    assert credentials.user == 'synthetic-user' and credentials.user_password == value
    assert register.contains(value) and register.contains('synthetic-user')
    assert value not in repr(credentials)
    assert environ == {'SYNC_SOURCE': 'paul'}


@pytest.mark.parametrize('environ', [
    {}, {'IMT_USER': 'synthetic-user'}, {'IMT_PASS': 'synthetic-pass'},
    {'IMT_USER': '', 'IMT_PASS': 'synthetic-pass'}, {'IMT_USER': 'synthetic-user', 'IMT_PASS': ''},
    {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'abc'}, {'IMT_USER': 'ab', 'IMT_PASS': 'synthetic-pass'},
    {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic\rpass'},
    {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic\npass'},
    {'IMT_USER': 'synthetic\nuser', 'IMT_PASS': 'synthetic-pass'},
    {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic\x00pass'},
    {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic\x7fpass'},
    {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic\x85pass'},
    {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic pass'},
    {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic pass'},
    {'IMT_USER': 'synthetic-user', 'IMT_PASS': 'synthetic\tpass'},
])
def test_invalid_without_value_and_removed(environ):
    environ = dict(environ)
    values = [v for v in environ.values() if v]
    with pytest.raises(CredentialsMissing) as error:
        load_env_credentials(environ, SecretRegister())
    assert not error.value.args and not any(v in str(error.value) for v in values)
    assert environ == {}


def test_load_dispatches_env_and_reads_os_environ(monkeypatch):
    monkeypatch.setenv('IMT_USER', 'synthetic-user')
    monkeypatch.setenv('IMT_PASS', 'synthetic-pass')
    import os
    credentials = load('/nonexistent', SecretRegister(), format='env')
    assert credentials.user_password == 'synthetic-pass'
    assert 'IMT_USER' not in os.environ and 'IMT_PASS' not in os.environ


@pytest.mark.parametrize('format', ['operator-env', 'ENV', '', 'dotenv'])
def test_old_or_unknown_format_is_missing(format):
    """D68: `operator-env` is gone without transition, like every unknown value."""
    with pytest.raises(CredentialsMissing):
        load('/nonexistent', SecretRegister(), format=format, environ={'IMT_USER': 'synthetic-user',
                                                                      'IMT_PASS': 'synthetic-pass'})
