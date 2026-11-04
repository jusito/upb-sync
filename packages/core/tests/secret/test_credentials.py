"""Secret file `uni_credentials` (plan A-3, english-contracts §3.4): UTF-8, lines user=…, password=…."""

import secrets

import pytest

from upb_sync_core.secret.register import SecretRegister
from helpers.credentials_file import PASSWORD_KEY
from upb_sync_core.secret.credentials import DEFAULT_PATH, CredentialsMissing, load

PW = PASSWORD_KEY.encode()


def _file(tmp_path, content: bytes):
    path = tmp_path / "uni_credentials"
    path.write_bytes(content)
    return path


def test_loads_and_registered(tmp_path):
    user, word = "nutzer" + secrets.token_hex(3), secrets.token_hex(12) + "=ä"
    register = SecretRegister()
    credentials = load(_file(tmp_path, f"# Kommentar\nuser={user}\r\n{PASSWORD_KEY}={word}\n".encode()), register)
    assert (credentials.user, credentials.user_password) == (user, word)
    assert register.contains(word) and register.contains(user)
    assert word not in repr(credentials) and word not in str(credentials)
    assert user not in repr(credentials)


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"\n\n",
        b"user=nutzer\n",
        PW + b"=geheim123\n",
        b"user=\n" + PW + b"=x1234567\n",
        b"user=nutzer\n" + PW + b"=x1234567\nfremd=1\n",
        b"user=nutzer\nuser=nutzer\n" + PW + b"=x1234567\n",
        b"\xff\xfe kein utf-8",
        b"user nutzer\n" + PW + b"=x1234567\n",
        b"user=nutzer\n" + PW + b"=abc\n",
        b"user=ab\n" + PW + b"=x1234567\n",
        b"benutzer=nutzer\npasswort=x1234567\n",  # old keys (D68: not read)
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
        load(_file(tmp_path, f"user=nutzer\n{PASSWORD_KEY}={word}\nfremd={word}\n".encode()), SecretRegister())
    assert word not in str(info.value) + repr(info.value.args)


def test_formats_and_default_path(tmp_path):
    word = secrets.token_hex(12)
    path = _file(tmp_path, f"user=nutzer\n{PASSWORD_KEY}={word}\n".encode())
    assert load(path, SecretRegister(), format="file").user == "nutzer"
    with pytest.raises(CredentialsMissing):
        load(path, SecretRegister(), format="datei")
    assert DEFAULT_PATH == "/run/secrets/uni_credentials"
