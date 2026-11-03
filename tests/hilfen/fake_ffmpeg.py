"""Fake-`ffmpeg` im PATH (Plan Medien-zweistufig §11): zählt Starts und Gleichzeitigkeit, Verhalten je Test.

Das Skript bekommt von `ffmpeg_strom` nur PATH; Konfiguration und Zähler liegen deshalb unter einem fest
eingetragenen Verzeichnis. Ausgabe ist eine vorbereitete, gültige MP4 oder ein gewolltes Fehlverhalten.
"""

import json
import sys
from pathlib import Path

SKRIPT = r'''#!{python}
import json, os, signal, sys, time
from pathlib import Path
basis = Path({basis!r})
konf = json.loads((basis / "konfig.json").read_text())
aktiv = basis / "aktiv"
aktiv.mkdir(exist_ok=True)
(aktiv / str(os.getpid())).write_text("")
gleichzeitig = len(list(aktiv.iterdir()))
fds = sorted(os.readlink(f"/proc/self/fd/{{n}}") for n in os.listdir("/proc/self/fd")
             if os.path.exists(f"/proc/self/fd/{{n}}"))
with open(basis / "starts.jsonl", "a") as log:
    log.write(json.dumps({{"pid": os.getpid(), "gleichzeitig": gleichzeitig, "fds": fds, "args": sys.argv[1:]}}) + "\n")
try:
    ende = time.monotonic() + konf.get("schlaf", 0)
    while time.monotonic() < ende:
        time.sleep(0.02)
    modus = konf.get("modus", "ok")
    if modus == "sigkill":
        os.kill(os.getpid(), signal.SIGKILL)
    if modus == "exit":
        sys.exit(1)
    if modus == "exit255":  # so endet ffmpeg nach selbst abgefangenem SIGTERM/SIGINT
        sys.exit(255)
    with open(sys.argv[-1], "wb") as aus:
        aus.write(b"kein mp4" if modus == "muell" else Path(konf["ausgabe"]).read_bytes())
finally:
    (aktiv / str(os.getpid())).unlink(missing_ok=True)
'''


class FakeFfmpeg:
    def __init__(self, basis: Path, ausgabe: Path):
        self.basis = basis
        self.ausgabe = ausgabe
        basis.mkdir(parents=True, exist_ok=True)
        (basis / "bin").mkdir(exist_ok=True)
        skript = basis / "bin" / "ffmpeg"
        skript.write_text(SKRIPT.format(python=sys.executable, basis=str(basis)))
        skript.chmod(0o755)
        self.konfiguriere()

    @property
    def bin(self) -> Path:
        return self.basis / "bin"

    def konfiguriere(self, modus: str = "ok", schlaf: float = 0.0) -> None:
        (self.basis / "konfig.json").write_text(json.dumps({"modus": modus, "schlaf": schlaf,
                                                             "ausgabe": str(self.ausgabe)}))

    def starts(self) -> list[dict]:
        pfad = self.basis / "starts.jsonl"
        return [json.loads(z) for z in pfad.read_text().splitlines()] if pfad.exists() else []
