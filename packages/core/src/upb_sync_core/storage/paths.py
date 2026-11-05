"""Path building blocks (notes §2, spec.md §4): cleaned names with an ID suffix."""

import hashlib
import html
import os
import re
import unicodedata

MAX_SEGMENT_BYTES = 120
UNNAMED = "unbenannt"
_ID_SUFFIX = re.compile(r"__([a-z]?)([0-9]+)$")


def clean(name: str) -> str:
    """Remove control and format characters, `\\xa0`, soft hyphens and double escaping; replace `/`."""
    text = name
    for _ in range(5):
        new = html.unescape(text)
        if new == text:
            break
        text = new
    text = text.replace("\xa0", " ")
    text = "".join(z for z in text if not unicodedata.category(z).startswith("C"))
    text = text.replace("/", "-").replace("\\", "-")
    text = " ".join(text.split()).lstrip(".").strip()
    return text or UNNAMED


def nn(i: int) -> str:
    return f"{i:02d}"


def id_suffix(prefix: str, source_id: int) -> str:
    return f"__{prefix}{source_id}"


def id_from_name(name: str) -> tuple[str, int] | None:
    match = _ID_SUFFIX.search(name)
    return (match.group(1), int(match.group(2))) if match else None


def segment(name: str, prefix: str, source_id: int, *, nn: int | None = None) -> str:
    """`[NN_]<cleaned>__<prefix><id>`, at most 120 bytes; the suffix is always kept."""
    head = f"{nn:02d}_" if nn is not None else ""
    suffix = id_suffix(prefix, source_id)
    space = MAX_SEGMENT_BYTES - len(head.encode()) - len(suffix.encode())
    body = clean(name).encode("utf-8")[: max(space, 0)].decode("utf-8", "ignore").rstrip()
    return head + (body or UNNAMED[: max(space, 0)]) + suffix


def collision(name: str, quellpfad: str) -> str:
    """Name collision inside an activity: `~<8 hex>` from the SHA-256 of the source path."""
    stem, extension = os.path.splitext(name)
    return f"{stem}~{hashlib.sha256(quellpfad.encode('utf-8')).hexdigest()[:8]}{extension}"
