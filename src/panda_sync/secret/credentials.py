"""Zugangsdaten aus der Secret-Datei `uni_zugang` (Plan A-3).

Ein IMT-Account für PANDA und PAUL. UTF-8, Zeilen `benutzer=…` und
`passwort=…`; Leerzeilen und `#`-Kommentare sind erlaubt. Beide Werte kommen
sofort ins SecretRegister. `repr` und `str` zeigen keine Werte.
"""

from dataclasses import dataclass
from pathlib import Path
import re

from panda_sync.secret.register import SecretRegister, SecretTooShort

DEFAULT_PATH = "/run/secrets/uni_zugang"
_KEY = ("benutzer", "passwort")


class CredentialsMissing(Exception):
    """Secret-Datei fehlt, ist leer oder ungültig. Trägt keinen Inhalt."""


@dataclass(frozen=True, repr=False)
class Credentials:
    user: str
    user_password: str

    def __repr__(self) -> str:
        return "Zugang(benutzer=***, passwort=***)"

    __str__ = __repr__


def load(path: str | Path, register: SecretRegister, *, format: str = "datei") -> Credentials:
    if format == "operator-env":
        return load_operator_env(path, register)
    if format != "datei":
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
    return Credentials(user=values["benutzer"], user_password=values["passwort"])



def load_operator_env(path: str | Path, register: SecretRegister) -> Credentials:
    """Nur zwei streng quotierte IMT-Zeilen; keine allgemeine dotenv-Auswertung."""
    try:
        with open(path, "rb") as file:
            unparsed = file.read(64 * 1024 + 1)
        if len(unparsed) > 64 * 1024:
            raise CredentialsMissing
        text = unparsed.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise CredentialsMissing from None
    values = {}
    for line in text.split("\n"):
        candidate = re.match(r"(?:export[ \t]+)?(IMT_USER|IMT_PASS)(?:[ \t]*=|[ \t]|$)", line.lstrip())
        if candidate is None:
            continue
        name = candidate[1]
        if name in values or not line.startswith(name+'='):
            raise CredentialsMissing
        val = line[len(name)+1:]
        if len(val) < 2 or val[0] != '"' or val[-1] != '"':
            raise CredentialsMissing
        inner, output, i = val[1:-1], [], 0
        while i < len(inner):
            chars = inner[i]
            if chars in ('\\', '$'):
                i += 1
                if i == len(inner) or inner[i] not in (('\\', '"') if chars == '\\' else ('$',)):
                    raise CredentialsMissing
                chars = inner[i]
            elif chars == '"' or chars in '\r\n\v\f\x85\u2028\u2029':
                raise CredentialsMissing
            output.append(chars)
            i += 1
        values[name] = ''.join(output)
    if set(values) != {'IMT_USER', 'IMT_PASS'}:
        raise CredentialsMissing
    return _register({'benutzer': values['IMT_USER'], 'passwort': values['IMT_PASS']}, register)
