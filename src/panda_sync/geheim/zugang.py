"""Zugangsdaten aus der Secret-Datei `uni_zugang` (Plan A-3).

Ein IMT-Account für PANDA und PAUL. UTF-8, Zeilen `benutzer=…` und
`passwort=…`; Leerzeilen und `#`-Kommentare sind erlaubt. Beide Werte kommen
sofort ins SecretRegister. `repr` und `str` zeigen keine Werte.
"""

from dataclasses import dataclass
from pathlib import Path
import re

from panda_sync.geheim.register import SecretRegister, SecretZuKurz

STANDARD_PFAD = "/run/secrets/uni_zugang"
_SCHLUESSEL = ("benutzer", "passwort")


class ZugangFehlt(Exception):
    """Secret-Datei fehlt, ist leer oder ungültig. Trägt keinen Inhalt."""


@dataclass(frozen=True, repr=False)
class Zugang:
    benutzer: str
    passwort: str

    def __repr__(self) -> str:
        return "Zugang(benutzer=***, passwort=***)"

    __str__ = __repr__


def lade(pfad: str | Path, register: SecretRegister, *, format: str = "datei") -> Zugang:
    if format == "operator-env":
        return lade_operator_env(pfad, register)
    if format != "datei":
        raise ZugangFehlt
    try:
        with open(pfad, "rb") as datei:
            roh = datei.read(64 * 1024)
        text = roh.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise ZugangFehlt from None
    werte: dict[str, str] = {}
    for zeile in text.splitlines():
        zeile = zeile.strip("\r")
        if not zeile.strip() or zeile.lstrip().startswith("#"):
            continue
        name, sep, wert = zeile.partition("=")
        name = name.strip()
        if not sep or name not in _SCHLUESSEL or name in werte or not wert:
            raise ZugangFehlt
        werte[name] = wert
    if set(werte) != set(_SCHLUESSEL):
        raise ZugangFehlt
    return _registriere(werte, register)


def _registriere(werte, register):
    if not all(werte.values()):
        raise ZugangFehlt
    try:
        for wert in werte.values():
            register.merke(wert)
    except SecretZuKurz:
        raise ZugangFehlt from None
    return Zugang(benutzer=werte["benutzer"], passwort=werte["passwort"])



def lade_operator_env(pfad: str | Path, register: SecretRegister) -> Zugang:
    """Nur zwei streng quotierte IMT-Zeilen; keine allgemeine dotenv-Auswertung."""
    try:
        with open(pfad, "rb") as datei:
            roh = datei.read(64 * 1024 + 1)
        if len(roh) > 64 * 1024:
            raise ZugangFehlt
        text = roh.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        raise ZugangFehlt from None
    werte = {}
    for zeile in text.split("\n"):
        kandidat = re.match(r"(?:export[ \t]+)?(IMT_USER|IMT_PASS)(?:[ \t]*=|[ \t]|$)", zeile.lstrip())
        if kandidat is None:
            continue
        name = kandidat[1]
        if name in werte or not zeile.startswith(name+'='):
            raise ZugangFehlt
        wert = zeile[len(name)+1:]
        if len(wert) < 2 or wert[0] != '"' or wert[-1] != '"':
            raise ZugangFehlt
        innen, ausgabe, i = wert[1:-1], [], 0
        while i < len(innen):
            zeichen = innen[i]
            if zeichen in ('\\', '$'):
                i += 1
                if i == len(innen) or innen[i] not in (('\\', '"') if zeichen == '\\' else ('$',)):
                    raise ZugangFehlt
                zeichen = innen[i]
            elif zeichen == '"' or zeichen in '\r\n\v\f\x85\u2028\u2029':
                raise ZugangFehlt
            ausgabe.append(zeichen)
            i += 1
        werte[name] = ''.join(ausgabe)
    if set(werte) != {'IMT_USER', 'IMT_PASS'}:
        raise ZugangFehlt
    return _registriere({'benutzer': werte['IMT_USER'], 'passwort': werte['IMT_PASS']}, register)
