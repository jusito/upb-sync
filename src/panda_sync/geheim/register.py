"""SecretRegister: alle Secrets des Laufs und ihre Kodierungsvarianten.

Jeder Ausgabekanal (Log, State, Ablage, Dateinamen) fragt das Register, bevor
etwas geschrieben wird. Gesucht wird roh, URL-, Base64-, Hex- und HTML-kodiert
(spec.md §2 Garantie 3, §7.1).
"""

import base64
import html
from urllib.parse import quote_from_bytes

MINDESTLAENGE = 4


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
        varianten |= {url, url.lower(), url.replace(b"%20", b"+")}
    try:
        text = roh.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None:
        for zitat in (True, False):
            varianten.add(html.escape(text, quote=zitat).encode("utf-8"))
        varianten.add("".join(f"&#{ord(z)};" for z in text).encode())
        varianten.add("".join(f"&#x{ord(z):x};" for z in text).encode())
    varianten |= _base64_kerne(roh)
    return {v for v in varianten if len(v) >= MINDESTLAENGE}


class SecretRegister:
    def __init__(self) -> None:
        self._varianten: set[bytes] = set()
        self._anzahl = 0

    def merke(self, wert: str | bytes) -> None:
        roh = wert.encode("utf-8") if isinstance(wert, str) else bytes(wert)
        if len(roh) < MINDESTLAENGE:
            return
        neu = _varianten(roh)
        if not neu <= self._varianten:
            self._anzahl += 1
            self._varianten |= neu

    def enthaelt(self, daten: str | bytes) -> bool:
        if not self._varianten:
            return False
        roh = daten.encode("utf-8", "surrogatepass") if isinstance(daten, str) else bytes(daten)
        return any(v in roh for v in self._varianten)

    @property
    def laengste_variante(self) -> int:
        return max((len(v) for v in self._varianten), default=0)

    def __len__(self) -> int:
        return self._anzahl
