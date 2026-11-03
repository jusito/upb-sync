"""Kodieraufträge: Quellinhalt (Plan Medien-zweistufig §4.2)."""

import hashlib
import json


def quellinhalt(quellpfad: str, hashes: list[str]) -> str:
    """ViMP und direkte Videos: SHA-256 der einen Rohdatei; YouTube: Digest über alle Spuren in Reihenfolge."""
    if quellpfad.startswith("youtube/"):
        kanonisch = json.dumps(["youtube-quellinhalt-v1", list(hashes)], ensure_ascii=True, separators=(",", ":"))
        return hashlib.sha256(kanonisch.encode("ascii")).hexdigest()
    return hashes[0]
