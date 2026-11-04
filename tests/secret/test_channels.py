"""Secret channels end to end (plan step 9; spec.md S3, T-05 part A).

The CLI runs as a subprocess with a fake adapter against the local
server. All secrets are synthetic and generated at runtime. A
scan thread checks file names and contents already during the run.
"""

from helpers.credentials_file import credentials_text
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


def test_no_secret_in_any_channel(testserver, tmp_path):
    user = "nutzer" + secrets.token_hex(4)
    user_password = 'Pw"' + secrets.token_urlsafe(9) + '\\<&>+ %/ä'
    special = 'S"' + secrets.token_urlsafe(8) + '\\/<&>ü'
    cookie = secrets.token_hex(16)
    logintoken = secrets.token_hex(16)
    sesskey = secrets.token_hex(5)
    paul_session = str(secrets.randbelow(9 * 10**14) + 10**14)
    all = [user, user_password, cookie, logintoken, sesskey, paul_session, special]

    root = tmp_path / "panda"
    for name in ("data", "submissions", "logs", "state", "config"):
        (root / name).mkdir(parents=True)
    credentials = tmp_path / "secret" / "uni_credentials"
    credentials.parent.mkdir()
    credentials.write_text(credentials_text(user, user_password), encoding="utf-8")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    (fake_bin / "ffmpeg").write_text(f"#!/bin/sh\necho {sesskey}\ncat '{credentials}'\ncat '{credentials}' >&2\nexit 0\n")
    (fake_bin / "ffmpeg").chmod(0o755)

    s = testserver
    s.route("GET", PANDA, "/login/index.php",
            header={"Set-Cookie": f"MoodleSessionupblms={cookie}; path=/; secure; HttpOnly"},
            body=f'<input type="hidden" name="logintoken" value="{logintoken}">'.encode())
    s.route("POST", PANDA, "/login/index.php", status=303, header={"Location": f"https://{PANDA}/login/index.php?testsession=5"})
    s.route("GET", PANDA, "/login/index.php?testsession=5", status=303, header={"Location": f"https://{PANDA}/my/"})
    s.route("GET", PANDA, "/my/courses.php", body=f'M.cfg = {{"sesskey":"{sesskey}"}};'.encode())
    s.route("POST", PANDA, "/lib/ajax/service.php", body=b'[{"error":false,"data":{}}]')
    page = "\n".join([
        f"PAUL geheim:{paul_session}",
        f"Link: [Kurs](https://{PANDA}/course/view.php?id=1&sesskey={sesskey})",
        f"Link: <https://videos.uni-paderborn.de/media/embed?key={cookie}>",
        f"Link: [Stundenplan](https://paul.uni-paderborn.de/scripts/mgrqispi.dll?ARGUMENTS=-N{paul_session},-N000441)",
        f"Link: https://example.org/extern?t={logintoken}",
        f"Link: [Base64](https://example.org/b?x={base64.b64encode(sesskey.encode()).decode()})",
        "Link: [Frei](https://example.org/frei)",
        "JSON: " + json.dumps({"geheim": special}),
        "Link: [Klein](https://example.org/k?s="
        + re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quote(special, safe="")) + ")",
    ])
    s.route("GET", PANDA, "/course/view.php", body=page.encode())
    content = b"x" * (64 * 1024 - 10) + paul_session.encode() + b"y" * 1000
    s.route("GET", PANDA, "/pluginfile.php/55/mod_resource/content/0/download.bin", body=content,
            header={"Content-Disposition": f'attachment; filename="{paul_session}.ics"'})

    variants = set().union(*(_variants(g) for g in all))
    env = {**os.environ, "PANDA_ROOT": str(root), "PANDA_CREDENTIALS_FILE": str(credentials),
           "TESTSERVER_PORT": str(s.port), "PATH": f"{fake_bin}:{os.environ['PATH']}"}
    with Scanner(root, variants) as scanner:
        run = subprocess.run(
            [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(TESTS)!r}); "
             "from helpers.channel_adapter import start; sys.exit(start())"],
            capture_output=True, env=env, timeout=120,
        )

    assert run.returncode == 1, run.stderr.decode(errors="replace")[-2000:]
    assert run.stdout == b""
    assert not _hit(run.stderr, variants)
    assert scanner.match == []
    assert any(".tmp-" in p for p in scanner.seen), "Scan während des Laufs hat keine Temp-Datei gesehen"

    kurs = root / "data" / "WS2026-27" / "Kurs__1"
    md = (kurs / "anweisungen.md").read_text(encoding="utf-8")
    assert f"[Kurs](https://{PANDA}/course/view.php?id=1)" in md
    assert md.count("[Link entfernt]") == 5  # ViMP, PAUL and three external links with a secret
    assert "[Frei](https://example.org/frei)" in md
    for file in ("seite_roh.html", f"{paul_session}.ics", "download.bin", "abbruch.bin", f"{sesskey}.txt",
                  "daten.json", "daten2.json"):
        assert not (kurs / file).exists()
    assert not any(n.startswith(".tmp-") for n in os.listdir(kurs))

    (log_file,) = (root / "logs").iterdir()
    lines = [json.loads(z) for z in log_file.read_text(encoding="utf-8").splitlines()]
    error = [z.get("error") for z in lines]
    assert error.count("secret_in_output") == 8, lines
    assert "library_log" in error and "python_warning" in error and "internal_error" in error
    assert any(z.get("step") == "ffmpeg" and z.get("value") == 0 for z in lines)
    assert {z.get("rule") for z in lines} >= {"P1", "P2", "P3", "P4", "P7", "P11"}
    state = json.loads((root / "state" / "state.json").read_text(encoding="utf-8"))
    assert state["laeufe"][-1]["exit_code"] == 1
