"""Manifest in `state/state.json` (plan readability §4, D82): source ID → path, plus the former adapter files.

`reviews` (plan quiz-submissions §4.3, user-decisions §4.2): attempt ID → course, cmid, number `k` and path of
`review-<k>.md`; after a load also the phase, `finished`, the close used, the grade digest and the SHA-256 of the
written file (D155). An entry without them counts as changed.

An activity with `file: true` is a single file at `path`, not a folder (plan operator-config §5a, D217).

Keys are Moodle IDs as decimal strings. Paths are relative to the root, below `data/`,
without `.`, `..` or empty parts; no path occurs twice. `title` and `name` are the source values.
"""

import re

SECTIONS = ("courses", "sections", "activities", "announcements", "grade_items", "reviews")
# Sections added after state version 2 was introduced: a state.json without them reads them as empty.
LATER_SECTIONS = ("reviews",)
# Sections of the removed submissions/ (D154): dropped when read, so the next save writes the state without them.
RETIRED_SECTIONS = ("submissions", "submission_courses")
GRADE_COLUMNS = frozenset({"grade", "range", "percentage", "lettergrade", "rank", "weight", "contributiontocoursetotal"})
_ID = re.compile(r"[1-9][0-9]{0,17}")
_GRADE_KEY = re.compile(r"(item|category|cm)-[1-9][0-9]{0,17}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:00Z")
_HEX64 = re.compile(r"[0-9a-f]{64}")
REVIEW_PHASES = frozenset({"immediately_after", "later_while_open", "after_close"})


def empty() -> dict:
    return {name: {} for name in SECTIONS}


def complete(manifest) -> dict:
    """The manifest with every section of `LATER_SECTIONS` that it lacks, as empty, and without the
    `RETIRED_SECTIONS` (state version stays 2)."""
    if isinstance(manifest, dict):
        for name in LATER_SECTIONS:
            manifest.setdefault(name, {})
        for name in RETIRED_SECTIONS:
            manifest.pop(name, None)
    return manifest


def is_path(value, root: str = "data") -> bool:
    if not isinstance(value, str) or "\x00" in value:
        return False
    parts = value.split("/")
    return len(parts) >= 2 and parts[0] == root and all(p not in ("", ".", "..") for p in parts)


def _check(condition, what):
    if not condition:
        raise ValueError(what)


def _id(value) -> bool:
    return type(value) is int and 0 < value < 10**18


def _text(value) -> bool:
    return isinstance(value, str)


def _stamp(value) -> bool:
    return isinstance(value, str) and _STAMP.fullmatch(value) is not None


def _hex64(value) -> bool:
    return isinstance(value, str) and _HEX64.fullmatch(value) is not None


def _entry(entry, required: dict, optional: dict = {}) -> None:
    _check(isinstance(entry, dict) and set(required) <= set(entry) and not set(entry) - set(required) - set(optional),
           "manifest entry keys")
    for key, valid in {**required, **optional}.items():
        if key in entry:
            _check(valid(entry[key]), f"manifest value {key}")


def _grade_item(key, item) -> None:
    _check(isinstance(key, str) and _GRADE_KEY.fullmatch(key) is not None, "grade item key")
    _entry(item, {"kind": lambda v: v in ("item", "category"), "position": lambda v: type(v) is int and v >= 0,
                  "name": _text, "values": lambda v: isinstance(v, dict) and set(v) <= GRADE_COLUMNS
                  and all(_text(x) for x in v.values())},
           {"parent": lambda v: v is None or (isinstance(v, str) and _GRADE_KEY.fullmatch(v) is not None),
            "type": _text, "cmid": _id, "feedback": _text})


def check(manifest) -> None:
    """Strict schema; unknown keys or invalid values raise ValueError."""
    _check(isinstance(manifest, dict) and set(manifest) == set(SECTIONS), "manifest sections")
    for name in SECTIONS:
        _check(isinstance(manifest[name], dict) and all(isinstance(k, str) and _ID.fullmatch(k) for k in manifest[name]),
               f"manifest {name} keys")
    data = lambda v: is_path(v)
    for entry in manifest["courses"].values():
        _entry(entry, {"path": data, "semester": _text, "shortname": _text, "fullname": _text, "url": _text})
    for entry in manifest["sections"].values():
        _entry(entry, {"course": _id, "parent": lambda v: v is None or _id(v), "position": lambda v: type(v) is int,
                       "title": _text, "path": data})
    for entry in manifest["activities"].values():
        _entry(entry, {"course": _id, "section": _id, "position": lambda v: type(v) is int, "name": _text,
                       "module": _text, "url": _text, "path": data},
               {"status": lambda v: isinstance(v, dict) and all(_text(k) and _text(x) for k, x in v.items()),
                "file": lambda v: v is True,  # a single-file activity is a file (plan operator-config §5a, D217)
                "submitted": _stamp})  # the own submission seen first (plan calendar-confirmation §6.3, D323)
    for entry in manifest["announcements"].values():
        _entry(entry, {"course": _id, "date": lambda v: _text(v) and _DATE.fullmatch(v) is not None, "title": _text,
                       "path": lambda v: data(v) and v.endswith(".md")})
    for items in manifest["grade_items"].values():
        _check(isinstance(items, dict), "grade items")
        for key, item in items.items():
            _grade_item(key, item)
    numbers = set()
    for entry in manifest["reviews"].values():  # plan quiz-submissions §4.3, D143
        _entry(entry, {"course": _id, "cmid": _id, "number": _id,
                       "path": lambda v: data(v) and isinstance(entry.get("number"), int)
                       and v.rpartition("/")[2] == f"review-{entry['number']}.md"},
               {"phase": lambda v: isinstance(v, str) and v in REVIEW_PHASES, "finished": _stamp, "close": _stamp,
                "grade": lambda v: v is None or _hex64(v), "sha256": _hex64})
        _check((entry["cmid"], entry["number"]) not in numbers, "manifest review number twice")
        numbers.add((entry["cmid"], entry["number"]))
    found = paths(manifest)
    _check(len(found) == len(set(found)), "manifest path twice")


def paths(manifest) -> list[str]:
    """Every path of the manifest (below data/)."""
    return [e["path"] for name in ("courses", "sections", "activities", "announcements", "reviews")
            for e in manifest[name].values()]


def _below(path: str, old: str, new: str) -> str:
    if path == old:
        return new
    if path.startswith(old + "/"):
        return new + path[len(old):]
    return path


def carry(state, old: str, new: str) -> None:
    """After a rename in data/: every path at or below `old` follows (manifest, files, parts, copies)."""
    for name in ("courses", "sections", "activities", "announcements", "reviews"):
        for entry in state.manifest[name].values():
            entry["path"] = _below(entry["path"], old, new)
    for entry in state.files:
        entry.local_path = _below(entry.local_path, old, new)
    for part in state.parts.values():
        if part.get("target"):
            part["target"] = _below(part["target"], old, new)
    for job in state.encoding_jobs.values():
        for copy_item in job.get("copies", []):
            copy_item["target"] = _below(copy_item["target"], old, new)
