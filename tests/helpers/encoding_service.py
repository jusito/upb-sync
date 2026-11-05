"""Encoding service in the test process: works off all open jobs like the running service (plan §6)."""

import io
from dataclasses import dataclass
from pathlib import Path

from upb_sync_core.storage.state import load, load_service_state
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_encode_videos.encoding_service import Service


@dataclass
class Result:
    files: set[Path]  # Targets and copies of the taken-over jobs
    discarded: list[str]  # Error codes of newly discarded jobs


def encode_jobs(storage, settings=None) -> Result:
    root = storage.root
    before = load(storage)
    previously = len((load_service_state(storage) or {}).get("discarded", []))
    log = Log.only_stderr(SecretRegister(), strict=True, stderr=io.StringIO())
    options = {} if settings is None else {"settings": settings}
    service = Service(root, log, wait=lambda seconds: None, **options)
    service.start(heartbeat=False)
    try:
        while service.tick() == 0:
            pass
    finally:
        service.terminate()
    after = load(storage)
    encoded = {e.local_path for e in after.files if e.encoded}
    files = set()
    for k, a in before.encoding_jobs.items():
        if k not in after.encoding_jobs:
            destinations = [before.parts[k]["target"], *(x["target"] for x in a["copies"])]
            files |= {root / z for z in destinations if z in encoded}
    return Result(files, [m["error"] for m in load_service_state(storage)["discarded"][previously:]])


def raise_unexpected():
    """An unexpected error raised in an importable module: its `__name__` is a valid log location. Test modules of
    the member `services/encode-videos/` get a module name with a hyphen under `--import-mode=importlib`."""
    raise RuntimeError("synthetisch")
