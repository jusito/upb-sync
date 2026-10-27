"""Zugangsdaten aus der Secret-Datei `uni_zugang` (Plan A-3).

Ein IMT-Account für PANDA und PAUL. UTF-8, Zeilen `benutzer=…` und
`passwort=…`; Leerzeilen und `#`-Kommentare sind erlaubt. Beide Werte kommen
sofort ins SecretRegister. `repr` und `str` zeigen keine Werte.
"""

from dataclasses import dataclass
from pathlib import Path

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


def lade(pfad: str | Path, register: SecretRegister) -> Zugang:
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
    try:
        for wert in werte.values():
            register.merke(wert)
    except SecretZuKurz:
        raise ZugangFehlt from None
    return Zugang(benutzer=werte["benutzer"], passwort=werte["passwort"])
