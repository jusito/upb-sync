"""Secret-Datei `uni_zugang` (Plan A-3): UTF-8, Zeilen benutzer=…, passwort=…."""

import secrets

import pytest

from panda_sync.secret.register import SecretRegister
from panda_sync.secret.credentials import CredentialsMissing, load


def _file(tmp_path, content: bytes):
    path = tmp_path / "uni_zugang"
    path.write_bytes(content)
    return path


def test_loads_and_registered(tmp_path):
    user, word = "nutzer" + secrets.token_hex(3), secrets.token_hex(12) + "=ä"
    register = SecretRegister()
    credentials = load(_file(tmp_path, f"# Kommentar\nbenutzer={user}\r\npasswort={word}\n".encode()), register)
    assert (credentials.user, credentials.user_password) == (user, word)
    assert register.contains(word) and register.contains(user)
    assert word not in repr(credentials) and word not in str(credentials)
    assert user not in repr(credentials)


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"\n\n",
        b"benutzer=nutzer\n",
        "passwort=geheim123\n".encode(),
        b"benutzer=\npasswort=x1234567\n",
        b"benutzer=nutzer\npasswort=x1234567\nfremd=1\n",
        b"benutzer=nutzer\nbenutzer=nutzer\npasswort=x1234567\n",
        b"\xff\xfe kein utf-8",
        b"benutzer nutzer\npasswort=x1234567\n",
        b"benutzer=nutzer\npasswort=abc\n",
        b"benutzer=ab\npasswort=x1234567\n",
    ],
)
def test_invalid_or_empty(tmp_path, content):
    with pytest.raises(CredentialsMissing):
        load(_file(tmp_path, content), SecretRegister())


def test_missing_file_and_dev_null(tmp_path):
    with pytest.raises(CredentialsMissing):
        load(tmp_path / "gibt_es_nicht", SecretRegister())
    with pytest.raises(CredentialsMissing):
        load("/dev/null", SecretRegister())


def test_error_text_without_content(tmp_path):
    word = secrets.token_hex(12)
    with pytest.raises(CredentialsMissing) as info:
        load(_file(tmp_path, f"benutzer=nutzer\npasswort={word}\nfremd={word}\n".encode()), SecretRegister())
    assert word not in str(info.value) + repr(info.value.args)
