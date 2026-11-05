"""Course output only after complete reading (plan readability §4–§7).

Names without source IDs; the manifest in state.json is the identity. Folders follow renamed or moved
elements through renames that never replace (§5.4); unchanged bytes are not rewritten.
"""

import hashlib
import os
import re
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import quote, urlsplit

from upb_sync_core.storage import manifest as manifest_schema
from upb_sync_core.storage import migration
from upb_sync_core.storage import state as status
from upb_sync_core.storage import paths
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput, SourceChanged
from upb_sync_core.media.download import sha256 as file_sha256
from upb_sync_core.output.links import replace_links
from upb_sync_core.output import views
from upb_sync_core.output.markdown import markdown
from upb_sync.media.job import Kind, MediaLink
from upb_sync.sources.panda.activities import MY_SUBMISSION, media_links
from upb_sync.sources.panda.reviews import render_review
from upb_sync.sources.panda.session import PANDA

ANNOUNCEMENTS = "announcements"
INSTRUCTIONS = "instructions.md"
FEEDBACK = "feedback.md"
GRADES = "grades.md"
ONLINE_TEXT = "online-text.md"
PAGE_DESCRIPTIONS = frozenset({"assign", "page", "url", "vimp"})  # else the course page text (§6.2)
# Reserved names (§5.3): taken in their parent folder before any element gets a name.
SEMESTER_RESERVED = frozenset({"general"})
COURSE_RESERVED = frozenset({ANNOUNCEMENTS, INSTRUCTIONS, "events.json", "events.md", "grades.md"})
MOVE_PREFIX = ".tmp-move-"
_FOLDER_KINDS = ("courses", "sections", "activities")
_LEVELS = {"courses": 3, "sections": 2, "subsections": 1, "activities": 0}


@dataclass(frozen=True)
class CoursePaths:
    course: Path
    sections: dict[int, Path]
    activities: dict[int, Path]


def _rel(root, path) -> str:
    return Path(path).relative_to(root).as_posix()


def _units(root, path) -> int:
    """Length of a path below data/ or submissions/, in UTF-16 units (§5.6)."""
    rel = Path(path).relative_to(root).parts[1:]
    return paths.units("/".join(rel))


def _held(manifest, root, parent, members) -> set[str]:
    """Names in `parent` that manifest entries hold which are not named in this computation (§5.3)."""
    parent = _rel(root, parent)
    names = set()
    for kind in _FOLDER_KINDS:
        for key, entry in manifest[kind].items():
            head, _, name = entry["path"].rpartition("/")
            if head == parent and (kind, int(key)) not in members:
                names.add(name)
    return names


def _name(root, parent, entries, occupied, *, levels_below, file=False) -> dict:
    """Unique full names (§5.3), then shortened to the budget of the parent (§5.6)."""
    names = paths.unique(entries, occupied, file=file)
    parent_units = _units(root, parent)
    result = {}
    for key, name in names.items():
        level = levels_below[key] if isinstance(levels_below, dict) else levels_below
        budget = paths.file_budget(parent_units) if file else paths.folder_budget(parent_units, levels_below=level)
        short = paths.shorten(name, budget, file=file)
        if short is None:
            raise PathInvalid
        result[key] = short
    folded = [paths.fold(n) for n in result.values()]
    if len(set(folded)) != len(folded) or set(folded) & {paths.fold(n) for n in occupied}:
        raise PathInvalid  # hash collision after shortening
    return result


def course_dirs(storage, manifest, courses) -> dict[int, Path]:
    """Course folders of all courses of a run, per semester (§5.2.1, D93): the counter follows the course ID."""
    root = storage.root
    groups = {}
    for course, semester in courses:
        groups.setdefault(paths.safe_name(semester), []).append(course)
    result = {}
    for semester, group in groups.items():
        parent = root / "data" / semester
        members = {("courses", c.id) for c in group}
        occupied = SEMESTER_RESERVED | _held(manifest, root, parent, members)
        names = _name(root, parent, [(c.id, paths.course_name(c.fullname, c.shortname)) for c in group], occupied,
                      levels_below=_LEVELS["courses"])
        result.update({c.id: parent / names[c.id] for c in group})
    return result


def paths_for(storage, course, semester, structure, manifest, course_dir=None) -> CoursePaths:
    """Wish paths of course, sections and activities (§5.2–§5.6); parents before children."""
    root = storage.root
    course_dir = course_dir or course_dirs(storage, manifest, [(course, semester)])[course.id]
    members = {("courses", course.id)} | {("sections", t.id) for t in structure.topics} | {
        ("activities", a.id) for a in structure.activities if a.module != "label"}
    children = {}
    for t in structure.topics:
        kind = "sections" if t.parents is None else "subsections"
        children.setdefault(t.parents, []).append((kind, t.id, f"{paths.nn(t.position)} {paths.safe_name(t.title)}"))
    for a in structure.activities:
        if a.module != "label":
            children.setdefault(a.topic, []).append(("activities", a.id, f"{paths.nn(a.position)} {paths.safe_name(a.name)}"))
    folders = {None: course_dir}
    sections, activities = {}, {}
    for key in [None, *(t.id for t in structure.topics)]:
        parent = folders[key]
        items = children.get(key, [])
        if not items:
            continue
        occupied = (COURSE_RESERVED if key is None else frozenset()) | _held(manifest, root, parent, members)
        names = _name(root, parent, [((i, kind), base) for kind, i, base in items], occupied,
                      levels_below={(i, kind): _LEVELS[kind] for kind, i, _ in items})
        for (i, kind), name in names.items():
            if kind == "activities":
                activities[i] = parent / name
            else:
                sections[i] = folders[i] = parent / name
    return CoursePaths(course_dir, sections, activities)


# §5.4 finding and renaming

def _carry(u, state, old, new):
    if not u.dry_run:
        manifest_schema.carry(state, _rel(u.storage.root, old), _rel(u.storage.root, new))


def _holder(manifest, rel):
    for kind in ("courses", "sections", "activities", "announcements"):
        for key, entry in manifest[kind].items():
            if entry["path"] == rel:
                return kind, key
    return None


def _move(u, state, moves, departing=None, journal=None):
    """`moves`: (current path or None, wish, temporary name in the wish folder). Two phases through the
    temporary names; a wish held by something outside this group raises PathInvalid before any rename.

    `departing`: path → own temporary name of an element of this run that leaves this folder for a later one.
    It moves there first, so its old path is free (review N2); its own group takes it from there."""
    storage = u.storage
    current = {c for c, wish, _ in moves if c is not None and c != wish}
    away = {}
    for c, wish, _ in moves:
        if c != wish and os.path.lexists(wish) and wish not in current:
            if wish not in (departing or {}):
                raise PathInvalid
            away[wish] = departing[wish]
    if journal is not None and (away or any(c is not None and c != wish for c, wish, _ in moves)):
        journal.ensure()
    for path, tmp in away.items():
        storage.move(path, tmp)
        _carry(u, state, path, tmp)
    for c, wish, tmp in moves:
        if c is not None and c != wish and c != tmp:
            storage.move(c, tmp)
            _carry(u, state, c, tmp)
    for c, wish, tmp in moves:
        if c is None:
            if not os.path.lexists(wish):
                storage.create_folder(wish)
        elif c != wish:
            storage.move(tmp, wish)
            _carry(u, state, tmp, wish)


_LETTERS = {"courses": "c", "sections": "s", "activities": "m"}


def _current(u, state, kind, key, wish, letter, wishes):
    """§5.4 step 2, as (current path, stale manifest path to carry or None).

    Order: the element's own leftover temporary name, in its wish folder or beside its manifest path (it is in
    transit, whatever its manifest path holds now); the manifest path; the wish path if nobody holds it or its
    holder is itself in transit (adoption). A path found away from a manifest path that no longer holds the
    element means a hard kill lost the state save after a rename: the old paths below must follow (F7, N1, N3).
    """
    root = u.storage.root
    entry = state.manifest[kind].get(str(key))
    old = root / entry["path"] if entry is not None else None
    name = f"{MOVE_PREFIX}{letter}{key}"
    for tmp in (wish.parent / name, *((old.parent / name,) if old is not None else ())):
        if tmp.is_dir() and not tmp.is_symlink():
            return tmp, (old if old != tmp else None)
    me = (kind, str(key))
    if old is not None and old.is_dir() and not old.is_symlink() and not _in_transit(state, root, old, me, wishes):
        return old, None
    if wish.is_dir() and not wish.is_symlink():
        holder = _holder(state.manifest, _rel(root, wish))
        if holder in (None, me) or _in_transit(state, root, wish, None, wishes):
            return wish, (old if old is not None and old != wish else None)
    return None, None


def _in_transit(state, root, path, me, wishes) -> bool:
    """`path` is the manifest path of another element that lies under its own temporary name, beside `path` or in
    its wish folder: what `path` holds now is not that element (an interrupted swap or pre-move)."""
    holder = _holder(state.manifest, _rel(root, path))
    if holder is None or holder == me or holder[0] not in _LETTERS:
        return False
    name = f"{MOVE_PREFIX}{_LETTERS[holder[0]]}{holder[1]}"
    folders = {path.parent}
    if holder in wishes:
        folders.add(wishes[holder].parent)
    return any((f / name).is_dir() and not (f / name).is_symlink() for f in folders)


def _departing(u, state, items, parent) -> dict:
    """Manifest paths in `parent` of elements of this run whose wish lies in another folder: path → own temporary
    name, in the wish folder if it already exists, else beside the old path (review N2, N3); `_current` finds
    it in both places."""
    root = u.storage.root
    result = {}
    for letter, kind, key, wish in items:
        entry = state.manifest[kind].get(str(key))
        if entry is None:
            continue
        path = root / entry["path"]
        if path.parent == parent and wish.parent != parent and path.is_dir() and not path.is_symlink():
            folder = wish.parent if wish.parent.is_dir() and not wish.parent.is_symlink() else parent
            result[path] = folder / f"{MOVE_PREFIX}{letter}{key}"
    return result


PLACEMENT = status.PLACEMENT_FILE  # below state/: inodes of a course's folders while its placement renames


class _Journal:
    """Written before the first rename of a course's placement, removed after the state save that records it
    (review N5). A hard kill in between leaves it; `recover_placement` then finds every folder by its inode."""

    def __init__(self, u, state, course_id):
        self.u, self.state, self.course_id, self.written = u, state, course_id, False

    def ensure(self) -> None:
        if self.written or self.u.dry_run:
            return
        root = self.u.storage.root
        entries = []
        for kind in ("courses", "sections", "activities", "announcements"):
            for key, entry in self.state.manifest[kind].items():
                if (int(key) if kind == "courses" else entry["course"]) != self.course_id:
                    continue
                paths = [entry["path"]]
                if kind == "announcements":
                    paths.append(entry["path"].removesuffix(".md"))  # the attachment folder of the same stem
                for rel in paths:
                    path = root / rel
                    if os.path.lexists(path) and not path.is_symlink():
                        entries.append({"kind": kind, "key": key, "path": rel, "ino": os.lstat(path).st_ino})
        self.u.storage.write_json(root / "state" / PLACEMENT, {"version": 1, "course": self.course_id,
                                                                "entries": entries})
        self.written = True

    def done(self) -> None:
        if self.written:
            self.u.storage.delete_state(self.u.storage.root / "state" / PLACEMENT)
            self.written = False


def recover_placement(storage, state) -> None:
    """After a hard kill during a placement: every recorded folder is found by its inode and the stale state paths
    follow it, in two passes (no swap or cycle carries one element into another). Only while state.json is
    still the one from before the placement (every recorded manifest path unchanged); a later save already holds
    the moves. Then the journal goes."""
    root = storage.root
    path = root / "state" / PLACEMENT
    if storage.dry_run or not path.exists():
        return
    journal = migration.read_json(path)
    entries = journal.get("entries", []) if isinstance(journal, dict) else []
    m = state.manifest
    if entries and all(isinstance(e, dict) and e.get("path") in (m.get(e.get("kind"), {}).get(e.get("key"), {}).get("path"),
                                                                 m.get(e.get("kind"), {}).get(e.get("key"), {}).get(
                                                                     "path", "").removesuffix(".md"))
                       for e in entries):
        found = {}
        for base, dirs, files in os.walk(root / "data"):
            for name in [*dirs, *files]:
                full = Path(base) / name
                found.setdefault(os.lstat(full).st_ino, full)
        pairs = [(e["path"], _rel(root, found[e["ino"]])) for e in sorted(entries, key=lambda e: e["path"].count("/"))
                 if e["ino"] in found and _rel(root, found[e["ino"]]) != e["path"]]
        done = []
        for i, (old, new) in enumerate(pairs):
            current = old
            for before, after in done:  # an earlier pass-one carry may have moved this path already
                if current == before or current.startswith(before + "/"):
                    current = after + current[len(before):]
            placeholder = f"{old.rsplit('/', 1)[0]}/{MOVE_PREFIX}recovery-{i}"
            manifest_schema.carry(state, current, placeholder)
            done.append((current, placeholder))
        for (old, new), (_, placeholder) in zip(pairs, done):
            manifest_schema.carry(state, placeholder, new)
    status.save(storage, state)
    storage.delete_state(path)


def place(u, state, course, destinations, journal=None) -> None:
    """Create or move course, section and activity folders top-down, carrying every path below."""
    items = [("c", "courses", course.id, destinations.course)]
    items += [("s", "sections", i, p) for i, p in destinations.sections.items()]
    items += [("m", "activities", i, p) for i, p in destinations.activities.items()]
    wishes = {(kind, str(key)): wish for _, kind, key, wish in items}
    for depth in sorted({len(p.parts) for *_, p in items}):
        for parent in sorted({p.parent for *_, p in items if len(p.parts) == depth}):
            group = [(letter, kind, key, p) for letter, kind, key, p in items if len(p.parts) == depth and p.parent == parent]
            found = [(_current(u, state, kind, key, p, letter, wishes), p, p.parent / f"{MOVE_PREFIX}{letter}{key}")
                     for letter, kind, key, p in group]
            # Recovered paths follow in two passes, so that a swap does not carry one element into the other.
            stale = [(old, current) for (current, old), _, _ in found if old is not None and old != current]
            for i, (old, current) in enumerate(stale):
                _carry(u, state, old, old.parent / f"{MOVE_PREFIX}recovered-{i}")
            for i, (old, current) in enumerate(stale):
                _carry(u, state, old.parent / f"{MOVE_PREFIX}recovered-{i}", current)
            _move(u, state, [(current, wish, tmp) for (current, _), wish, tmp in found],
                  _departing(u, state, items, parent), journal)


# Announcements (§5.2): stem `<date> <title>`, file `<stem>.md` and attachment folder `<stem>/`

def announcement_stems(u, state, course_dir, announcements) -> dict[int, Path]:
    root = u.storage.root
    parent = course_dir / ANNOUNCEMENTS
    ids = {a.id for a in announcements}
    occupied = set()
    for key, entry in state.manifest["announcements"].items():
        head, _, name = entry["path"].rpartition("/")
        if head == _rel(root, parent) and int(key) not in ids:
            occupied.add(name.removesuffix(".md"))
            occupied.add(name)
    names = _name(root, parent, [(a.id, f"{a.date} {paths.safe_name(a.title)}") for a in announcements], occupied,
                  levels_below=None)
    return {i: parent / n for i, n in names.items()}


def _place_announcements(u, state, stems, journal=None) -> None:
    root = u.storage.root
    moves = []
    for key, stem in stems.items():
        entry = state.manifest["announcements"].get(str(key))
        old = root / entry["path"] if entry else None
        md = stem.with_name(stem.name + ".md")
        if old is not None and old != md:
            if old.is_file() and not old.is_symlink():
                moves.append((old, md, md.with_name(f"{MOVE_PREFIX}d{key}.md")))
            folder = old.with_name(old.name.removesuffix(".md"))
            if folder.is_dir() and not folder.is_symlink():
                moves.append((folder, stem, stem.with_name(f"{MOVE_PREFIX}d{key}")))
    if moves:
        _move(u, state, moves, journal=journal)


# Submission folders (§7, D13, D87): only `mkdir`; existing folders keep their names

def _submissions(u, state, course, semester, structure) -> None:
    storage, root = u.storage, u.storage.root
    m = state.manifest
    for a in sorted((a for a in structure.activities if a.module == "assign"), key=lambda a: a.id):
        entry = m["submissions"].get(str(a.id))
        if entry is not None:
            if not (root / entry["path"]).is_dir():
                storage.submission_dir(root / entry["path"])
            continue
        course_rel = m["submission_courses"].get(str(course.id))
        if course_rel is None:
            sem_dir = root / "submissions" / paths.safe_name(semester)
            held = {p.rpartition("/")[2] for p in m["submission_courses"].values()
                    if p.rpartition("/")[0] == _rel(root, sem_dir)}
            name = _name(root, sem_dir, [(course.id, paths.course_name(course.fullname, course.shortname))],
                         held | _non_folders(sem_dir), levels_below=None)[course.id]
            course_rel = _rel(root, sem_dir / name)
            m["submission_courses"][str(course.id)] = course_rel
        course_dir = root / course_rel
        held = {e["path"].rpartition("/")[2] for e in m["submissions"].values()
                if e["path"].rpartition("/")[0] == course_rel}
        name = _name(root, course_dir, [(a.id, paths.safe_name(a.name))], held | _non_folders(course_dir),
                     levels_below=None)[a.id]
        storage.submission_dir(course_dir / name)
        m["submissions"][str(a.id)] = {"course": course.id, "path": _rel(root, course_dir / name)}


# Plugin areas of the own submission (plan quiz-submissions §5.1, D144); other files in my-submission/ are not own
_OWN_COMPONENTS = frozenset({"assignsubmission_file", "assignsubmission_onlinetext"})


def _own_source(source_path: str) -> bool:
    """`/pluginfile.php/<context>/<component>/…` of a submission plugin."""
    parts = source_path.split("/")
    return len(parts) > 4 and parts[1] == "pluginfile.php" and parts[3] in _OWN_COMPONENTS


def drop_not_own_files(u, state, course_id, read) -> None:
    """D151 (code review rounds 1 and 2, F2, F10): in `my-submission/` of every assignment whose page this run read
    completely (`read`: cmids), a file that comes from no submission plugin (an attachment saved there before the
    D144 fix) leaves data/ and state/. Runs before the downloads, so that an own file of the same name gets its
    clean name. An encoded file or one that a part or an encoding job names stays."""
    targets = {p.get("target") for p in state.parts.values()} | {
        c["target"] for job in state.encoding_jobs.values() for c in job["copies"]}
    for cmid in sorted(read):
        activity = state.manifest["activities"].get(str(cmid))
        if activity is None or activity["course"] != course_id or activity["module"] != "assign":
            continue
        own = Path(activity["path"]) / MY_SUBMISSION
        drop = [f for f in state.files if Path(f.local_path).parent == own and not _own_source(f.source_path)
                and not f.encoded and f.local_path not in targets]
        if not drop:
            continue
        for f in drop:
            u.storage.delete(u.storage.root / f.local_path)
        if not u.dry_run:
            state.files = [f for f in state.files if f not in drop]
            status.save(u.storage, state)
        u.log.event(level="info", source="panda", step="my_submission_cleanup", count=len(drop), ids=[course_id, cmid])


def copy_submissions(u, state, course_id) -> int:
    """Plan quiz-submissions §5.2 (D145): every confirmed file of a submission plugin directly in `my-submission/` of
    an assignment of the course (SHA-256 from state/) and its `online-text.md` are added to the assignment's folder
    below submissions/, only adding. First the own `.tmp-copy-*` leftovers of an interrupted run go. Returns the
    number of new copies."""
    root = u.storage.root
    added = 0
    for cmid, entry in sorted(state.manifest["submissions"].items(), key=lambda e: int(e[0])):
        activity = state.manifest["activities"].get(cmid)
        if entry["course"] != course_id or activity is None:
            continue
        own = Path(activity["path"]) / MY_SUBMISSION
        entries = [f for f in state.files if Path(f.local_path).parent == own]
        target = root / entry["path"]
        if not target.is_dir() or target.is_symlink():
            continue
        u.storage.remove_copy_leftovers(target)
        sources = sorted((root / f.local_path, f.sha256) for f in entries if _own_source(f.source_path))
        text = root / own / ONLINE_TEXT
        if text.is_file() and not text.is_symlink():
            sources.append((text, file_sha256(text)))
        for source, digest in sources:
            if not source.is_file() or source.is_symlink():
                continue
            try:
                if u.storage.add_submission_copy(target, source.name, source, digest) is not None:
                    added += 1
            except SourceChanged:  # the file in data/ is not the confirmed one: no copy, retried next run
                u.log.event(level="warning", source="panda", step="submission_copy", comparison="source_changed",
                            ids=[course_id, int(cmid)])
    return added


def _non_folders(directory) -> set[str]:
    if not directory.is_dir():
        return set()
    return {p.name for p in directory.iterdir() if p.is_symlink() or not p.is_dir()}


# Grade items (§4): every named P13 row; a value is only replaced by a value other than empty or "-"

def _grade_items(u, state, course, rows) -> None:
    items = state.manifest["grade_items"].setdefault(str(course.id), {})
    for r in rows:
        old = items.pop(r.key, None) or {}
        legacy = items.pop(f"cm-{r.cmid}", None) if r.cmid is not None else None
        values = dict((legacy or {}).get("values", {}))
        values.update(old.get("values", {}))
        values.update({k: replace_links(v, u.register) for k, v in r.values.items() if v not in ("", "-")})
        entry = {"kind": r.kind, "parent": r.parent, "position": r.position, "name": replace_links(r.name, u.register),
                 "values": values}
        if r.type is not None:
            entry["type"] = replace_links(r.type, u.register)
        if r.cmid is not None:
            entry["cmid"] = r.cmid
        feedback = markdown(r.feedback, u.register).strip() if r.feedback else ""
        feedback = feedback or old.get("feedback") or (legacy or {}).get("feedback")
        if feedback:
            entry["feedback"] = feedback
        items[r.key] = entry


@dataclass(frozen=True)
class ActivityText:
    """An activity's `instructions.md`, rendered after the events step with the events of the run (§6.6)."""
    path: Path
    cmid: int
    name: str
    module: str
    url: str
    status: dict | None
    description: str
    keep_description: bool = False  # the activity page was not read in this run (A1 gate): keep the last text


_DESCRIPTION = '\n## Beschreibung\n\n'


def review_numbers(manifest, cmid, ids, read) -> dict[int, int]:
    """Number `k` of `review-<k>.md` (plan quiz-submissions §4.3): kept from the manifest; on the first write the
    position of the ID among the run's attempt IDs of the quiz (ascending, from 1), else the next free number."""
    entries = manifest["reviews"]
    used = {e["number"] for e in entries.values() if e["cmid"] == cmid}
    numbers = {}
    for position, attempt in enumerate(ids, 1):
        entry = entries.get(str(attempt))
        if entry is not None:
            numbers[attempt] = entry["number"]
        elif attempt in read:
            number = position
            while number in used:
                number += 1
            used.add(number)
            numbers[attempt] = number
    return numbers


def write_course(u, course, semester, structure, destinations, course_page, pages, grades, announcements, state):
    """Writes the course after complete reading; returns the media links and the activity texts.

    `grades`: the P13 rows of the course (GradeRow). Quiz reviews: `review_drafts` before, `write_reviews` after the
    downloads (plan user-decisions §5.2).
    """
    root = u.storage.root
    drafts = []
    links = []
    texts = []

    def md(html):
        return markdown(html, u.register)

    sections = []
    for a in structure.topics:
        element = course_page.select_one(f'li.section[data-id="{a.id}"], li.section[data-sectionid="{a.id}"]')
        summary = element.select_one('.summarytext, .summary') if element else None
        links.extend(media_links(str(summary or ''), u, rule='P4', course=course.id,
                                dir=destinations.sections[a.id], owner=a.title))
        parts = [md(str(summary or ''))]
        for cm in structure.activities:
            node = course_page.select_one(f'#module-{cm.id} .activity-altcontent') if cm.topic == a.id else None
            if node:
                label = cm.module == 'label'
                if label:
                    parts.append(md(str(node)))
                dir = destinations.sections[a.id] if label else destinations.activities[cm.id]
                links.extend(media_links(str(node), u, rule='P4', course=course.id, dir=dir, cmid=cm.id,
                                         owner=a.title if label else cm.name))
        sections.append((0 if a.parents is None else 1, a.title, parts))
    url = PANDA+f'/course/view.php?id={course.id}'
    drafts.append((destinations.course/INSTRUCTIONS,
                   views.course_instructions(replace_links(course.fullname, u.register), url, sections)))
    by_cmid = {r.cmid: r for r in grades if r.cmid is not None}
    for a in structure.activities:
        if a.module == 'label':
            continue
        dir = destinations.activities[a.id]
        page = pages.get(a.id)
        if page is not None:
            links.extend(page.links)
        description = ''
        if a.module in PAGE_DESCRIPTIONS and page is not None and page.html:
            description = md(views.clean_description(page.html, a.name))
        node = course_page.select_one(f'#module-{a.id} .activity-altcontent')
        course_text = md(views.clean_description(str(node), a.name)) if node else ''
        if views.is_empty(description):
            description = course_text
        elif not views.is_empty(course_text) and _plain(course_text) not in _plain(description):
            description = description.strip() + '\n\n' + course_text  # no detail is lost (review R3)
        texts.append(ActivityText(dir/INSTRUCTIONS, a.id, replace_links(a.name, u.register), a.module,
                                  PANDA+f'/mod/{a.module}/view.php?id={a.id}',
                                  _status(u, state, a.id, page), description,
                                  a.module in PAGE_DESCRIPTIONS and page is None))
        if page is not None and page.online_text is not None:  # plan quiz-submissions §5.1; never removed (D40)
            text = views.online_text_md(replace_links(a.name, u.register), md(page.online_text))
            if text is not None:
                drafts.append((dir/MY_SUBMISSION/ONLINE_TEXT, text))
        grade = by_cmid.get(a.id)
        if grade and md(grade.feedback).strip():
            drafts.append((dir/FEEDBACK, md(grade.feedback)))
    stems = announcement_stems(u, state, destinations.course, announcements)
    for a in announcements:
        stem = stems[a.id]
        drafts.append((stem.with_name(stem.name + '.md'), md(a.html)))
        links.extend(replace(link, dir=stem, owner=stem.name) for link in a.links)
    entries = _entries(u, state, course, semester, structure, destinations, pages, stems, announcements)
    _grade_items(u, state, course, grades)
    drafts.append((destinations.course/GRADES, _grades_text(state, course, grades, entries)))
    # Check all text outputs, paths and manifest values before the first folder move, also in dry-run.
    for path, content in [*drafts, *((t.path, t.description) for t in texts)]:
        u.storage._parts(path, ('data',))
        if u.register.contains(str(path)) or (content is not None and u.register.contains(content.encode())):
            raise SecretInOutput
    if u.register.contains_structure([entries, state.manifest['grade_items'].get(str(course.id), {})]) or any(
            u.register.contains(str(p)) for p in _all_paths(destinations)):
        raise SecretInOutput
    journal = _Journal(u, state, course.id)
    try:
        place(u, state, course, destinations, journal)
        _place_announcements(u, state, stems, journal)
    finally:
        if not u.dry_run:
            status.save(u.storage, state)  # renames already done stay recorded
            journal.done()
    for kind, values in entries.items():
        for key, entry in values.items():
            state.manifest[kind][key] = entry
    for path, content in drafts:
        put(u.storage, path, content)
    for dir in destinations.sections.values():
        put(u.storage, dir/INSTRUCTIONS, None)  # sections get no file of their own (§6.3)
    _submissions(u, state, course, semester, structure)
    return tuple(links), tuple(texts)


# Quiz reviews and their files (plan quiz-submissions §4, user-decisions §5, D155, D156)

@dataclass(frozen=True)
class ReviewDraft:
    """A review read in this run: `review-<k>.md` at `path` with its files in `review-<k>/`."""
    course: int
    cmid: int
    attempt: int
    number: int
    path: Path
    name: str
    review: object
    fields: dict  # phase, finished, close, grade (D155)

    @property
    def folder(self) -> Path:
        return self.path.with_suffix("")


def review_drafts(u, state, course, structure, destinations, reviews):
    """Numbers, paths and media links of the reviews read in this run; every text, path and value is checked for
    secrets before the first folder move (as in `write_course`). Returns (drafts, links)."""
    names = {a.id: a.name for a in structure.activities}
    drafts, links = [], []
    for cmid, found in (reviews or {}).items():
        if found is None:
            continue
        numbers = review_numbers(state.manifest, cmid, found.ids, found.reviews)
        for attempt, review in found.reviews.items():
            path = destinations.activities[cmid] / f"review-{numbers[attempt]}.md"
            draft = ReviewDraft(course.id, cmid, attempt, numbers[attempt], path, names[cmid], review,
                                found.loaded.get(attempt, {}))
            u.storage._parts(path, ("data",))
            text = render_review(review, draft.name, cmid, draft.number, u.register)
            if u.register.contains(str(path)) or u.register.contains(text.encode()) \
                    or u.register.contains_structure(draft.fields):
                raise SecretInOutput
            drafts.append(draft)
            links.extend(MediaLink(Kind.FILE, url, course.id, draft.folder, cmid, None, attempt) for url in review.files)
    return drafts, tuple(links)


def _review_file(state, root, draft, url):
    """The state entry of a review file in `review-<k>/`, by its source path."""
    source_path = urlsplit(url).path
    folder = _rel(root, draft.folder)
    return next((f for f in state.files if f.source_path == source_path and f.local_path.rpartition("/")[0] == folder),
                None)


def write_reviews(u, drafts, confirmed) -> None:
    """After the downloads of the course: `review-<k>.md` with relative links to the files confirmed or intact in
    this run (`confirmed`: paths), else canonical links; then the manifest entry. Files with a state entry that the
    new review no longer names go, only when every named file is confirmed (§5.3, guarantee 5): the file first
    (`delete_file`, regular files only), then its state entry.

    The entry gets the SHA-256 of the written file only after that cleanup: until then (a failed download, an error or
    a kill in between) it counts as changed, so the next run loads the review again and finishes the work (D155)."""
    if not drafts:
        return
    root = u.storage.root
    state = status.load(u.storage)
    for draft in drafts:
        local, named, complete = {}, set(), True
        for url in draft.review.files:
            entry = _review_file(state, root, draft, url)
            if entry is not None and root / entry.local_path in confirmed:
                named.add(entry.local_path)
                local[PANDA + urlsplit(url).path] = quote(f"{draft.folder.name}/{entry.local_path.rpartition('/')[2]}")
            else:
                complete = False
        text = render_review(draft.review, draft.name, draft.cmid, draft.number, u.register, local)
        put(u.storage, draft.path, text)
        entry = {"course": draft.course, "cmid": draft.cmid, "number": draft.number, "path": _rel(root, draft.path),
                 **draft.fields}
        state.manifest["reviews"][str(draft.attempt)] = entry
        status.save(u.storage, state)
        if complete:
            _drop_review_files(u, state, draft, named)
            entry["sha256"] = hashlib.sha256(text.encode()).hexdigest()
            status.save(u.storage, state)


def _drop_review_files(u, state, draft, named) -> None:
    root = u.storage.root
    folder = _rel(root, draft.folder)
    for f in [f for f in state.files if f.local_path.rpartition("/")[0] == folder and f.local_path not in named]:
        if not u.storage.delete_file(root / f.local_path):
            u.log.event(level="warning", source="panda", step="review_files", comparison="not_regular",
                        ids=[draft.cmid, draft.attempt])
        if not u.dry_run:
            state.files = [e for e in state.files if e is not f]
            status.save(u.storage, state)
    u.storage.remove_empty_folder(draft.folder)


def _plain(markdown_text: str) -> str:
    """Text for the comparison of D146: without Markdown formatting, case and whitespace differences (F6)."""
    text = re.sub(r"\]\([^)]*\)", "]", markdown_text)
    text = re.sub(r"[*_`#>\[\]|-]", " ", text)
    return " ".join(text.casefold().split())


def put(storage, path, content) -> None:
    storage.put(path, None if content is None else content.encode())


def _grades_text(state, course, rows, entries):
    items = state.manifest['grade_items'].get(str(course.id), {})
    # A cell P13 shows as "-" reads "–" while no value is stored; "-" itself is never stored (§6.5, RD20).
    shown = [(r.key, {**items[r.key], 'values': {**{k: '-' for k, v in r.values.items() if v == '-'},
                                                **items[r.key]['values']}}) for r in rows if r.key in items]
    keys = {k for k, _ in shown}
    hidden = views.sort_hidden([(k, v) for k, v in items.items() if k not in keys])
    activities = {**state.manifest['activities'], **entries['activities']}
    links = {int(k): a['url'] for k, a in activities.items() if a['course'] == course.id}
    return views.grades_md(entries['courses'][str(course.id)]['fullname'], shown, hidden, links)


def write_activity_texts(u, state, texts, events) -> None:
    """Activity `instructions.md` with the deadlines of the course's events (§6.2, §6.6)."""
    items = {}
    for course_items in state.manifest['grade_items'].values():
        for key, item in course_items.items():
            if item.get('cmid') is not None and (key.startswith('item-') or item['cmid'] not in items):
                items[item['cmid']] = item
    for t in texts:
        description = t.description
        if t.keep_description and t.path.is_file() and not t.path.is_symlink():
            old = t.path.read_text(encoding='utf-8')
            if _DESCRIPTION in old:
                description = old.split(_DESCRIPTION, 1)[1]
        content = views.activity_instructions(t.name, t.module, t.url, [e for e in events if e.activity == t.cmid],
                                              items.get(t.cmid), t.status, description)
        put(u.storage, t.path, content)


def _all_paths(destinations):
    return [destinations.course, *destinations.sections.values(), *destinations.activities.values()]


def _status(u, state, cmid, page):
    """Submission status of the page; the stored one while the page is not read (A1 gate)."""
    if page is not None and page.status is not None:
        return {replace_links(k, u.register): replace_links(v, u.register) for k, v in page.status.items()}
    if page is None:
        return state.manifest["activities"].get(str(cmid), {}).get("status")
    return None


def _entries(u, state, course, semester, structure, destinations, pages, stems, announcements) -> dict:
    root = u.storage.root
    clean = lambda v: replace_links(v, u.register)
    entries = {"courses": {str(course.id): {
        "path": _rel(root, destinations.course), "semester": semester, "shortname": clean(course.shortname),
        "fullname": clean(course.fullname), "url": PANDA+f'/course/view.php?id={course.id}'}},
        "sections": {}, "activities": {}, "announcements": {}}
    for t in structure.topics:
        entries["sections"][str(t.id)] = {"course": course.id, "parent": t.parents, "position": t.position,
                                          "title": clean(t.title), "path": _rel(root, destinations.sections[t.id])}
    for a in structure.activities:
        if a.module == 'label':
            continue
        entry = {"course": course.id, "section": a.topic, "position": a.position, "name": clean(a.name),
                 "module": a.module, "url": PANDA+f'/mod/{a.module}/view.php?id={a.id}',
                 "path": _rel(root, destinations.activities[a.id])}
        status = _status(u, state, a.id, pages.get(a.id))
        if status is not None:
            entry["status"] = status
        entries["activities"][str(a.id)] = entry
    for a in announcements:
        stem = stems[a.id]
        entries["announcements"][str(a.id)] = {"course": course.id, "date": a.date, "title": clean(a.title),
                                               "path": _rel(root, stem.with_name(stem.name + '.md'))}
    return entries
