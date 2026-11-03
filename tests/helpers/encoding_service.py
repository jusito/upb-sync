"""Kodierdienst im Testprozess: arbeitet alle offenen Aufträge ab wie der laufende Dienst (Plan §6)."""

import io
from dataclasses import dataclass
from pathlib import Path

from panda_sync.storage.state import load, load_service_state
from panda_sync.output.log import Log
from panda_sync.secret.register import SecretRegister
from panda_sync.media.encoding_service import Service


@dataclass
class Result:
    dateien: set[Path]  # Ziele und Kopien der übernommenen Aufträge
    discarded: list[str]  # Fehlercodes neu verworfener Aufträge


def encode_jobs(storage) -> Result:
    root = storage.root
    before = load(storage)
    previously = len((load_service_state(storage) or {}).get("verworfen", []))
    log = Log.only_stderr(SecretRegister(), strict=True, stderr=io.StringIO())
    service = Service(root, log, wait=lambda seconds: None)
    service.start(heartbeat=False)
    try:
        while service.tick() == 0:
            pass
    finally:
        service.terminate()
    after = load(storage)
    kodiert = {e.lokaler_pfad for e in after.dateien if e.kodiert}
    dateien = set()
    for k, a in before.kodierung.items():
        if k not in after.kodierung:
            destinations = [before.teile[k]["ziel"], *(x["ziel"] for x in a["kopien"])]
            dateien |= {root / z for z in destinations if z in kodiert}
    return Result(dateien, [m["fehler"] for m in load_service_state(storage)["verworfen"][previously:]])
