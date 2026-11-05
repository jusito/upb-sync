"""Fake `ffmpeg` in PATH (plan Medien-zweistufig §11): counts starts and concurrency, behavior per test.

The script gets only PATH from `ffmpeg_stream`; configuration and counters therefore live below a fixed
directory. Output is a prepared valid MP4 or a deliberate misbehavior.
"""

import json
import sys
from pathlib import Path

SCRIPT = r'''#!{python}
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
    if modus == "halb":  # writes half of the output, then hangs (a kill while ffmpeg writes)
        with open(sys.argv[-1], "wb") as aus:
            daten = Path(konf["ausgabe"]).read_bytes()
            aus.write(daten[: len(daten) // 2])
            aus.flush()
        (basis / "halb").write_text("")
        time.sleep(60)
    with open(sys.argv[-1], "wb") as aus:
        aus.write(b"kein mp4" if modus == "muell" else Path(konf["ausgabe"]).read_bytes())
finally:
    (aktiv / str(os.getpid())).unlink(missing_ok=True)
'''


class FakeFfmpeg:
    def __init__(self, base: Path, output: Path):
        self.base = base
        self.output = output
        base.mkdir(parents=True, exist_ok=True)
        (base / "bin").mkdir(exist_ok=True)
        script = base / "bin" / "ffmpeg"
        script.write_text(SCRIPT.format(python=sys.executable, basis=str(base)))
        script.chmod(0o755)
        self.configure()

    @property
    def bin(self) -> Path:
        return self.base / "bin"

    def configure(self, mode: str = "ok", sleep: float = 0.0) -> None:
        (self.base / "konfig.json").write_text(json.dumps({"modus": mode, "schlaf": sleep,
                                                             "ausgabe": str(self.output)}))

    def running(self) -> list[int]:
        """PIDs of fake processes that are still running (a killed service leaves its child behind)."""
        folder = self.base / "aktiv"
        return [int(p.name) for p in folder.iterdir()] if folder.exists() else []

    def starts(self) -> list[dict]:
        path = self.base / "starts.jsonl"
        return [json.loads(z) for z in path.read_text().splitlines()] if path.exists() else []
