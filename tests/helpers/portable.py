"""Checker for platform-safe names below data/ and submissions/ (plan readability §5, RD1, RD3, RD28)."""

import re
import unicodedata
from pathlib import Path

_FORBIDDEN = set('<>:"/\\|?*')
_RESERVED = re.compile(r"(CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])", re.IGNORECASE)
_ID_SUFFIX = re.compile(r"__[a-z]?[0-9]+$")


def units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def segment_problems(segment: str, *, folder: bool = False) -> list[str]:
    found = []
    if not segment:
        found.append("empty")
    if set(segment) & _FORBIDDEN or any(unicodedata.category(c).startswith("C") for c in segment):
        found.append("forbidden character")
    if _RESERVED.fullmatch(segment.split(".")[0].rstrip(" ")):
        found.append("reserved stem")
    if segment.endswith((".", " ")) or segment.startswith((" ",)):
        found.append("dot or space at the end")
    if len(segment.encode("utf-8")) > 120:
        found.append("over 120 bytes")
    if folder and units(segment) > 64:
        found.append("folder segment over 64 units")
    if _ID_SUFFIX.search(Path(segment).stem if not folder else segment):
        found.append("ID suffix")
    if unicodedata.normalize("NFC", segment) != segment:
        found.append("not NFC")
    return found


def tree_problems(base: Path, *, keep: frozenset[Path] = frozenset()) -> list[str]:
    """Every entry below `base` (data/ or submissions/); paths in `keep` and below are skipped."""
    found = []
    for path in sorted(base.rglob("*")):
        if any(path == k or path.is_relative_to(k) for k in keep):
            continue
        rel = path.relative_to(base).as_posix()
        folder = path.is_dir()
        for problem in segment_problems(path.name, folder=folder):
            found.append(f"{rel}: {problem}")
        if units(rel) > (160 if folder else 200):
            found.append(f"{rel}: path over {160 if folder else 200} units")
    for directory in [base, *(p for p in base.rglob("*") if p.is_dir())]:
        names = [unicodedata.normalize("NFC", p.name).casefold() for p in directory.iterdir()]
        if len(names) != len(set(names)):
            found.append(f"{directory.relative_to(base).as_posix()}: siblings equal after casefold")
    return found
