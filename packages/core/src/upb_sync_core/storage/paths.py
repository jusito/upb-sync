"""Path building blocks (spec.md §4, plan readability §5): platform-safe names, uniqueness and length."""

import hashlib
import html
import os
import re
import unicodedata

MAX_SEGMENT_BYTES = 120


def nn(i: int) -> str:
    return f"{i:02d}"


# D174, D216: up to two ASCII letters, one to three ASCII digits, then a separator or the end (`L1 Intro`, `03-TLS`).
NUMBERED = re.compile(r"(?:[A-Za-z]{1,2})?[0-9]{1,3}(?:[ ._\-–]|\Z)", re.ASCII)


def numbered(name: str) -> bool:
    """The cleaned name (`safe_name`) begins with its own number (plan operator-config §5)."""
    return NUMBERED.match(name) is not None


def collision(name: str, source_path: str) -> str:
    """Name collision inside an activity: `~<8 hex>` from the SHA-256 of the source path."""
    stem, extension = os.path.splitext(name)
    return f"{stem}~{hashlib.sha256(source_path.encode('utf-8')).hexdigest()[:8]}{extension}"


# Plan readability §5: platform-safe names without IDs (D81, D83, D90, D93)

FILE_LIMIT = 200  # UTF-16 units of a file path relative to data/
FOLDER_LIMIT = 160
SEGMENT_LIMIT = 64  # folder segment
LEVEL_RESERVE = 17  # per PANDA folder level that can still follow
SUBMISSION_RESERVE = len("/my-submission")  # also `/review-<k>` up to k = 999999 (plan user-decisions §5.2)
MIN_FOLDER = 16
UNNAMED = "unnamed"
_EXTENSION = re.compile(r"\.[A-Za-z0-9]{1,16}$")
_RESERVED = re.compile(r"(CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])", re.IGNORECASE)
_REPLACE = str.maketrans({":": "-", "<": "-", ">": "-", "|": "-", "/": "-", "\\": "-", '"': "'", "?": None, "*": None})
_COURSE_NUMBER = re.compile(r"^[A-Z][0-9]?\.[0-9]{3}\.[0-9]{5}(\.[A-Za-z0-9]+)?[ \-–:/,;]*")
_LANGUAGE = re.compile(r"\s*\((in |auf )?(English|Englisch|German|Deutsch|englischer Sprache|deutscher Sprache"
                       r"|engl\.|dt\.)\)\s*$", re.IGNORECASE)


def units(text: str) -> int:
    """Length in UTF-16 code units, like Windows counts (characters outside the BMP count 2)."""
    return len(text.encode("utf-16-le")) // 2


def fold(name: str) -> str:
    """Comparison form for names in one parent folder (§5.3)."""
    return unicodedata.normalize("NFC", name).casefold()


def split_extension(name: str, *, file: bool = False) -> tuple[str, str]:
    """Only files have an extension: `.` + 1 to 16 ASCII letters or digits at the end (§5.1, review L2)."""
    match = _EXTENSION.search(name) if file else None
    if match is None or match.start() == 0:
        return name, ""
    return name[: match.start()], match.group(0)


def _unescape(text: str) -> str:
    for _ in range(5):
        new = html.unescape(text)
        if new == text:
            break
        text = new
    return text


def _trim(text: str) -> str:
    return " ".join(text.split()).strip(". ")


def _reserved(name: str) -> str:
    head, dot, tail = name.partition(".")
    if _RESERVED.fullmatch(head.rstrip(" ")):
        return head.rstrip(" ") + "_" + dot + tail
    return name


def _cut(text: str, *, max_bytes: int, max_units: int | None = None) -> str:
    while text and (len(text.encode("utf-8")) > max_bytes or (max_units is not None and units(text) > max_units)):
        text = text[:-1]
    return text


def safe_name(name: str, *, file: bool = False) -> str:
    """One name segment, steps 1 to 6 of §5.1; idempotent.

    Repeated to a fixed point: removing characters can form a new entity (`&?#9` → `&#9`) or a new
    sequence for NFC.
    """
    text = name
    for _ in range(8):
        new = _safe_once(text, file=file)
        if new == text:
            break
        text = new
    return text


def _safe_once(name: str, *, file: bool) -> str:
    text = unicodedata.normalize("NFC", _unescape(name).replace("\xa0", " "))
    text = "".join(z for z in text if not unicodedata.category(z).startswith("C"))
    text = _trim(unicodedata.normalize("NFC", text.replace(": ", " - ").translate(_REPLACE)))
    for _ in range(3):  # shortening or the reserved suffix can expose dots or spaces at the end
        text = _reserved(text)
        stem, extension = split_extension(text, file=file)
        if len(text.encode("utf-8")) > MAX_SEGMENT_BYTES:
            stem = _cut(stem, max_bytes=MAX_SEGMENT_BYTES - len(extension.encode()))
        text = _trim(stem + extension)
    return text or UNNAMED


def with_counter(name: str, n: int, *, file: bool = False) -> str:
    """`Sheet (2).pdf`, `Version 1.2 (2)`: the counter goes to the end of the stem."""
    if n <= 1:
        return name
    stem, extension = split_extension(name, file=file)
    return f"{stem} ({n}){extension}"


def unique(entries, occupied=(), *, file: bool = False, files=None) -> dict:
    """§5.3: name groups with equal base name; ascending source ID gets the first free name.

    `entries` are (source ID, base name) pairs; `occupied` names are taken (reserved names, other
    manifest paths, foreign entries). Groups are handled in the order of their folded base name. `files`: the
    source IDs whose name is a file name (counter before the extension); without it `file` holds for all.
    """
    taken = {fold(n) for n in occupied}
    groups = {}
    for key, base in entries:
        groups.setdefault(fold(base), []).append((key, base))
    result = {}
    for group in sorted(groups):
        for key, base in sorted(groups[group], key=lambda e: e[0]):
            is_file = file if files is None else key in files
            n = 1
            while fold(with_counter(base, n, file=is_file)) in taken:
                n += 1
            result[key] = with_counter(base, n, file=is_file)
            taken.add(fold(result[key]))
    return result


def shorten(name: str, budget: int, *, file: bool = False) -> str | None:
    """§5.6: a fitting name stays; otherwise `<start>~<8 hex of SHA-256 over the full name><extension>`.

    None if the budget is below the minimum (folders 16 units, files `~<8 hex>` + extension).
    """
    if units(name) <= budget and len(name.encode("utf-8")) <= MAX_SEGMENT_BYTES:
        return name
    stem, extension = split_extension(name, file=file)
    tail = "~" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:8] + extension
    if (not file and budget < MIN_FOLDER) or budget < units(tail):
        return None
    start = _cut(stem, max_bytes=MAX_SEGMENT_BYTES - len(tail.encode()), max_units=budget - units(tail))
    return start.rstrip(". ") + tail


def folder_budget(parent_units: int, *, levels_below: int | None) -> int:
    """Budget of a folder segment below a parent path of `parent_units` (relative to data/).

    `levels_below`: PANDA folder levels that can still follow (course 3, section 2, subsection 1, activity 0);
    each reserves 17 units, and every PANDA level up to the activity 14 more for `/my-submission`. None:
    no PANDA level (announcements, mod_folder subfolders).
    """
    reserve = 0 if levels_below is None else LEVEL_RESERVE * levels_below + SUBMISSION_RESERVE
    return min(SEGMENT_LIMIT, FOLDER_LIMIT - parent_units - 1 - reserve)


def file_budget(parent_units: int) -> int:
    return FILE_LIMIT - parent_units - 1


def course_name(fullname: str, shortname: str) -> str:
    """§5.2.1 (D93): course name without course numbers and language notes; empty → the short name."""
    text = " ".join(_unescape(fullname).split())
    while (match := _COURSE_NUMBER.match(text)) and match.end():
        text = text[match.end():]
    while match := _LANGUAGE.search(text):
        text = text[: match.start()]
    name = safe_name(text)
    return name if name != UNNAMED else safe_name(shortname)
