"""One-step migration of a storage with state version 1 (plan readability §8, D85).

The only code that reads the old names (layout with ID suffixes, German state keys). It plans read-only,
checks the plan without changing anything, writes the journal `state/migration.json` with the operations and
the new state, and then executes:

1. renames per parent folder, deepest folders first, in two phases through `.tmp-move-<index>`;
2. rewrites of the event inventories and the moves of the parts;
3. `state.json` version 2;
4. deletions (adapter files, empty Markdown files, old inventories);
5. the journal is deleted.

Every step can be resumed after an abort. The state of a rename is found through the inode of its source
(`lstat`), never through names; an ancestor rename in phase 2 or done makes it done (§8.3). Renames never
replace an existing path (RENAME_NOREPLACE). `submissions/` is only read.
"""

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from upb_sync_core.events import model as events_model
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.views import is_empty
from upb_sync_core.storage import manifest as manifest_schema
from upb_sync_core.storage import paths
from upb_sync_core.storage import lock
from upb_sync_core.storage import state as status
from upb_sync_core.storage.storage import DATA, STATE, SUBMISSIONS, PathInvalid, Storage

JOURNAL = "migration.json"
JOURNAL_VERSION = 1
OLD_LOCK = ".sperre"
OLD_SERVICE_LOCK = ".kodierdienst.sperre"
OLD_SERVICE_FILE = "kodierdienst.json"
PANDA = "https://panda.uni-paderborn.de"
_COURSE = re.compile(r"(.*)__([0-9]+)$")
_SECTION = re.compile(r"([0-9]{2,})_(.*)__s([0-9]+)$")
_ACTIVITY = re.compile(r"([0-9]{2,})_(.*)__m([0-9]+)$")
_SUBMISSION = re.compile(r"(.*)__m([0-9]+)$")
_NEWS = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})__d([0-9]+)(\.md)?$")
_YOUTUBE = re.compile(r"youtube__([A-Za-z0-9_-]{11})\.mp4$")
_PART = re.compile(r"([0-9a-f]{16})\.teil$")
_INVENTORY = re.compile(r"(kurs|allgemein|stundenplan)-(.+)\.json$")
_MENU = (" Aktionen Bewertungsanalyse", " Actions Grade analysis")
PHASE1, PHASE2, DONE = "phase1", "phase2", "done"


class MigrationFailed(Exception):
    """Exit 4 `migration_failed`; `step` where it stopped, `index` of the operation if any."""

    def __init__(self, step: str, index: int | None = None):
        super().__init__(step)
        self.step = step
        self.index = index


def _checkpoint(label: str) -> None:
    """Hook before and after every operation and step (tests inject aborts here)."""


def _lstat(path: Path):
    return os.lstat(path)


# Old values (§3)

def legacy_grade_value(value: str) -> str:
    """Menu text rule for values of `bewertung.json` (B5, review L2)."""
    text = " ".join(str(value).split())
    for suffix in _MENU:
        if text == suffix.strip():
            return ""
        if text.endswith(suffix):
            return text[: -len(suffix)]
    return text


_EVENT_FIELDS = {"quelle": "source", "herkunft": "subsources", "typ": "type", "titel": "title", "zeit": "time",
                 "verbindlich": "binding", "zuordnung": "attribution", "abgerufen": "fetched",
                 "vorbehalt": "caveats", "geltungsbereich": "scope", "ort": "location", "kurs": "course",
                 "lv_nummer": "paul_course_number", "aktivitaet": "activity", "bezug": "related"}
_TIME_FIELDS = {"art": "kind", "ende": "end", "mehrdeutig": "ambiguous", "rohtext": "raw_text"}
_TIME_KINDS = {"zeitpunkt": "time-point", "datum": "date", "unbekannt": "unknown"}
_SUBSOURCES = {"panda-monatsansicht": "panda-month-view", "panda-aufgabenseite": "panda-assignment-page",
               "paul-pruefungen": "paul-exams", "regeln": "rules"}
_TYPES = {"abgabe": "submission", "oeffnet": "opens", "schliesst": "closes", "pruefung": "exam",
          "veranstaltung": "course-event", "anmeldung": "registration", "abmeldung": "deregistration",
          "vorlesungszeit": "lecture-period", "sonstiges": "other", "beurteilung-oeffnet": "grading-opens",
          "beurteilung-schliesst": "grading-closes", "vorlesungsfrei": "lecture-free"}
_VALUES = {"source": {"regeln": "rules"}, "attribution": {"sicher": "safe", "offen": "open"},
           "scope": {"allgemein": "general", "fakultaet-kw": "faculty-kw", "lehreinheiten": "teaching-units"}}
_CAVEATS = {"stichtag-unklar": "cutoff-date-unclear", "id-vorlaeufig": "id-provisional"}
_LINES = {"vorlesungszeit": "lecture-period", "vorlesungsfrei-weihnachten": "lecture-free-christmas"}


def event_id(old: str) -> str:
    """Bijective mapping of the old event IDs (§3.6)."""
    parts = old.split(":")
    if parts[0] == "panda" and len(parts) == 4 and parts[1] == "cm":
        parts[3] = _TYPES.get(parts[3], parts[3])
    elif parts[0] == "paul" and len(parts) >= 3:
        parts[1] = {"sitzung": "session", "pruefung": "exam"}.get(parts[1], parts[1])
    elif parts[0] == "uni-web" and len(parts) == 3:
        line = parts[2]
        parts[2] = _LINES.get(line, "other-" + line.removeprefix("sonstiges-") if line.startswith("sonstiges-") else line)
    elif parts[0] == "regeln":
        parts[0] = "rules"
    return ":".join(parts)


def events_v2(old) -> dict:
    """`termine.json` version 1 → `events.json` version 2 (§3.5); ValueError if the result is not valid."""
    if not isinstance(old, dict) or old.get("version") != 1 or not isinstance(old.get("termine"), list):
        raise ValueError("events version 1")
    events = []
    for e in old["termine"]:
        if not isinstance(e, dict):
            raise ValueError("event")
        new = {}
        for key, value in e.items():
            name = _EVENT_FIELDS.get(key, key)
            if name == "subsources":
                value = [_SUBSOURCES.get(v, v) for v in value]
            elif name == "type":
                value = _TYPES.get(value, value)
            elif name == "caveats":
                value = [_CAVEATS.get(v, v) for v in value]
            elif name in ("id", "related"):
                value = event_id(value)
            elif name == "time" and isinstance(value, dict):
                value = {_TIME_FIELDS.get(k, k): (_TIME_KINDS.get(v, v) if k == "art" else v) for k, v in value.items()}
            elif name in _VALUES:
                value = _VALUES[name].get(value, value)
            new[name] = value
        events.append(new)
    return events_model.to_json(events_model.from_json({"version": events_model.VERSION, "events": events}))


_FETCH_KEYS = {"panda-monatsansicht": "panda-month-view", "uni-web-fristen": "uni-web-deadlines", "regeln": "rules"}
_FETCH_FIELDS = {"abgerufen": "fetched", "von": "from", "bis": "until", "semestergrenzen": "semester_boundaries",
                 "vorlesungszeiten": "lecture_periods", "geaendert": "changed", "beginn": "begin", "ende": "end"}
_FILE_FIELDS = {"quellpfad": "source_path", "groesse": "size", "lokaler_pfad": "local_path", "kodiert": "encoded",
                "spuren": "tracks", "quellidentitaet": "source_identity",
                "quellinhalt_sha256": "source_content_sha256"}
_PART_FIELDS = {"quellidentitaet": "source_identity", "quellpfad": "source_path", "ziel": "target",
                "gesamt": "total", "laenge": "length", "vollstaendig": "complete", "groesse": "size"}
_JOB_FIELDS = {"eingaben": "inputs", "quellinhalt_sha256": "source_content_sha256", "quellpfad": "source_path",
               "quellidentitaet": "source_identity", "spuren": "tracks", "dauer": "duration", "kurs": "course",
               "kopien": "copies", "seit": "since", "groesse": "size", "ziel": "target"}
_ROLES = {"studierend": "student", "lehrend": "teaching", "unklar": "unclear"}
_SERVICE_FIELDS = {"epoche": "epoch", "naechste_nr": "next_number", "herzschlag": "heartbeat", "versuch": "attempt",
                   "auftrag": "job", "quellinhalt_sha256": "source_content_sha256", "beginn": "started",
                   "abbruch": "interrupted", "fehlschlaege": "failures", "seit": "since", "anzahl": "count",
                   "verworfen": "discarded", "nr": "number", "kurs": "course", "fehler": "error", "zeit": "time",
                   "wiederholungen": "retries", "zuletzt": "last"}


def _keys(node, table):
    if isinstance(node, dict):
        return {table.get(k, k): _keys(v, table) for k, v in node.items()}
    if isinstance(node, list):
        return [_keys(v, table) for v in node]
    return node


def _fetch_key(key: str) -> str:
    if key.startswith("paul-pruefungen:"):
        return "paul-exams:" + key.removeprefix("paul-pruefungen:")
    return _FETCH_KEYS.get(key, key)


def service_state_v2(old) -> dict | None:
    """`kodierdienst.json` version 1 → `encoding-service.json` version 2 (§3.4); None if invalid."""
    if not isinstance(old, dict) or old.get("version") != 1:
        return None
    new = {}
    for key, value in old.items():
        name = _SERVICE_FIELDS.get(key, key)
        if name in ("failures", "retries") and isinstance(value, dict):  # keys are job keys, not field names
            value = {k: _keys(v, _SERVICE_FIELDS) for k, v in value.items()}
        else:
            value = _keys(value, _SERVICE_FIELDS)
        new[name] = value
    new["version"] = status.SERVICE_VERSION
    try:
        status.check_service_state(new)
    except (ValueError, KeyError, TypeError):
        return None
    return new


def pending(root: Path) -> bool:
    """Journal present, or `state.json` with version 1 (§8.1)."""
    if (Path(root) / STATE / JOURNAL).exists():
        return True
    return (read_json(Path(root) / STATE / status.FILE) or {}).get("version") == 1


def read_json(path: Path):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


# Planning (§8.2)

FOLDER_KINDS = {"course": 3, "section": 2, "subsection": 1, "activity": 0}


@dataclass
class Node:
    """An entry below data/ on disk, or a path the old state names (virtual)."""
    rel: str
    on_disk: bool = False
    kind: str = "keep"  # keep, fixed, course, section, subsection, activity, news, stem, video, file, dir
    base: str | None = None  # wish name before uniqueness and shortening
    key: tuple = ()  # group order: source ID or source path
    file: bool = False
    source_path: str | None = None
    new_name: str | None = None
    children: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.rel.rsplit("/", 1)[1]


@dataclass
class Plan:
    operations: list
    state: dict
    unchanged: int


def _walk(node):
    yield node
    for child in node.children.values():
        yield from _walk(child)


class _Planner:
    def __init__(self, root: Path, old: dict):
        self.root = root
        self.old = old
        self.state_paths = {}
        for e in old.get("dateien", []):
            self.state_paths[e["lokaler_pfad"]] = e["quellpfad"]
        for part in old.get("teile", {}).values():
            if part.get("ziel"):
                self.state_paths.setdefault(part["ziel"], part.get("quellpfad"))
        for job in old.get("kodierung", {}).values():
            for copy_item in job.get("kopien", []):
                self.state_paths.setdefault(copy_item["ziel"], job.get("quellpfad"))
        self.manifest = manifest_schema.empty()
        self.unchanged = 0
        self.deletes = []
        self.rewrites = []  # (old data path, new name in the same folder)
        self.tree = Node(DATA, on_disk=True)
        self.mapping = {DATA: DATA}
        self.owner_of = {}  # node rel → (manifest kind, key)

    def _node(self, rel: str) -> Node:
        node = self.tree
        parts = rel.split("/")
        for i in range(1, len(parts)):
            node = node.children.setdefault(parts[i], Node("/".join(parts[: i + 1])))
        return node

    def _is_dir(self, node: Node) -> bool:
        return (self.root / node.rel).is_dir() if node.on_disk else bool(node.children)

    def scan(self) -> None:
        for base, dirs, files in os.walk(self.root / DATA):
            for name in [*dirs, *files]:
                path = Path(base) / name
                if name.startswith(".tmp-move-") or path.is_symlink():
                    raise MigrationFailed("migration_plan")
                self._node(path.relative_to(self.root).as_posix()).on_disk = True
        for rel in self.state_paths:
            if manifest_schema.is_path(rel):
                self._node(rel)

    # classification (top-down)

    def classify(self) -> None:
        for semester in self.tree.children.values():
            if not self._is_dir(semester):
                self._keep(semester)
                continue
            semester.kind = "fixed"
            semester.base = "unassigned" if semester.name == "unzugeordnet" else semester.name
            for child in semester.children.values():
                if child.name == "allgemein" and self._is_dir(child):
                    child.kind, child.base = "fixed", "general"
                    for leaf in child.children.values():
                        if leaf.name in ("termine.json", "stundenplan.json") and leaf.on_disk:
                            self.rewrites.append((leaf.rel, "timetable.json" if leaf.name == "stundenplan.json"
                                                  else "events.json"))
                        else:
                            self._keep(leaf)
                elif (m := _COURSE.fullmatch(child.name)) and self._is_dir(child):
                    self._course(semester, child, int(m[2]), m[1])
                else:
                    self._keep(child)

    def _keep(self, node: Node) -> None:
        """Everything unknown stays; only files with a state entry and the folders above them get safe names."""
        if any(n.rel in self.state_paths for n in _walk(node)):
            self._plain(node, owner="video")
        elif node.on_disk:
            self.unchanged += 1

    def _course(self, semester, node, course_id, old_text) -> None:
        info = read_json(self.root / node.rel / "kurs.json") or {}
        old_course = self.old.get("kurse", {}).get(str(course_id), {})
        shortname = info.get("shortname") if isinstance(info.get("shortname"), str) else old_course.get("shortname")
        fullname = info.get("fullname") if isinstance(info.get("fullname"), str) else old_text
        node.kind, node.key = "course", (course_id,)
        node.base = paths.course_name(fullname, shortname or old_text)
        self.manifest["courses"][str(course_id)] = {"semester": semester.base, "shortname": shortname or old_text,
                                                    "fullname": fullname,
                                                    "url": PANDA + f"/course/view.php?id={course_id}"}
        self.owner_of[node.rel] = ("courses", str(course_id))
        for child in node.children.values():
            if child.name in ("kurs.json", "anweisungen.md") and child.on_disk:
                self.deletes.append(child.rel)
            elif child.name == "termine.json" and child.on_disk:
                self.rewrites.append((child.rel, "events.json"))
            elif child.name == "ankuendigungen" and self._is_dir(child):
                child.kind, child.base = "fixed", "announcements"
                self._news(child, course_id)
            elif (m := _SECTION.fullmatch(child.name)) and self._is_dir(child):
                self._section(child, course_id, None, m)
            else:
                self._keep(child)

    def _section(self, node, course_id, parent_id, m) -> None:
        section_id = int(m[3])
        node.kind, node.key = ("section" if parent_id is None else "subsection"), (section_id,)
        node.base = f"{m[1]} {paths.safe_name(m[2])}"
        self.manifest["sections"][str(section_id)] = {"course": course_id, "parent": parent_id,
                                                      "position": int(m[1]), "title": m[2]}
        self.owner_of[node.rel] = ("sections", str(section_id))
        for child in node.children.values():
            if (s := _SECTION.fullmatch(child.name)) and self._is_dir(child):
                self._section(child, course_id, section_id, s)
            elif (a := _ACTIVITY.fullmatch(child.name)) and self._is_dir(child):
                self._activity(child, course_id, section_id, a)
            elif child.name == "anweisungen.md" and child.on_disk:
                self._text(child)
            else:
                self._plain_or_keep(child, owner=m[2])

    def _activity(self, node, course_id, section_id, m) -> None:
        cmid = int(m[3])
        info = read_json(self.root / node.rel / "aktivitaet.json") or {}
        name = info.get("name") if isinstance(info.get("name"), str) else m[2]
        module = info.get("module") if isinstance(info.get("module"), str) and info["module"] else "unknown"
        node.kind, node.key, node.base = "activity", (cmid,), f"{m[1]} {paths.safe_name(name)}"
        entry = {"course": course_id, "section": section_id, "position": int(m[1]), "name": name, "module": module,
                 "url": PANDA + f"/mod/{module}/view.php?id={cmid}"}
        if isinstance(info.get("status"), dict) and all(isinstance(k, str) and isinstance(v, str)
                                                         for k, v in info["status"].items()):
            entry["status"] = info["status"]
        self.manifest["activities"][str(cmid)] = entry
        self.owner_of[node.rel] = ("activities", str(cmid))
        for child in node.children.values():
            if child.name == "aktivitaet.json" and child.on_disk:
                self.deletes.append(child.rel)
            elif child.name == "bewertung.json" and child.on_disk:
                self._grade(course_id, cmid, name, self.root / child.rel)
                self.deletes.append(child.rel)
            elif child.name == "anweisung.md" and child.on_disk:
                self._text(child)
            elif child.name == "eigene_abgabe" and self._is_dir(child):
                child.kind, child.base = "fixed", "my-submission"
                for grandchild in child.children.values():
                    self._plain_or_keep(grandchild, owner=name)
            elif child.name == "video.mp4" and self.state_paths.get(child.rel) == f"vimp/m{cmid}":
                child.kind, child.file, child.source_path = "video", True, f"vimp/m{cmid}"
                child.key, child.base = (child.source_path,), paths.safe_name(name) + ".mp4"
            else:
                self._plain_or_keep(child, owner=name)

    def _news(self, node, course_id) -> None:
        titles = {}
        for child in node.children.values():
            if (m := _NEWS.fullmatch(child.name)) and m[3] and child.on_disk:
                title = "announcement"
                try:
                    lines = (self.root / child.rel).read_text(encoding="utf-8").splitlines()
                    title = next((line[3:].strip() for line in lines if line.startswith("## ")), "") or title
                except (OSError, UnicodeError):
                    pass
                titles[m[2]] = (m[1], title)
                self.manifest["announcements"][m[2]] = {"course": course_id, "date": m[1], "title": title}
                self.owner_of[child.rel] = ("announcements", m[2])
        for child in node.children.values():
            m = _NEWS.fullmatch(child.name)
            if m is None:
                self._keep(child)
                continue
            date, title = titles.get(m[2], (m[1], "announcement"))
            stem = f"{date} {paths.safe_name(title)}"
            child.key, child.base = (int(m[2]),), stem
            if m[3]:
                child.kind, child.file = "news", True
            else:
                child.kind = "stem"
                for grandchild in child.children.values():
                    self._plain_or_keep(grandchild, owner=stem)

    def _text(self, node) -> None:
        try:
            empty = is_empty((self.root / node.rel).read_text(encoding="utf-8"))
        except (OSError, UnicodeError):
            empty = False
        if empty:
            self.deletes.append(node.rel)
        else:
            node.kind, node.base, node.file = "fixed", "instructions.md", True

    def _plain_or_keep(self, node, *, owner) -> None:
        if any(n.rel in self.state_paths for n in _walk(node)):
            self._plain(node, owner=owner)
        elif node.on_disk:
            self.unchanged += 1

    def _plain(self, node, *, owner) -> None:
        source = self.state_paths.get(node.rel)
        youtube = _YOUTUBE.fullmatch(node.name)
        if source and youtube and source == f"youtube/{youtube[1]}":
            node.kind, node.file, node.source_path = "video", True, source
            node.key, node.base = (source,), paths.safe_name(owner) + ".mp4"
        elif self._is_dir(node):
            node.kind, node.key, node.base = "dir", (node.name,), paths.safe_name(node.name)
            for child in node.children.values():
                self._plain_or_keep(child, owner=owner)
        else:
            node.kind, node.file, node.source_path = "file", True, source
            node.key, node.base = (node.name,), paths.safe_name(node.name, file=True)

    def _grade(self, course_id, cmid, name, path) -> None:
        old = read_json(path)
        if not isinstance(old, dict):
            return
        values = {k: legacy_grade_value(v) for k, v in old.items()
                  if k in manifest_schema.GRADE_COLUMNS and isinstance(v, str)}
        values = {k: v for k, v in values.items() if v not in ("", "-")}
        if values.get("grade"):
            self.manifest["grade_items"].setdefault(str(course_id), {})[f"cm-{cmid}"] = {
                "kind": "item", "position": 0, "name": name, "cmid": cmid, "values": values}

    # names (§5.2, §5.3, §5.6), top-down along the new parent paths

    def name(self, node: Node, new_rel: str) -> None:
        children = list(node.children.values())
        kept = {c.name for c in children if c.kind == "keep" and c.on_disk}
        named = [c for c in children if c.kind != "keep"]
        units = paths.units(new_rel.split("/", 1)[1]) if "/" in new_rel else 0
        result = {}
        stems = {}
        for c in named:  # an announcement's file and folder share one stem
            if c.kind in ("news", "stem"):
                stems.setdefault(c.key, c.base)
        stem_names = paths.unique(list(stems.items()), kept)
        for key, stem in stem_names.items():
            stem_names[key] = self._short(stem, paths.folder_budget(units, levels_below=None), False)
        taken = kept | set(stem_names.values()) | {s + ".md" for s in stem_names.values()}
        fixed = {c.rel: c.base for c in named if c.kind == "fixed"}
        others = [c for c in named if c.kind not in ("news", "stem", "fixed")]
        order = lambda c: (0 if c.key and isinstance(c.key[0], int) else 1, str(c.key[0]).zfill(20) if c.key else "",
                           c.name)
        folders = paths.unique([(order(c), c.base) for c in others if not c.file], taken | set(fixed.values()))
        files = paths.unique([(order(c), c.base) for c in others if c.file],
                             taken | set(fixed.values()) | set(folders.values()), file=True)
        for c in named:
            if c.kind == "fixed":
                result[c.rel] = c.base
            elif c.kind in ("news", "stem"):
                result[c.rel] = stem_names[c.key] + (".md" if c.kind == "news" else "")
            else:
                full = (files if c.file else folders)[order(c)]
                if c.kind == "file" and c.source_path and paths.fold(full) != paths.fold(c.base):
                    full = paths.collision(c.base, c.source_path)  # §5.3: files get `~<8 hex>`
                budget = (paths.file_budget(units) if c.file
                          else paths.folder_budget(units, levels_below=FOLDER_KINDS.get(c.kind)))
                result[c.rel] = self._short(full, budget, c.file)
        folded = [paths.fold(n) for n in [*result.values(), *kept]]
        if len(folded) != len(set(folded)):
            raise MigrationFailed("migration_plan")
        for c in children:
            c.new_name = result.get(c.rel, c.name)
            self.mapping[c.rel] = f"{new_rel}/{c.new_name}"
            if c.children:
                self.name(c, self.mapping[c.rel])

    @staticmethod
    def _short(name, budget, file):
        short = paths.shorten(name, budget, file=file)
        if short is None:
            raise MigrationFailed("migration_plan")
        return short

    def new(self, rel: str) -> str:
        """New path of an old path below data/ (longest mapped prefix)."""
        parts = rel.split("/")
        for i in range(len(parts), 0, -1):
            head = "/".join(parts[:i])
            if head in self.mapping:
                return "/".join([self.mapping[head], *parts[i:]])
        return rel

    # plan and check

    def plan(self) -> Plan:
        self.scan()
        self.classify()
        self.name(self.tree, DATA)
        renames = []
        for node in sorted(_walk(self.tree), key=lambda n: (-n.rel.count("/"), n.rel)):
            if node is self.tree or not node.on_disk or node.new_name in (None, node.name):
                continue
            parent = node.rel.rsplit("/", 1)[0]
            renames.append({"kind": "rename", "from": node.rel, "to": f"{parent}/{node.new_name}",
                            "ino": _lstat(self.root / node.rel).st_ino})
        for i, op in enumerate(renames):
            op["tmp"] = op["from"].rsplit("/", 1)[0] + f"/.tmp-move-{i}"
        self._check(renames)
        new_state = self._state()
        operations = [*renames, *self._rewrites(), *self._parts(), {"kind": "state"}]
        operations += [{"kind": "delete", "path": self.new(rel)} for rel in self.deletes]
        operations += [{"kind": "delete", "path": p} for p in self.old_files]
        operations += [{"kind": "delete_dir", "path": f"{STATE}/teile"}, {"kind": "delete_dir", "path": f"{STATE}/termine"}]
        return Plan(operations, new_state, self.unchanged)

    def _check(self, renames) -> None:
        """Vorprüfung (§8.2): sources exist and are no symlinks, targets are free or sources in the same folder,
        every new path of a named entry keeps §5.6. Nothing is changed."""
        sources = {op["from"] for op in renames}
        for op in renames:
            if not os.path.lexists(self.root / op["from"]) or (self.root / op["from"]).is_symlink():
                raise MigrationFailed("migration_plan")
            if os.path.lexists(self.root / op["to"]) and op["to"] not in sources:
                raise MigrationFailed("migration_plan")
        for node in _walk(self.tree):
            if node is self.tree or node.kind == "keep" or not node.on_disk:
                continue
            new = self.mapping[node.rel].split("/", 1)[1]
            limit = paths.FILE_LIMIT if node.file else paths.FOLDER_LIMIT
            if paths.units(new) > limit:
                raise MigrationFailed("migration_plan")

    def _rewrites(self) -> list:
        ops, self.old_files = [], []
        for old_rel, new_name in self.rewrites:
            try:
                payload = events_v2(read_json(self.root / old_rel))
            except (ValueError, TypeError, KeyError):
                self.unchanged += 1  # an invalid old inventory stays as it is
                continue
            source = self.new(old_rel)
            target = source.rsplit("/", 1)[0] + "/" + new_name
            if os.path.lexists(self.root / old_rel.rsplit("/", 1)[0] / new_name):
                raise MigrationFailed("migration_plan")
            ops.append({"kind": "rewrite", "from": source, "to": target, "data": payload})
            self.old_files.append(source)
        folder = self.root / STATE / "termine"
        for path in sorted(folder.iterdir()) if folder.is_dir() else ():
            m = _INVENTORY.fullmatch(path.name)
            if m is None or path.is_symlink() or not path.is_file():
                continue
            new_key = {"kurs": "course", "allgemein": "general", "stundenplan": "timetable"}[m[1]] + "-" + m[2]
            try:
                payload = events_v2(read_json(path))
            except (ValueError, TypeError, KeyError):
                self.unchanged += 1
                continue
            ops.append({"kind": "rewrite", "from": f"{STATE}/termine/{path.name}",
                        "to": f"{STATE}/events/{new_key}.json", "data": payload})
            self.old_files.append(f"{STATE}/termine/{path.name}")
        return ops

    def _parts(self) -> list:
        ops = []
        folder = self.root / STATE / "teile"
        for path in sorted(folder.iterdir()) if folder.is_dir() else ():
            m = _PART.fullmatch(path.name)
            if m and not path.is_symlink() and path.is_file():
                ops.append({"kind": "part", "from": f"{STATE}/teile/{path.name}", "to": f"{STATE}/parts/{m[1]}.part",
                            "ino": _lstat(path).st_ino})
        return ops

    def _state(self) -> dict:
        old = self.old
        files = []
        for e in old.get("dateien", []):
            new = _keys(e, _FILE_FIELDS)
            new["local_path"] = self.new(new["local_path"])
            files.append(new)
        parts = {}
        for key, p in old.get("teile", {}).items():
            new = _keys(p, _PART_FIELDS)
            if new.get("target"):
                new["target"] = self.new(new["target"])
            parts[key] = new
        jobs = {}
        for key, j in old.get("kodierung", {}).items():
            new = _keys(j, _JOB_FIELDS)
            for copy_item in new.get("copies", []):
                copy_item["target"] = self.new(copy_item["target"])
            jobs[key] = new
        courses = {}
        for key, k in old.get("kurse", {}).items():
            entry = {n: v for n, v in k.items() if n not in ("rolle", "pfad")}
            if "rolle" in k:
                entry["role"] = _ROLES.get(k["rolle"], k["rolle"])
            if entry.get("semester") == "unzugeordnet":
                entry["semester"] = "unassigned"
            courses[key] = entry
        m = self.manifest
        for rel, (kind, key) in self.owner_of.items():
            m[kind][key]["path"] = self.mapping[rel]
        self._submissions(m)
        return {"version": status.VERSION, "files": files, "parts": parts, "courses": courses,
                "fetches": {_fetch_key(k): _keys(v, _FETCH_FIELDS) for k, v in old.get("abrufe", {}).items()},
                "health": old.get("health", {}), "deferred": old.get("zurueckgestellt", []),
                "runs": [_keys(r, {"zeit": "time"}) for r in old.get("laeufe", [])], "encoding_jobs": jobs,
                "encoding_reports": _keys(old.get("kodiermeldungen", {}), {"epoche": "epoch", "nr": "number"}),
                "manifest": m}

    def _submissions(self, m) -> None:
        """Existing submission folders are only read into the manifest (D13, D87)."""
        base = self.root / SUBMISSIONS
        for semester in sorted(base.iterdir()) if base.is_dir() else ():
            if semester.is_symlink() or not semester.is_dir():
                continue
            for course in sorted(semester.iterdir()):
                c = _COURSE.fullmatch(course.name)
                if c is None or course.is_symlink() or not course.is_dir():
                    continue
                m["submission_courses"].setdefault(c[2], course.relative_to(self.root).as_posix())
                for activity in sorted(course.iterdir()):
                    a = _SUBMISSION.fullmatch(activity.name)
                    if a and not activity.is_symlink() and activity.is_dir():
                        m["submissions"].setdefault(a[2], {"course": int(c[2]),
                                                           "path": activity.relative_to(self.root).as_posix()})


def plan(root: Path) -> Plan | None:
    """None without migration (§5.5, §8.1); MigrationFailed for another version or an invalid old state."""
    root = Path(root)
    if (root / STATE / JOURNAL).exists():
        journal = read_json(root / STATE / JOURNAL)
        if not isinstance(journal, dict) or journal.get("version") != JOURNAL_VERSION:
            raise MigrationFailed("migration_start")
        return Plan(journal["operations"], journal["state"], 0)
    path = root / STATE / status.FILE
    if not path.exists():
        return None
    old = read_json(path)
    if not isinstance(old, dict) or old.get("version") == status.VERSION:
        return None
    if old.get("version") != 1:
        raise MigrationFailed("migration_start")
    try:
        result = _Planner(root, old).plan()
        _validate(result.state)
    except (KeyError, TypeError, AttributeError, ValueError, PathInvalid) as exc:
        if isinstance(exc, MigrationFailed):
            raise
        raise MigrationFailed("migration_plan") from None
    return result


def _validate(payload: dict) -> None:
    """The new state passes the reader of version 2 (no secret check here: the journal write does it)."""
    s = status.State(files=[status.FileEntry(**e) for e in payload["files"]], parts=payload["parts"],
                     courses=payload["courses"], fetches=payload["fetches"], health=payload["health"],
                     deferred=payload["deferred"], runs=[status.Run(**r) for r in payload["runs"]],
                     encoding_jobs=payload["encoding_jobs"], encoding_reports=payload["encoding_reports"],
                     manifest=payload["manifest"])
    for entry in s.files:
        entry.__post_init__()
    status._check_parts(s.parts)
    status._check_encoding(s.encoding_jobs)
    status._check_reports(s.encoding_reports)
    manifest_schema.check(s.manifest)


# Execution (§8.3)

def _found(root: Path, op: dict) -> str:
    """Where the object with the journal inode lies: `from` phase 1 open, `tmp` phase 2 open, `to` done."""
    for where, state in (("from", PHASE1), ("tmp", PHASE2), ("to", DONE)):
        path = root / op[where]
        try:
            stat = _lstat(path)
        except FileNotFoundError:
            continue
        if stat.st_ino == op["ino"]:
            if stat.st_dev != _lstat(path.parent).st_dev:
                raise MigrationFailed("migration_rename")  # a mount boundary: inodes are not comparable
            return state
    raise MigrationFailed("migration_rename")


def _statuses(root: Path, renames: list) -> dict:
    """Top-down: a rename below an ancestor rename in phase 2 or done is done (§8.3, review M6)."""
    result = {}
    for i, op in sorted(renames, key=lambda e: e[1]["from"].count("/")):
        source = Path(op["from"])
        if any(result[j] in (PHASE2, DONE) and source != Path(other["from"])
               and source.is_relative_to(Path(other["from"])) for j, other in renames if j in result):
            result[i] = DONE
            continue
        try:
            result[i] = _found(root, op)
        except MigrationFailed as exc:
            raise MigrationFailed(exc.step, i) from None
    return result


def _rename(storage, root: Path, source: str, target: str, index: int) -> None:
    _checkpoint(f"before {index} {source}")
    try:
        storage.move(root / source, root / target)
    except (PathInvalid, OSError):
        raise MigrationFailed("migration_rename", index) from None
    _checkpoint(f"after {index} {target}")


def execute(storage, result: Plan) -> None:
    root = storage.root
    operations = result.operations
    renames = [(i, op) for i, op in enumerate(operations) if op["kind"] == "rename"]
    statuses = _statuses(root, renames)
    groups = {}
    for i, op in renames:
        groups.setdefault(op["from"].rsplit("/", 1)[0], []).append((i, op))
    for parent in sorted(groups, key=lambda p: (-p.count("/"), p)):
        group = groups[parent]
        for i, op in group:
            if statuses[i] == PHASE1:
                _rename(storage, root, op["from"], op["tmp"], i)
                statuses[i] = PHASE2
        for i, op in group:
            if statuses[i] == PHASE2:
                _rename(storage, root, op["tmp"], op["to"], i)
                statuses[i] = DONE
    _checkpoint("step 2")
    for i, op in enumerate(operations):
        if op["kind"] == "rewrite":
            try:  # done when the target is a valid version 2
                events_model.from_json(read_json(root / op["to"]))
            except (ValueError, TypeError, KeyError):
                _checkpoint(f"before {i} {op['to']}")
                storage.write_json(root / op["to"], op["data"])
                _checkpoint(f"after {i} {op['to']}")
        elif op["kind"] == "part":
            try:
                state = _found(root, {**op, "tmp": op["from"]})
            except MigrationFailed:
                raise MigrationFailed("migration_parts", i) from None
            if state == PHASE1:
                _rename(storage, root, op["from"], op["to"], i)
    _checkpoint("step 3")
    _write_state(storage, result.state)
    _checkpoint("step 4")
    for i, op in enumerate(operations):
        if op["kind"] == "delete" and os.path.lexists(root / op["path"]):
            _checkpoint(f"before {i} {op['path']}")
            if op["path"].startswith(DATA + "/"):
                storage.delete(root / op["path"])
            else:
                storage.delete_state(root / op["path"])
            _checkpoint(f"after {i} {op['path']}")
        elif op["kind"] == "delete_dir" and (root / op["path"]).is_dir() and not any((root / op["path"]).iterdir()):
            storage.delete_state(root / op["path"])
    _checkpoint("step 5")


def _write_state(storage, payload: dict) -> None:
    storage.write_json(storage.root / STATE / status.FILE, payload)


def write_journal(storage, result: Plan) -> None:
    storage.write_json(storage.root / STATE / JOURNAL, {"version": JOURNAL_VERSION, "operations": result.operations,
                                                         "state": result.state})


def delete_journal(storage) -> None:
    storage.delete_state(storage.root / STATE / JOURNAL)


def run(root: Path, register, log, *, dry_run: bool) -> int | None:
    """Migration before credentials and requests (§8.1). Returns the exit code to stop with, or None."""
    root = Path(root)
    path = root / STATE / status.FILE
    journal = (root / STATE / JOURNAL).exists()
    old = read_json(path) if path.exists() else None
    version = old.get("version") if isinstance(old, dict) else None
    if not journal and (not isinstance(old, dict) or version == status.VERSION):
        return None  # version 2, no state (§5.5) or an unreadable one: the run reports its normal state error
    old_lock = None
    try:
        log.event(step="migration_start")
        if not dry_run and (root / STATE / OLD_LOCK).exists():
            try:  # an old encoding service could be in the middle of a takeover (review L2)
                old_lock = lock.take(root, OLD_LOCK)
            except lock.Blocked:
                log.event(level="error", error=ErrorCode.STORAGE_BLOCKED, step="migration_start")
                return 4
        try:
            result = plan(root)
        except MigrationFailed as exc:
            log.event(level="error", error=ErrorCode.MIGRATION_FAILED, step=exc.step, count=exc.index)
            return 4
        if result is None:
            return None
        log.event(step="migration_plan", metric="migration_operations", value=len(result.operations),
                  count=result.unchanged)
        if dry_run:
            log.event(level="error", error=ErrorCode.MIGRATION_PENDING, step="migration_plan")
            return 4
        storage = Storage(root, register, log)
        try:
            if not journal:
                write_journal(storage, result)
                _checkpoint("journal")
            execute(storage, result)
            if old_lock is not None:
                storage.delete_state(root / STATE / OLD_LOCK)
            delete_journal(storage)
        except MigrationFailed as exc:
            log.event(level="error", error=ErrorCode.MIGRATION_FAILED, step=exc.step, count=exc.index)
            return 4
        log.event(step="migration_end", metric="migration_operations", value=len(result.operations))
        return None
    finally:
        if old_lock is not None:
            old_lock.release()
