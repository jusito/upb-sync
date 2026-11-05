"""Credentials of the one IMT account for PANDA and PAUL.

Two formats: `file` (plan A-3), a UTF-8 file with lines `user=…` and `password=…` (empty lines and `#` comments
allowed), and `env` (D114), the variables `IMT_USER` and `IMT_PASS`. Both values go into the SecretRegister
immediately. `repr` and `str` show no values.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from upb_sync_core import env_checks
from upb_sync_core.secret.register import SecretRegister, SecretTooShort

DEFAULT_PATH = "/run/secrets/uni_credentials"
_KEY = ("user", "password")


class CredentialsMissing(Exception):
    """Secret file is missing, empty or invalid. Carries no content."""


@dataclass(frozen=True, repr=False)
class Credentials:
    user: str
    user_password: str

    def __repr__(self) -> str:
        return "Zugang(benutzer=***, passwort=***)"

    __str__ = __repr__


def load(path: str | Path, register: SecretRegister, *, format: str = "file", environ=None) -> Credentials:
    if format == "env":
        return load_env_credentials(os.environ if environ is None else environ, register)
    if format != "file":
        raise CredentialsMissing
    try:
        with open(path, "rb") as file:
            unparsed = file.read(64 * 1024)
        text = unparsed.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise CredentialsMissing from None
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, sep, val = line.partition("=")
        name = name.strip()
        if not sep or name not in _KEY or name in values or not val:
            raise CredentialsMissing
        values[name] = val
    if set(values) != set(_KEY):
        raise CredentialsMissing
    return _register(values, register)


def _register(values, register):
    if not all(values.values()):
        raise CredentialsMissing
    try:
        for val in values.values():
            register.remember(val)
    except SecretTooShort:
        raise CredentialsMissing from None
    return Credentials(user=values["user"], user_password=values["password"])


def load_env_credentials(environ, register: SecretRegister) -> Credentials:
    """`SYNC_CREDENTIALS_FORMAT=env` (D113, D114): `IMT_USER` and `IMT_PASS` as Compose passed them in.

    Quotes and escapes of the `.env` were resolved by Compose; this loader interprets nothing. Empty values and
    control characters are invalid. Both values go into the register and are then removed from `environ`
    (against accidental inheritance; `/proc/<pid>/environ` keeps them, accepted in D114).
    """
    values = {"user": environ.get("IMT_USER", ""), "password": environ.get("IMT_PASS", "")}
    try:
        if any(rule is not None for rule in (env_checks.imt_user(environ), env_checks.imt_pass(environ))):
            raise CredentialsMissing
        return _register(values, register)
    finally:
        for name in ("IMT_USER", "IMT_PASS"):
            environ.pop(name, None)
