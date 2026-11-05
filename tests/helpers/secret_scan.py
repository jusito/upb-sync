"""Independent secret scan for channel tests of every member (spec.md S3, T-05 part A).

Moved from the sync test `secret/test_channels.py` (code review RL-R2): tests of the core and of `tests/` use it too.
"""

import base64
import html
import json
import os
import threading
from pathlib import Path
from urllib.parse import quote, quote_plus, unquote_to_bytes


def _variants(secret: str) -> set[bytes]:
    """Independent of the SecretRegister: raw, URL, Base64, hex, HTML."""
    unparsed = secret.encode()
    v = {unparsed, quote(secret, safe="").encode(), quote_plus(secret).encode(), unparsed.hex().encode(),
         unparsed.hex().upper().encode(), html.escape(secret).encode(), html.escape(secret, quote=False).encode()}
    for ascii_ in (True, False):
        j = json.dumps(secret, ensure_ascii=ascii_)[1:-1].encode()
        v |= {j, j.replace(b"/", b"\\/")}
    for k in range(3):
        for enc in (base64.b64encode, base64.urlsafe_b64encode):
            kodiert = enc(b"\0" * k + unparsed)
            v.add(kodiert[(8 * k + 5) // 6:(8 * (k + len(unparsed))) // 6])
    return {x for x in v if len(x) >= 4}


def _views(payload: bytes) -> list[bytes]:
    """Independent decoding: percent codes in any spelling, HTML entities."""
    return [payload, unquote_to_bytes(payload), unquote_to_bytes(payload.replace(b"+", b" ")),
            html.unescape(payload.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")]


def _hit(payload: bytes, variants: set[bytes]) -> bool:
    return any(v in s for s in _views(payload) for v in variants)


class Scanner:
    def __init__(self, root: Path, variants: set[bytes]):
        self.root, self.variants = root, variants
        self.match: list[str] = []
        self.seen: set[str] = set()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def scan(self) -> None:
        for base, dir, dateien in os.walk(self.root):
            for name in dir + dateien:
                path = os.path.join(base, name)
                self.seen.add(os.path.relpath(path, self.root))
                if _hit(name.encode(), self.variants):
                    self.match.append(f"Name: {os.path.relpath(path, self.root)}")
            for name in dateien:
                try:
                    with open(os.path.join(base, name), "rb") as file:
                        content = file.read()
                except OSError:
                    continue
                if _hit(content, self.variants):
                    self.match.append(f"Inhalt: {os.path.relpath(os.path.join(base, name), self.root)}")

    def _run(self) -> None:
        while not self._stop.is_set():
            self.scan()
            self._stop.wait(0.01)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()
        self.scan()
