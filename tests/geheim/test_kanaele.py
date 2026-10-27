"""Secret-Kanäle Ende-zu-Ende (Plan Schritt 9; spec.md S3, T-05 Teil A).

Die CLI läuft als Unterprozess mit einem Fake-Adapter gegen den lokalen
Server. Alle Secrets sind synthetisch und werden zur Laufzeit erzeugt. Ein
Scan-Thread prüft Dateinamen und Inhalte schon während des Laufs.
"""

import base64
import html
import json
import re
import os
import secrets
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import quote, quote_plus, unquote_to_bytes

TESTS = Path(__file__).resolve().parents[1]
PANDA = "panda.uni-paderborn.de"


def _varianten(geheim: str) -> set[bytes]:
    """Unabhängig vom SecretRegister: roh, URL, Base64, Hex, HTML."""
    roh = geheim.encode()
    v = {roh, quote(geheim, safe="").encode(), quote_plus(geheim).encode(), roh.hex().encode(),
         roh.hex().upper().encode(), html.escape(geheim).encode(), html.escape(geheim, quote=False).encode()}
    for ascii_ in (True, False):
        j = json.dumps(geheim, ensure_ascii=ascii_)[1:-1].encode()
        v |= {j, j.replace(b"/", b"\\/")}
    for k in range(3):
        for kod in (base64.b64encode, base64.urlsafe_b64encode):
            kodiert = kod(b"\0" * k + roh)
            v.add(kodiert[(8 * k + 5) // 6:(8 * (k + len(roh))) // 6])
    return {x for x in v if len(x) >= 4}


def _sichten(daten: bytes) -> list[bytes]:
    """Unabhängige Dekodierung: Prozentcodes beliebiger Schreibweise, HTML-Entitäten."""
    return [daten, unquote_to_bytes(daten), unquote_to_bytes(daten.replace(b"+", b" ")),
            html.unescape(daten.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape")]


def _getroffen(daten: bytes, varianten: set[bytes]) -> bool:
    return any(v in s for s in _sichten(daten) for v in varianten)


class Scanner:
    def __init__(self, wurzel: Path, varianten: set[bytes]):
        self.wurzel, self.varianten = wurzel, varianten
        self.treffer: list[str] = []
        self.gesehen: set[str] = set()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._lauf, daemon=True)

    def scanne(self) -> None:
        for basis, ordner, dateien in os.walk(self.wurzel):
            for name in ordner + dateien:
                pfad = os.path.join(basis, name)
                self.gesehen.add(os.path.relpath(pfad, self.wurzel))
                if _getroffen(name.encode(), self.varianten):
                    self.treffer.append(f"Name: {os.path.relpath(pfad, self.wurzel)}")
            for name in dateien:
                try:
                    with open(os.path.join(basis, name), "rb") as datei:
                        inhalt = datei.read()
                except OSError:
                    continue
                if _getroffen(inhalt, self.varianten):
                    self.treffer.append(f"Inhalt: {os.path.relpath(os.path.join(basis, name), self.wurzel)}")

    def _lauf(self) -> None:
        while not self._stop.is_set():
            self.scanne()
            self._stop.wait(0.01)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()
        self.scanne()


def test_kein_secret_in_irgendeinem_kanal(testserver, tmp_path):
    benutzer = "nutzer" + secrets.token_hex(4)
    passwort = 'Pw"' + secrets.token_urlsafe(9) + '\\<&>+ %/ä'
    sonder = 'S"' + secrets.token_urlsafe(8) + '\\/<&>ü'
    cookie = secrets.token_hex(16)
    logintoken = secrets.token_hex(16)
    sesskey = secrets.token_hex(5)
    paul_sitzung = str(secrets.randbelow(9 * 10**14) + 10**14)
    alle = [benutzer, passwort, cookie, logintoken, sesskey, paul_sitzung, sonder]

    wurzel = tmp_path / "panda"
    for name in ("data", "abgaben", "logs", "state", "config"):
        (wurzel / name).mkdir(parents=True)
    zugang = tmp_path / "secret" / "uni_zugang"
    zugang.parent.mkdir()
    zugang.write_text(f"benutzer={benutzer}\npasswort={passwort}\n", encoding="utf-8")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    (fake_bin / "ffmpeg").write_text(f"#!/bin/sh\necho {sesskey}\ncat '{zugang}'\ncat '{zugang}' >&2\nexit 0\n")
    (fake_bin / "ffmpeg").chmod(0o755)

    s = testserver
    s.route("GET", PANDA, "/login/index.php",
            header={"Set-Cookie": f"MoodleSessionupblms={cookie}; path=/; secure; HttpOnly"},
            body=f'<input type="hidden" name="logintoken" value="{logintoken}">'.encode())
    s.route("POST", PANDA, "/login/index.php", status=303, header={"Location": f"https://{PANDA}/login/index.php?testsession=5"})
    s.route("GET", PANDA, "/login/index.php?testsession=5", status=303, header={"Location": f"https://{PANDA}/my/"})
    s.route("GET", PANDA, "/my/courses.php", body=f'M.cfg = {{"sesskey":"{sesskey}"}};'.encode())
    s.route("POST", PANDA, "/lib/ajax/service.php", body=b'[{"error":false,"data":{}}]')
    seite = "\n".join([
        f"PAUL geheim:{paul_sitzung}",
        f"Link: [Kurs](https://{PANDA}/course/view.php?id=1&sesskey={sesskey})",
        f"Link: <https://videos.uni-paderborn.de/media/embed?key={cookie}>",
        f"Link: [Stundenplan](https://paul.uni-paderborn.de/scripts/mgrqispi.dll?ARGUMENTS=-N{paul_sitzung},-N000441)",
        f"Link: https://example.org/extern?t={logintoken}",
        f"Link: [Base64](https://example.org/b?x={base64.b64encode(sesskey.encode()).decode()})",
        "Link: [Frei](https://example.org/frei)",
        "JSON: " + json.dumps({"geheim": sonder}),
        "Link: [Klein](https://example.org/k?s="
        + re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quote(sonder, safe="")) + ")",
    ])
    s.route("GET", PANDA, "/course/view.php", body=seite.encode())
    inhalt = b"x" * (64 * 1024 - 10) + paul_sitzung.encode() + b"y" * 1000
    s.route("GET", PANDA, "/pluginfile.php/55/mod_resource/content/0/download.bin", body=inhalt,
            header={"Content-Disposition": f'attachment; filename="{paul_sitzung}.ics"'})

    varianten = set().union(*(_varianten(g) for g in alle))
    env = {**os.environ, "PANDA_ROOT": str(wurzel), "PANDA_ZUGANG_DATEI": str(zugang),
           "TESTSERVER_PORT": str(s.port), "PATH": f"{fake_bin}:{os.environ['PATH']}"}
    with Scanner(wurzel, varianten) as scanner:
        lauf = subprocess.run(
            [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(TESTS)!r}); "
             "from hilfen.kanal_adapter import starte; sys.exit(starte())"],
            capture_output=True, env=env, timeout=120,
        )

    assert lauf.returncode == 1, lauf.stderr.decode(errors="replace")[-2000:]
    assert lauf.stdout == b""
    assert not _getroffen(lauf.stderr, varianten)
    assert scanner.treffer == []
    assert any(".tmp-" in p for p in scanner.gesehen), "Scan während des Laufs hat keine Temp-Datei gesehen"

    kurs = wurzel / "data" / "WS2026-27" / "Kurs__1"
    md = (kurs / "anweisungen.md").read_text(encoding="utf-8")
    assert f"[Kurs](https://{PANDA}/course/view.php?id=1)" in md
    assert md.count("[Link entfernt]") == 5  # ViMP, PAUL und drei externe Links mit Secret
    assert "[Frei](https://example.org/frei)" in md
    for datei in ("seite_roh.html", f"{paul_sitzung}.ics", "download.bin", "abbruch.bin", f"{sesskey}.txt",
                  "daten.json", "daten2.json"):
        assert not (kurs / datei).exists()
    assert not any(n.startswith(".tmp-") for n in os.listdir(kurs))

    (logdatei,) = (wurzel / "logs").iterdir()
    zeilen = [json.loads(z) for z in logdatei.read_text(encoding="utf-8").splitlines()]
    fehler = [z.get("fehler") for z in zeilen]
    assert fehler.count("secret_in_ausgabe") == 8, zeilen
    assert "bibliothek_log" in fehler and "python_warnung" in fehler and "interner_fehler" in fehler
    assert any(z.get("schritt") == "ffmpeg" and z.get("wert") == 0 for z in zeilen)
    assert {z.get("regel") for z in zeilen} >= {"P1", "P2", "P3", "P4", "P7", "P11"}
    state = json.loads((wurzel / "state" / "state.json").read_text(encoding="utf-8"))
    assert state["laeufe"][-1]["exit_code"] == 1
