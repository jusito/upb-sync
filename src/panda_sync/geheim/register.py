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


_JSON_ESCAPE = re.compile(rb'\\(u[0-9a-fA-F]{4}|["\\/bfnrt])')
_JSON_EINFACH = {b'"': b'"', b"\\": b"\\", b"/": b"/", b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r",
                 b"t": b"\t"}
_HTML_OFFEN = re.compile(rb"&(?:#[0-9]*|#[xX][0-9a-fA-F]*|[A-Za-z][A-Za-z0-9]{0,31})?")
_JSON_OFFEN = re.compile(rb"\\(?:u[0-9a-fA-F]{0,3})?$")
MAX_AUSSTEHEND = 64 * 1024  # längere unvollständige Kodierung am Chunk-Ende: geschlossen scheitern
STROM_GRUENDE = frozenset(("variantenfund", "offene_kodierung_grenze", "variantenfund_und_kodierung_grenze"))


def _json_dekodiert(daten: bytes) -> bytes:
    def ersetze(m: re.Match) -> bytes:
        teil = m.group(1)
        if teil.startswith(b"u"):
            return chr(int(teil[1:], 16)).encode("utf-8", "surrogatepass")
        return _JSON_EINFACH[teil]

    return _JSON_ESCAPE.sub(ersetze, daten)


def _html_dekodiert(daten: bytes) -> bytes:
    return html.unescape(daten.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")


def _offen_prozent(daten: bytes) -> int:
    if daten.endswith(b"%"):
        return 1
    if len(daten) >= 2 and daten[-2:-1] == b"%" and daten[-1:] in b"0123456789abcdefABCDEF":
        return 2
    return 0


def _offen_html(daten: bytes) -> int:
    anfang = daten.rfind(b"&")
    return len(daten) - anfang if anfang >= 0 and _HTML_OFFEN.fullmatch(daten, anfang) else 0


def _offen_json(daten: bytes) -> int:
    treffer = _JSON_OFFEN.search(daten)
    if treffer is None:
        return 0
    davor = len(daten[: treffer.start()]) - len(daten[: treffer.start()].rstrip(b"\\"))
    return len(daten) - treffer.start() if davor % 2 == 0 else 0


# Sichten auf die Daten: (Name, am Chunk-Ende zurückzuhalten, Dekodierung)
_SICHTEN = (
    ("roh", lambda d: 0, lambda d: d),
    ("prozent_normalisiert", _offen_prozent, lambda d: _PROZENTCODE.sub(lambda m: m.group(0).upper(), d)),
    ("prozent", _offen_prozent, unquote_to_bytes),
    ("prozent_plus", _offen_prozent, lambda d: unquote_to_bytes(d.replace(b"+", b" "))),
    ("html", _offen_html, _html_dekodiert),
    ("json", _offen_json, _json_dekodiert),
)


def _sichten(daten: bytes) -> list[bytes]:
    return [dekodiere(daten) for _, _, dekodiere in _SICHTEN]


class SecretImStrom(Exception):
    """Variantenfund oder konservativer Abbruch. Trägt höchstens eine feste Grundkennung."""

    def __init__(self, *, vergleich: str | None = None):
        self.vergleich = vergleich if vergleich in STROM_GRUENDE else None
        super().__init__()


class StromPruefer:
    """Erkennt Secrets in einem Byte-Strom über Chunk-Grenzen hinweg und gibt nur Geprüftes frei.

    Jede Sicht dekodiert fortlaufend; eine am Chunk-Ende unvollständige Kodierung
    (HTML-Entität beliebiger Länge, Prozentcode, JSON-Escape) wird zurückgehalten und
    mit dem nächsten Chunk dekodiert. Auf der dekodierten Seite reicht dann eine
    Überlappung von (längste Variante − 1) Bytes.

    `freigeben(chunk)` liefert nur Bytes, die jede Sicht schon dekodiert und geprüft hat;
    den zurückgehaltenen Rest gibt erst ein späterer Aufruf bzw. `abschliessen()` frei.
    Wer schreibt, bekommt so nie ungeprüfte Bytes in die Hand.
    """

    def __init__(self, register: "SecretRegister") -> None:
        self._register = register
        self._ueberlappung = max(register.laengste_variante - 1, 0)
        self._offen = [b""] * len(_SICHTEN)
        self._rest = [b""] * len(_SICHTEN)
        self._zurueckgehalten = b""
        self._gruende: set[str] = set()

    def _vergleich(self) -> str | None:
        if len(self._gruende) == 2:
            return "variantenfund_und_kodierung_grenze"
        return next(iter(self._gruende), None)

    def _sicht(self, i: int, daten: bytes, schluss: bool) -> bool:
        _, zurueckhalten, dekodiere = _SICHTEN[i]
        daten = self._offen[i] + daten
        anzahl = 0 if schluss else zurueckhalten(daten)
        if anzahl > MAX_AUSSTEHEND:
            self._gruende.add("offene_kodierung_grenze")
            return True
        fertig, self._offen[i] = (daten[: len(daten) - anzahl], daten[len(daten) - anzahl:]) if anzahl else (daten, b"")
        heuhaufen = self._rest[i] + dekodiere(fertig)
        self._rest[i] = heuhaufen[-self._ueberlappung:] if self._ueberlappung else b""
        treffer = any(v in heuhaufen for v in self._register._varianten)
        if treffer:
            self._gruende.add("variantenfund")
        return treffer

    def pruefe(self, chunk: bytes) -> bool:
        self._gruende.clear()
        if not self._register._varianten:
            return False
        # Alle Sichten auswerten: Decoderzustand und gleichzeitige Gründe erhalten.
        return any([self._sicht(i, bytes(chunk), False) for i in range(len(_SICHTEN))])

    def ende(self) -> bool:
        self._gruende.clear()
        if not self._register._varianten:
            return False
        return any([self._sicht(i, b"", True) for i in range(len(_SICHTEN))])

    def freigeben(self, chunk: bytes) -> bytes:
        """Prüft den Chunk und liefert die geprüften Bytes; wirft `SecretImStrom` bei einem Treffer."""
        chunk = bytes(chunk)
        if self.pruefe(chunk):
            raise SecretImStrom(vergleich=self._vergleich())
        self._zurueckgehalten += chunk
        halten = max(len(offen) for offen in self._offen)
        frei = self._zurueckgehalten[: len(self._zurueckgehalten) - halten]
        self._zurueckgehalten = self._zurueckgehalten[len(frei):]
        return frei

    def abschliessen(self) -> bytes:
        """Prüft den zurückgehaltenen Rest am Stromende und liefert ihn; wirft `SecretImStrom`."""
        if self.ende():
            raise SecretImStrom(vergleich=self._vergleich())
        frei, self._zurueckgehalten = self._zurueckgehalten, b""
        return frei


class SecretRegister:
    def __init__(self) -> None:
        self._varianten: set[bytes] = set()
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

    def strompruefer(self) -> StromPruefer:
        return StromPruefer(self)

    def __len__(self) -> int:
        return self._anzahl
