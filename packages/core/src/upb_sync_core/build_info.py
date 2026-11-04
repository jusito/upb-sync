"""Version and commit of the running image for `run_start` and `service_start` (D65).

The build stage `build-info` writes the commit into a fixed file; without an image (local run) or with an
invalid file the value is `unknown`.
"""

import re
from importlib import metadata
from pathlib import Path

COMMIT_FILE = Path("/usr/local/share/panda-sync/build-commit")
UNKNOWN = "unknown"
VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+!-]{0,39}")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def version() -> str:
    try:
        value = metadata.version("upb-sync-core")
    except metadata.PackageNotFoundError:
        return UNKNOWN
    return value if isinstance(value, str) and VERSION.fullmatch(value) else UNKNOWN


def commit() -> str:
    """Exactly one line with 40 or 64 lowercase hex digits, otherwise `unknown`."""
    try:
        text = COMMIT_FILE.read_bytes().decode("ascii")
    except (OSError, UnicodeError):
        return UNKNOWN
    value = text[:-1] if text.endswith("\n") else text
    return value if COMMIT.fullmatch(value) else UNKNOWN
