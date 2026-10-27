"""Pfadbausteine (Notizen §2, spec.md §4): bereinigte Namen mit ID-Suffix."""

import hashlib
import html
import os
import re
import unicodedata

MAX_SEGMENT_BYTES = 120
UNBENANNT = "unbenannt"
_ID_SUFFIX = re.compile(r"__([a-z]?)([0-9]+)$")


def bereinige(name: str) -> str:
    """Steuer- und Formatzeichen, `\\xa0`, weiche Trennstriche und doppeltes Escaping entfernen; `/` ersetzen."""
    text = name
    for _ in range(5):
        neu = html.unescape(text)
        if neu == text:
            break
        text = neu
    text = text.replace("\xa0", " ")
    text = "".join(z for z in text if not unicodedata.category(z).startswith("C"))
    text = text.replace("/", "-").replace("\\", "-")
    text = " ".join(text.split()).lstrip(".").strip()
    return text or UNBENANNT


def nn(i: int) -> str:
    return f"{i:02d}"


def id_suffix(praefix: str, quell_id: int) -> str:
    return f"__{praefix}{quell_id}"


def id_aus_name(name: str) -> tuple[str, int] | None:
    treffer = _ID_SUFFIX.search(name)
    return (treffer.group(1), int(treffer.group(2))) if treffer else None


def segment(name: str, praefix: str, quell_id: int, *, nn: int | None = None) -> str:
    """`[NN_]<bereinigt>__<praefix><id>`, höchstens 120 Byte; das Suffix bleibt immer erhalten."""
    kopf = f"{nn:02d}_" if nn is not None else ""
    suffix = id_suffix(praefix, quell_id)
    platz = MAX_SEGMENT_BYTES - len(kopf.encode()) - len(suffix.encode())
    rumpf = bereinige(name).encode("utf-8")[: max(platz, 0)].decode("utf-8", "ignore").rstrip()
    return kopf + (rumpf or UNBENANNT[: max(platz, 0)]) + suffix


def kollision(name: str, quellpfad: str) -> str:
    """Namenskollision innerhalb einer Aktivität: `~<8 Hex>` aus dem SHA-256 des Quellpfads."""
    stamm, endung = os.path.splitext(name)
    return f"{stamm}~{hashlib.sha256(quellpfad.encode('utf-8')).hexdigest()[:8]}{endung}"
