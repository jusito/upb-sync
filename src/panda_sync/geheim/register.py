"""SecretRegister: alle Secrets des Laufs und ihre Kodierungsvarianten.

Jeder Ausgabekanal (Log, State, Ablage, Dateinamen) fragt das Register, bevor
etwas geschrieben wird (spec.md §2 Garantie 3, §7.1). Gesucht wird in mehreren
Sichten auf die Daten, ohne den Klartext zu verändern:

- roh, mit normalisierten Prozentcodes (`%2f` → `%2F`), prozentdekodiert (auch
  `+` als Leerzeichen) und HTML-dekodiert (alle Entitätsformen);
- darin nach dem Secret selbst sowie nach seiner URL-, JSON- (auch `\\/`), HTML-,
  Hex- und Base64-Form (jede Lage im größeren Blob).

Strukturierte Werte prüft `enthaelt_struktur` vor der Serialisierung. Secrets
kürzer als 4 Byte werden nicht still verworfen, sondern abgelehnt.
"""

import base64
import html
import json
import re
from urllib.parse import quote_from_bytes, unquote_to_bytes

MINDESTLAENGE = 4
_PROZENTCODE = re.compile(rb"%[0-9a-fA-F]{2}")


class SecretZuKurz(ValueError):
    """Ein Secret unter 4 Byte ließe sich nicht zuverlässig erkennen. Trägt keinen Wert."""


def _base64_kerne(roh: bytes) -> set[bytes]:
    """Base64-Fragmente, die unabhängig von der Lage im größeren Blob gleich bleiben.

    Je Versatz k (0..2 Bytes davor) sind nur die Zeichen sicher, deren 6 Bit
    vollständig aus dem Secret stammen.
    """
    kerne = set()
    for k in range(3):
        anfang = (8 * k + 5) // 6
        ende = (8 * (k + len(roh))) // 6
        for kodierer in (base64.b64encode, base64.urlsafe_b64encode):
            kern = kodierer(b"\x00" * k + roh)[anfang:ende]
            if len(kern) >= MINDESTLAENGE:
                kerne.add(kern)
    return kerne


def _varianten(roh: bytes) -> set[bytes]:
    varianten = {roh, roh.hex().encode(), roh.hex().upper().encode()}
    for sicher in (b"", b"/"):
        url = quote_from_bytes(roh, safe=sicher).encode()
        varianten |= {url, url.replace(b"%20", b"+")}
    try:
        text = roh.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None:
        for zitat in (True, False):
            varianten.add(html.escape(text, quote=zitat).encode("utf-8"))
        for ascii_ in (True, False):
            json_form = json.dumps(text, ensure_ascii=ascii_)[1:-1].encode("utf-8")
            varianten |= {json_form, json_form.replace(b"/", b"\\/")}
    varianten |= _base64_kerne(roh)
    return {v for v in varianten if len(v) >= MINDESTLAENGE}


def _sichten(daten: bytes) -> list[bytes]:
    normalisiert = _PROZENTCODE.sub(lambda m: m.group(0).upper(), daten)
    text = daten.decode("utf-8", "surrogateescape")
    return [
        daten,
        normalisiert,
        unquote_to_bytes(daten),
        unquote_to_bytes(daten.replace(b"+", b" ")),
        html.unescape(text).encode("utf-8", "surrogateescape"),
    ]


class SecretRegister:
    def __init__(self) -> None:
        self._varianten: set[bytes] = set()
        self._laengstes_roh = 0
        self._anzahl = 0

    def merke(self, wert: str | bytes) -> None:
        roh = wert.encode("utf-8") if isinstance(wert, str) else bytes(wert)
        if not roh:
            return
        if len(roh) < MINDESTLAENGE:
            raise SecretZuKurz
        neu = _varianten(roh)
        if not neu <= self._varianten:
            self._anzahl += 1
            self._varianten |= neu
            self._laengstes_roh = max(self._laengstes_roh, len(roh))

    def enthaelt(self, daten: str | bytes) -> bool:
        if not self._varianten:
            return False
        roh = daten.encode("utf-8", "surrogatepass") if isinstance(daten, str) else bytes(daten)
        return any(v in sicht for sicht in _sichten(roh) for v in self._varianten)

    def enthaelt_struktur(self, wert) -> bool:
        """Prüft jeden Schlüssel und Wert einer JSON-artigen Struktur vor der Serialisierung."""
        if isinstance(wert, (str, bytes)):
            return self.enthaelt(wert)
        if isinstance(wert, bool) or wert is None:
            return False
        if isinstance(wert, (int, float)):
            return self.enthaelt(str(wert))
        if isinstance(wert, dict):
            return any(self.enthaelt_struktur(k) or self.enthaelt_struktur(v) for k, v in wert.items())
        if isinstance(wert, (list, tuple)):
            return any(self.enthaelt_struktur(v) for v in wert)
        return self.enthaelt(str(wert))

    @property
    def laengste_variante(self) -> int:
        return max((len(v) for v in self._varianten), default=0)

    @property
    def ueberlappung(self) -> int:
        """Bytes, die ein Strom über eine Chunk-Grenze mitführen muss (auch voll prozentkodiert)."""
        return max(self.laengste_variante, 3 * self._laengstes_roh) - 1 if self._varianten else 0

    def __len__(self) -> int:
        return self._anzahl
