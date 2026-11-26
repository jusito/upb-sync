"""Course output only after complete reading (plan readability §4–§7).

Names without source IDs; the manifest in state.json is the identity. Folders follow renamed or moved
elements through renames that never replace (§5.4); unchanged bytes are not rewritten.
"""

import hashlib
import os
import re
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

from bs4 import BeautifulSoup

from upb_sync_core.storage import manifest as manifest_schema
from upb_sync_core.storage import migration
from upb_sync_core.storage import state as status
from upb_sync_core.storage import paths
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput
from upb_sync_core.output.links import replace_links
from upb_sync_core.output import views
from upb_sync_core.output.markdown import markdown
from upb_sync.media.folders import RESERVED_NAMES, raw_destination
from upb_sync.media.job import Kind, MediaLink, is_video
from upb_sync.sources.panda.activities import MY_SUBMISSION, media_links
from upb_sync.sources.panda.review_phase import stamp
from upb_sync.sources.panda.reviews import render_review
from upb_sync.sources.panda.skips import Skips
from upb_sync.sources.panda.session import PANDA

ANNOUNCEMENTS = "announcements"
INSTRUCTIONS = "instructions.md"
FEEDBACK = "feedback.md"
GRADES = "grades.md"
ONLINE_TEXT = "online-text.md"
PAGE_DESCRIPTIONS = frozenset({"assign", "page", "url", "vimp", "book"})  # else the course page text (§6.2)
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
    # Single-file activities (plan operator-config §5a, D217): cmid → source path of the one file (None: kept flat
    # without a link in this run); `activities[cmid]` is then the file path.
    files: dict[int, str | None] = field(default_factory=dict)


def _rel(root, path) -> str:
    return Path(path).relative_to(root).as_posix()


def _units(root, path) -> int:
    """Length of a path below data/, in UTF-16 units (§5.6)."""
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


def _name(root, parent, entries, occupied, *, levels_below, file=False, files=frozenset()) -> dict:
    """Unique full names (§5.3), then shortened to the budget of the parent (§5.6). `files`: keys whose name is a
    file name among folder names (single-file activities, plan operator-config §5a.2)."""
    names = paths.unique(entries, occupied, file=file, files=(files or None) and frozenset(files))
    parent_units = _units(root, parent)
    result = {}
    for key, name in names.items():
        level = levels_below[key] if isinstance(levels_below, dict) else levels_below
        is_file = file or key in files
        budget = paths.file_budget(parent_units) if is_file else paths.folder_budget(parent_units, levels_below=level)
        short = paths.shorten(name, budget, file=is_file)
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


def paths_for(storage, course, semester, structure, manifest, course_dir=None, *, flat=None, taken=None) -> CoursePaths:
    """Wish paths of course, sections and activities (§5.2–§5.6); parents before children.

    `flat`: cmid → extension of the single-file activities (plan operator-config §5a.2); their name is the base name
    plus the extension, unique among files and folders after NFC and casefold, shortened as a file. In a folder with
    such a file the adapters' file names (`RESERVED_NAMES`) and `taken` (folder → names of other files) are taken.
    """
    flat = flat or {}
    root = storage.root
    course_dir = course_dir or course_dirs(storage, manifest, [(course, semester)])[course.id]
    members = {("courses", course.id)} | {("sections", t.id) for t in structure.topics} | {
        ("activities", a.id) for a in structure.activities if a.module != "label"}
    found = {}
    # names pass the link boundary first: a URL in a title leaves no path segment (plan moodle-coverage MC29, D232)
    name = lambda text: paths.safe_name(replace_links(text, storage._register))
    for t in structure.topics:
        kind = "sections" if t.parents is None else "subsections"
        found.setdefault(t.parents, []).append((kind, t.id, t.position, name(t.title)))
    for a in structure.activities:
        if a.module != "label":
            found.setdefault(a.topic, []).append(("activities", a.id, a.position, name(a.name)))
    children = {key: _prefixed(key, items) for key, items in found.items()}
    folders = {None: course_dir}
    sections, activities = {}, {}
    for key in [None, *(t.id for t in structure.topics)]:
        parent = folders[key]
        items = children.get(key, [])
        if not items:
            continue
        occupied = (COURSE_RESERVED if key is None else frozenset()) | _held(manifest, root, parent, members)
        files = {(i, kind) for kind, i, _ in items if kind == "activities" and i in flat}
        if files:
            occupied = occupied | RESERVED_NAMES | (taken or {}).get(parent, frozenset())
        names = _name(root, parent, [((i, kind), base + (flat[i] if (i, kind) in files else ""))
                                     for kind, i, base in items], occupied,
                      levels_below={(i, kind): _LEVELS[kind] for kind, i, _ in items}, files=files)
        for (i, kind), name in names.items():
            if kind == "activities":
                activities[i] = parent / name
            else:
                sections[i] = folders[i] = parent / name
    return CoursePaths(course_dir, sections, activities, {i: None for i in flat})


def _prefixed(parent, items):
    """D174, D210: `NN ` only unless at least two counting elements of the group all number themselves; on the
    course level a section at position 1 that does not number itself does not count (`General`)."""
    counting = [name for kind, _, position, name in items
                if not (parent is None and position == 1 and not paths.numbered(name))]
    own = len(counting) >= 2 and all(paths.numbered(name) for name in counting)
    return [(kind, i, name if own else f"{paths.nn(position)} {name}") for kind, i, position, name in items]


# Single-file activities (plan operator-config §5a, D217)

_SINGLE_KINDS = (Kind.FILE, Kind.VIDEO)


def single_files(structure, pages, links, texts, known_events, graded, skipped=frozenset()) -> dict[int, MediaLink]:
    """cmid → the one link of every `resource` that is a single file: its page and course text links (`links`: cmid
    → course text links) are exactly one PANDA file, and its `instructions.md` would be empty (course text `texts`,
    events of the valid inventory, a grade). `pages` without the cmid (not read) and `skipped` keep their form."""
    result = {}
    events = {e.activity for e in known_events}
    for a in structure.activities:
        page = pages.get(a.id)
        if a.module != "resource" or a.id in skipped or page is None:
            continue
        found = {}
        for link in (*page.links, *links.get(a.id, ())):
            found.setdefault(link.url, link)
        if len(found) != 1 or next(iter(found.values())).kind not in _SINGLE_KINDS:
            continue
        if not views.is_empty(texts.get(a.id, "")) or a.id in events or a.id in graded:
            continue
        result[a.id] = next(iter(found.values()))
    return result


def _graded(state, rows) -> frozenset[int]:
    """cmids whose `instructions.md` shows a grade (the stored item values, updated by the rows of this run)."""
    shown = lambda values: values.get("grade") not in (None, "", "-")
    found = {item["cmid"] for items in state.manifest["grade_items"].values() for item in items.values()
             if item.get("cmid") is not None and shown(item.get("values", {}))}
    return frozenset(found | {r.cmid for r in rows if r.cmid is not None and shown(r.values)})


def _targets(state):
    """(path, source path) of every file, part and copy target of the state."""
    found = [(f.local_path, f.source_path) for f in state.files]
    found += [(p["target"], p.get("source_path")) for p in state.parts.values() if p.get("target")]
    found += [(c["target"], job["source_path"]) for job in state.encoding_jobs.values() for c in job["copies"]]
    return found


def _extension(state, entry, link) -> str:
    """§5a.2: the extension of the file already bound or in the folder, else that of the source (video: `.mp4`)."""
    source = urlsplit(link.url).path if link is not None else None
    if entry is not None:
        for path, from_source in _targets(state):
            same = source is None or from_source == source
            if same and (path == entry["path"] if entry.get("file") else path.rpartition("/")[0] == entry["path"]):
                return paths.split_extension(path.rpartition("/")[2], file=True)[1]
        if link is None:
            return paths.split_extension(entry["path"].rpartition("/")[2], file=True)[1]
    if link.kind == Kind.VIDEO:
        return ".mp4"
    return paths.split_extension(raw_destination(link.url, Path("/")).name, file=True)[1]


def _own_file(state, root, folder, source):
    """The regular file of `source` directly in `folder` (state.files), or None."""
    rel = _rel(root, folder)
    for f in state.files:
        path = root / f.local_path
        if f.source_path == source and f.local_path.rpartition("/")[0] == rel and path.is_file() and not path.is_symlink():
            return path
    return None


def _foreign_content(state, root, folder, source) -> bool:
    """§5a.1: the folder holds more than the file of this source and `instructions.md`."""
    own = _own_file(state, root, folder, source)
    for child in folder.iterdir():
        if child == own:
            continue
        if child.name != INSTRUCTIONS or child.is_symlink() or not child.is_file():
            return True
    return False


def _moved(path, moves):
    """`path` after the folder moves `moves` (old → new), by its longest moved prefix."""
    for old in sorted(moves, key=lambda p: len(p.parts), reverse=True):
        if path == old or old in path.parents:
            return moves[old] / path.relative_to(old)
    return path


def _foreign_at_wish(state, root, final, chosen, current) -> list[int]:
    """Folds whose flat name holds, in the folder as it is now, a path that the state assigns to nobody."""
    known = {path for path, _ in _targets(state)} | set(manifest_schema.paths(state.manifest))
    back = {wish: now for now, wish in current.items()}
    blocked = []
    for cmid, link in chosen.items():
        entry = state.manifest["activities"].get(str(cmid))
        if link is None or entry is None or entry.get("file"):
            continue
        wish = final.activities[cmid]
        now = back.get(wish.parent, wish.parent) / wish.name
        if os.path.lexists(now) and _rel(root, now) not in known:
            blocked.append(cmid)
    return blocked


def flatten(u, state, course, semester, structure, destinations, course_page, pages, known_events, grades,
            course_dir=None, skipped=frozenset()):
    """Plan operator-config §5a.1: decide the single-file activities, then the final paths; the page links follow.

    `skipped`: cmids whose page this run did not read on purpose; they keep their current form (flat or folder).
    Returns (destinations, pages)."""
    root = u.storage.root
    manifest = state.manifest["activities"]
    links, texts = {}, {}
    for a in structure.activities:
        node = course_page.select_one(f'#module-{a.id} .activity-altcontent') if a.module == "resource" else None
        if node:
            texts[a.id] = markdown(views.clean_description(str(node), a.name), u.register)
            links[a.id] = media_links(str(node), u, rule='P4', course=course.id, dir=destinations.activities[a.id],
                                      cmid=a.id, skips=Skips(u, course.id, log=False))
    chosen = single_files(structure, pages, links, texts, known_events, _graded(state, grades), skipped)
    if not u.videos:  # plan env-options §F: a video is not loaded, so an activity that is no file yet stays a folder
        chosen = {cmid: link for cmid, link in chosen.items()
                  if not is_video(link) or (manifest.get(str(cmid)) or {}).get("file")}
    for cmid in skipped:
        entry = manifest.get(str(cmid))
        if entry is not None and entry.get("file") and cmid in destinations.activities:
            chosen[cmid] = None
    for cmid, link in list(chosen.items()):
        entry = manifest.get(str(cmid))
        if link is None or entry is None or entry.get("file"):
            continue
        folder = root / entry["path"]
        if folder.is_dir() and not folder.is_symlink() and _foreign_content(state, root, folder, urlsplit(link.url).path):
            del chosen[cmid]
            u.log.event(level="info", source="panda", step="flatten_deferred", ids=[course.id, cmid])
    if not chosen:
        return destinations, pages
    # OCR-R2: the names of other files, by the folder they will be in after this run's section moves
    current = {root / state.manifest["sections"][str(t)]["path"]: wish for t, wish in destinations.sections.items()
               if str(t) in state.manifest["sections"]}
    entry = state.manifest["courses"].get(str(course.id))
    if entry is not None:
        current[root / entry["path"]] = destinations.course
    own = {e["path"] for e in manifest.values() if e.get("file")}
    taken = {}
    for path, _ in _targets(state):
        if path not in own:
            folder = root / path.rpartition("/")[0]
            taken.setdefault(current.get(folder, folder), set()).add(path.rpartition("/")[2])
    while True:
        flat = {cmid: _extension(state, manifest.get(str(cmid)), link) for cmid, link in chosen.items()}
        final = paths_for(u.storage, course, semester, structure, state.manifest, course_dir or destinations.course,
                          flat=flat, taken=taken)
        blocked = _foreign_at_wish(state, root, final, chosen, current)
        if not blocked:
            break
        for cmid in blocked:  # OCR-R3: a file outside the state holds the name; the activity stays a folder
            del chosen[cmid]
            u.log.event(level="info", source="panda", step="flatten_deferred", ids=[course.id, cmid])
        if not chosen:
            return destinations, pages
    final = replace(final, files={cmid: urlsplit(link.url).path if link is not None else None
                                  for cmid, link in chosen.items()})
    moves = {old: new for kind in ("sections", "activities") for i, old in getattr(destinations, kind).items()
             if (new := getattr(final, kind)[i]) != old and i not in chosen}
    result = {}
    for cmid, page in pages.items():
        new = []
        for link in page.links:
            if chosen.get(cmid) is not None and link == chosen[cmid]:
                file = final.activities[cmid]
                new.append(replace(link, dir=file.parent, name=file.name))
            else:
                new.append(replace(link, dir=_moved(link.dir, moves)))
        result[cmid] = replace(page, links=tuple(new))
    return final, result


# §5.4 finding and renaming

def _carry(u, state, old, new):
    manifest_schema.carry(state, _rel(u.storage.root, old), _rel(u.storage.root, new))


def _holder(manifest, rel):
    for kind in ("courses", "sections", "activities", "announcements"):
        for key, entry in manifest[kind].items():
            if entry["path"] == rel:
                return kind, key
    return None


def _fits(root, path, *, file) -> None:
    """D90 before every move and folder creation of the placement (plan operator-config §5a.4): never a target beyond
    200 (file) or 160 (folder) units below data/."""
    if _units(root, path) > (paths.FILE_LIMIT if file else paths.FOLDER_LIMIT):
        raise PathInvalid


def _rename(u, source, destination) -> None:
    _fits(u.storage.root, destination, file=not source.is_dir())
    u.storage.move(source, destination)


def _create(u, path) -> None:
    _fits(u.storage.root, path, file=False)
    u.storage.create_folder(path)


def _move(u, state, moves, departing=None, journal=None):
    """`moves`: (current path or None, wish, temporary name in the wish folder). Two phases through the
    temporary names; a wish held by something outside this group raises PathInvalid before any rename.

    `departing`: path → own temporary name of an element of this run that leaves this folder for a later one.
    It moves there first, so its old path is free (review N2); its own group takes it from there. Files (single-file
    activities) move like folders."""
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
        _rename(u, path, tmp)
        _carry(u, state, path, tmp)
    for c, wish, tmp in moves:
        if c is not None and c != wish and c != tmp:
            _rename(u, c, tmp)
            _carry(u, state, c, tmp)
    for c, wish, tmp in moves:
        if c is None:
            if not os.path.lexists(wish):
                _create(u, wish)
        elif c != wish:
            _rename(u, tmp, wish)
            _carry(u, state, tmp, wish)


_LETTERS = {"courses": "c", "sections": "s", "activities": "m"}


def _temp(letter, key, wish) -> str:
    """Own temporary name; a single file keeps its extension (`.tmp-move-r<cmid>.pdf`), so that a path bound to it
    after a kill still names the type (plan operator-config §5a.4)."""
    extension = paths.split_extension(wish.name, file=True)[1] if letter == "r" else ""
    return f"{MOVE_PREFIX}{letter}{key}{extension}"


def _regular(path) -> bool:
    return path.is_file() and not path.is_symlink()


def _folder(path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _current(u, state, kind, key, wish, letter, wishes, change=None, source=None):
    """§5.4 step 2, as (current path, stale manifest path to carry or None).

    Order: the element's own leftover temporary name, in its wish folder or beside its manifest path (it is in
    transit, whatever its manifest path holds now); the manifest path; the wish path if nobody holds it or its
    holder is itself in transit (adoption). A path found away from a manifest path that no longer holds the
    element means a hard kill lost the state save after a rename: the old paths below must follow (F7, N1, N3).
    A single-file activity (letter `r`) is a regular file; while it folds, its file in the old folder (`change`)."""
    root = u.storage.root
    entry = state.manifest[kind].get(str(key))
    old = root / entry["path"] if entry is not None else None
    name = _temp(letter, key, wish)
    me = (kind, str(key))
    if letter == "r":
        is_file = entry is not None and entry.get("file") is True
        for tmp in (wish.parent / name, *((old.parent / name,) if old is not None else ())):
            if _regular(tmp):
                return tmp, (old if is_file and old != tmp else None)
        if is_file and _regular(old) and not _in_transit(state, root, old, me, wishes):
            return old, None
        if change is not None and change.file is not None and _regular(change.file):
            return change.file, None
        rel = _rel(root, wish)
        # OCR-R2: a file that the state assigns to another source is no adoption
        other = any(path == rel and from_source != source for path, from_source in _targets(state))
        if _regular(wish) and not other:
            holder = _holder(state.manifest, rel)
            if holder in (None, me) or _in_transit(state, root, wish, None, wishes):
                return wish, (old if is_file and old != wish else None)
        return None, None
    for tmp in (wish.parent / name, *((old.parent / name,) if old is not None else ())):
        if _folder(tmp):
            return tmp, (old if old != tmp else None)
    if old is not None and _folder(old) and not _in_transit(state, root, old, me, wishes):
        return old, None
    if _folder(wish):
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
    folders = {path.parent}
    if holder in wishes:
        folders.add(wishes[holder].parent)
    names = [(f"{MOVE_PREFIX}{_LETTERS[holder[0]]}{holder[1]}", _folder)]
    if holder[0] == "activities":
        names += [(_temp("r", holder[1], w), _regular) for w in {path, wishes.get(holder, path)}]
    return any(test(f / name) for f in folders for name, test in names)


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
        here = _regular(path) and entry.get("file") is True if letter == "r" else _folder(path)
        if path.parent == parent and wish.parent != parent and here:
            folder = wish.parent if _folder(wish.parent) else parent
            result[path] = folder / _temp(letter, key, wish)
    return result


PLACEMENT = status.PLACEMENT_FILE  # below state/: inodes of a course's folders while its placement renames


class _Journal:
    """Written before the first rename of a course's placement, removed after the state save that records it
    (review N5). A hard kill in between leaves it; `recover_placement` then finds every folder by its inode.

    Plan operator-config §5a.4: also every file that a fold or unfold moves across folders (`kind: file`, with the
    cmid; unfold also the inner name) and the old folders that a fold leaves (`leave`, path and inode)."""

    def __init__(self, u, state, course_id):
        self.u, self.state, self.course_id, self.written = u, state, course_id, False
        self.files, self.leave = [], []

    def ensure(self) -> None:
        if self.written:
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
        content = {"version": 1, "course": self.course_id, "entries": entries + self.files}
        if self.leave:
            content["leave"] = self.leave
        self.u.storage.write_json(root / "state" / PLACEMENT, content)
        self.written = True

    def done(self) -> None:
        if self.written:
            self.u.storage.delete_state(self.u.storage.root / "state" / PLACEMENT)
            self.written = False


def _unchanged(state, m, e) -> bool:
    """The journal entry `e` still names what state.json holds (the save of the placement did not happen)."""
    if not isinstance(e, dict):
        return False
    if e.get("kind") == "file":
        return any(f.local_path == e.get("path") for f in state.files)
    path = m.get(e.get("kind"), {}).get(e.get("key"), {}).get("path", "")
    return e.get("path") in (path, path.removesuffix(".md")) and bool(path)


def _leave_folder(storage, folder) -> None:
    """§5a.4 step 5: the old folder of a folded activity goes, but only with nothing in it besides `instructions.md`."""
    if not _folder(folder) or any(c.name != INSTRUCTIONS for c in folder.iterdir()):
        return
    storage.delete_file(folder / INSTRUCTIONS)
    storage.remove_empty_folder(folder)


def recover_placement(storage, state) -> None:
    """After a hard kill during a placement: every recorded folder and file is found by its inode and the stale state
    paths follow it, in two passes (no swap or cycle carries one element into another). Only while state.json is
    still the one from before the placement (every recorded path unchanged); a later save already holds the moves.
    A folded file found away from its folder binds its activity to it (`file: true`). Then the folders a fold left go
    when nothing but `instructions.md` is in them, and the journal goes."""
    root = storage.root
    path = root / "state" / PLACEMENT
    if not path.exists():
        return
    journal = migration.read_json(path)
    entries = journal.get("entries", []) if isinstance(journal, dict) else []
    leave = journal.get("leave", []) if isinstance(journal, dict) else []
    m = state.manifest
    found = {}
    if entries or leave:
        for base, dirs, files in os.walk(root / "data"):
            for name in [*dirs, *files]:
                full = Path(base) / name
                found.setdefault(os.lstat(full).st_ino, full)
    if entries and all(_unchanged(state, m, e) for e in entries):
        folders = {e["path"] for e in entries if e.get("kind") != "file"}
        moving = [e for e in entries if e.get("kind") != "file" or e["path"] not in folders]
        pairs = [(e["path"], _rel(root, found[e["ino"]])) for e in sorted(moving, key=lambda e: e["path"].count("/"))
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
        for e in entries:
            activity = m["activities"].get(str(e.get("cmid")))
            if e.get("kind") == "file" and e.get("flat") and activity is not None and e["ino"] in found:
                # only a file that has left its folder; a move of the section above changes its path, too (OCR-R1)
                folder = next((found.get(f["ino"]) for f in entries if f.get("kind") == "activities"
                               and f.get("key") == str(e["cmid"])), None)
                if found[e["ino"]].parent != folder and _rel(root, found[e["ino"]]) != e["path"]:
                    activity["path"], activity["file"] = _rel(root, found[e["ino"]]), True
    status.save(storage, state)
    for item in leave:
        if isinstance(item, dict) and item.get("ino") in found:
            _leave_folder(storage, found[item["ino"]])
    storage.delete_state(path)


@dataclass
class _Change:
    """A single-file activity that changes its form in this placement (plan operator-config §5a.4)."""
    fold: bool  # folder → file; else file → folder
    source: str | None
    file: Path | None  # the file that moves: in the old folder (fold) or the flat file (unfold)
    folder: Path | None = None  # fold: the old folder that goes after the state save
    inner: str | None = None  # unfold: the file name inside the new folder
    temp: Path | None = None  # unfold: `.tmp-move-m<cmid>` beside the flat file


def _inner(root, source, existing, temp, wish) -> str | None:
    """OCAS-R3: the name of the file inside the new folder, with the type of the existing file, shortened to the
    budget of the longer of `temp` and `wish`, so that no path of the unfold passes the limit of D90."""
    if source is None:
        return None
    name = paths.split_extension(raw_destination(PANDA + source, wish).name, file=True)[0] + \
        paths.split_extension(existing.name, file=True)[1]
    if paths.fold(name) in RESERVED_NAMES or re.fullmatch(r"review-[0-9]+(\.md)?", paths.fold(name)):
        name = paths.collision(name, source)
    short = paths.shorten(name, paths.file_budget(max(_units(root, temp), _units(root, wish))), file=True)
    if short is None:
        raise PathInvalid
    return short


def _changes(u, state, destinations) -> dict[int, _Change]:
    root = u.storage.root
    manifest = state.manifest["activities"]
    sources = {path: source for path, source in _targets(state)}
    result = {}
    for cmid, wish in destinations.activities.items():
        entry = manifest.get(str(cmid))
        if entry is None:
            continue
        old = root / entry["path"]
        if cmid in destinations.files and not entry.get("file"):
            source = destinations.files[cmid]
            file = _own_file(state, root, old, source) if _folder(old) else None
            result[cmid] = _Change(True, source, file, old if _folder(old) else None)
        elif cmid not in destinations.files and entry.get("file"):
            source = sources.get(entry["path"])
            sections = {e["path"] for kind in ("courses", "sections") for e in state.manifest[kind].values()}
            if _rel(root, old.parent) not in sections and old.parent.name != f"{MOVE_PREFIX}m{cmid}":
                # a kill after the move into the new folder: the file is in it already
                result[cmid] = _Change(False, source, old, temp=old.parent)
                continue
            # resumed in its temporary folder after a kill, or beside the flat file
            temp = old.parent if old.parent.name == f"{MOVE_PREFIX}m{cmid}" else old.parent / f"{MOVE_PREFIX}m{cmid}"
            file = old if _regular(old) else None
            inner = _inner(root, source, old, temp, wish) if source is not None else None
            result[cmid] = _Change(False, source, file, inner=inner, temp=temp)
    return result


def _unfold(u, state, cmid, wish, change) -> None:
    """§5a.4 unfold, steps 2 and 3: the flat file goes under its inner name into `temp`, which the folder placement
    then moves like any folder. The activity is a folder from here (`temp`, or the folder it already lies in)."""
    root = u.storage.root
    entry = state.manifest["activities"][str(cmid)]
    old, temp = root / entry["path"], change.temp
    if old.parent == temp and change.inner is not None and old.name != change.inner and _regular(old):
        _rename(u, old, temp / change.inner)  # resumed with another wish folder: the name fits again
        _carry(u, state, old, temp / change.inner)
    elif old.parent != temp and change.file is not None:
        if not _folder(temp):
            _create(u, temp)
        target = temp / (change.inner or old.name)
        _rename(u, old, target)
        _carry(u, state, old, target)
    elif not os.path.lexists(old) and change.inner is not None:
        _carry(u, state, old, wish / change.inner)  # the user deleted the flat file: only the state follows
        temp = wish
    entry = state.manifest["activities"][str(cmid)]
    entry["path"] = _rel(root, temp if os.path.lexists(temp) or temp == wish else wish)
    entry.pop("file", None)


def _fold_done(u, state, cmid, wish, change) -> None:
    """§5a.4 fold, after step 3: targets of parts and jobs of the source in the old folder follow; the activity is
    bound to its file."""
    root = u.storage.root
    entry = state.manifest["activities"][str(cmid)]
    if entry.get("file") and entry["path"] != _rel(root, wish):
        # no file to move (an open job or a part, or deleted by the user): its targets follow the new name
        manifest_schema.carry(state, entry["path"], _rel(root, wish))
    if change is not None and change.fold and change.source is not None:
        folder = entry["path"]
        for path, source in _targets(state):
            if source == change.source and path.rpartition("/")[0] == folder and root / path != wish:
                manifest_schema.carry(state, path, _rel(root, wish))
    entry["path"], entry["file"] = _rel(root, wish), True


def place(u, state, course, destinations, journal=None) -> None:
    """Create or move course, section and activity folders top-down, carrying every path below; single-file
    activities (plan operator-config §5a.4) move as files and change their form through the journal."""
    flat = destinations.files
    items = [("c", "courses", course.id, destinations.course)]
    items += [("s", "sections", i, p) for i, p in destinations.sections.items()]
    items += [("r" if i in flat else "m", "activities", i, p) for i, p in destinations.activities.items()]
    wishes = {(kind, str(key)): wish for _, kind, key, wish in items}
    changes = _changes(u, state, destinations)
    if journal is not None and changes:
        root = u.storage.root
        for cmid, change in sorted(changes.items()):
            if change.file is not None and _regular(change.file):
                record = {"kind": "file", "path": _rel(root, change.file), "ino": os.lstat(change.file).st_ino,
                          "cmid": cmid, "flat": change.fold}
                if change.inner is not None:
                    record["inner"] = change.inner
                journal.files.append(record)
            if change.folder is not None:
                journal.leave.append({"path": _rel(root, change.folder), "ino": os.lstat(change.folder).st_ino,
                                      "cmid": cmid})
        journal.ensure()
    for cmid, change in sorted(changes.items()):
        if not change.fold:
            _unfold(u, state, cmid, destinations.activities[cmid], change)
    root = u.storage.root
    for depth in sorted({len(p.parts) for *_, p in items}):
        for parent in sorted({p.parent for *_, p in items if len(p.parts) == depth}):
            group = [(letter, kind, key, p) for letter, kind, key, p in items if len(p.parts) == depth and p.parent == parent]
            # Code review round 1, OCR-R1: a section or subsection may have moved since `_changes`; the old folder and
            # its file are where the state says now.
            leaving = {}
            for cmid, change in changes.items():
                old = root / state.manifest["activities"][str(cmid)]["path"]
                if change.fold and _folder(old):
                    change.folder = old
                    change.file = _own_file(state, root, old, change.source) if change.source else None
                    if old.parent == parent:
                        leaving[old] = old.with_name(f"{MOVE_PREFIX}l{cmid}")
                    if journal is not None:
                        for record in journal.leave:
                            if record["cmid"] == cmid:
                                record["now"] = _rel(root, old)
            for letter, kind, key, p in group:  # fold step 2: out of the old folder first, so that it can go
                change = changes.get(key) if letter == "r" else None
                if change is not None and change.fold and change.file is not None and _regular(change.file):
                    tmp = p.parent / _temp("r", key, p)
                    _rename(u, change.file, tmp)
                    _carry(u, state, change.file, tmp)
                    change.file = None
            found = [(_current(u, state, kind, key, p, letter, wishes, changes.get(key) if letter == "r" else None,
                               flat.get(key)), p, p.parent / _temp(letter, key, p), letter)
                     for letter, kind, key, p in group]
            # Recovered paths follow in two passes, so that a swap does not carry one element into the other.
            stale = [(old, current) for (current, old), _, _, _ in found if old is not None and old != current]
            for i, (old, current) in enumerate(stale):
                _carry(u, state, old, old.parent / f"{MOVE_PREFIX}recovered-{i}")
            for i, (old, current) in enumerate(stale):
                _carry(u, state, old.parent / f"{MOVE_PREFIX}recovered-{i}", current)
            departing = {**_departing(u, state, items, parent), **leaving}
            _move(u, state, [(current, wish, tmp) for (current, _), wish, tmp, letter in found
                             if current is not None or letter != "r"], departing, journal)
            for letter, kind, key, p in group:
                if letter == "r" and state.manifest["activities"].get(str(key)) is not None:
                    _fold_done(u, state, key, p, changes.get(key))


def leave_folders(u, journal) -> None:
    """After the state save of the placement: the old folders of folded activities (§5a.4 step 5), also when they
    moved away under their temporary name `.tmp-move-l<cmid>`."""
    for item in journal.leave:
        paths = [u.storage.root / item[k] for k in ("now", "path") if k in item]
        for folder in [q for path in paths for q in (path, path.with_name(f"{MOVE_PREFIX}l{item['cmid']}"))]:
            if _folder(folder) and folder.lstat().st_ino == item["ino"]:
                _leave_folder(u.storage, folder)
                break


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
    names = _name(root, parent, [(a.id, f"{a.date} {paths.safe_name(replace_links(a.title, u.register))}")
                                 for a in announcements], occupied,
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
        state.files = [f for f in state.files if f not in drop]
        status.save(u.storage, state)
        u.log.event(level="info", source="panda", step="my_submission_cleanup", count=len(drop), ids=[course_id, cmid])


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
    note: str | None = None  # the activity is not mirrored (plan moodle-coverage §5.3, D244)


_DESCRIPTION = '\n## Beschreibung\n\n'
_NOTE = '\n## Hinweis\n\n'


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


def _restricted_line(u, course_page, restricted) -> str:
    """`- <Name> (gesperrt): <Verfügbarkeitstext>` (D235), the text from the availability region of the cm in one line;
    of a shortened text only the full version."""
    node = course_page.select_one(f'#module-{restricted.id} [data-region="availabilityinfo"]')
    text = ''
    if node is not None:
        node = BeautifulSoup(str(node), 'html.parser')
        for part in node.select('.collapsed-content'):
            part.decompose()
        text = ' '.join(markdown(str(node), u.register).split())
    name = replace_links(views.markdown_text(restricted.name), u.register)
    return f'- {name} (gesperrt): {text}' if text else f'- {name} (gesperrt)'


def write_course(u, course, semester, structure, destinations, course_page, pages, grades, announcements, state,
                 skips=None, now=None):
    """Writes the course after complete reading; returns the media links and the activity texts.

    `grades`: the P13 rows of the course (GradeRow). Quiz reviews: `review_drafts` before, `write_reviews` after the
    downloads (plan user-decisions §5.2). `skips` (plan moodle-coverage §3.3): the skipped elements of this run; a
    skipped activity keeps its description. `announcements` None: the news forum is unknown in this run, nothing of
    the announcements changes.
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
                                dir=destinations.sections[a.id], owner=a.title, skips=skips))
        parts = [md(str(summary or ''))]
        for cm in structure.activities:
            node = course_page.select_one(f'#module-{cm.id} .activity-altcontent') if cm.topic == a.id else None
            if node and cm.id not in destinations.files:  # a single file has no course text (plan operator-config §5a)
                label = cm.module == 'label'
                if label:
                    parts.append(md(str(node)))
                dir = destinations.sections[a.id] if label else destinations.activities[cm.id]
                links.extend(media_links(str(node), u, rule='P4', course=course.id, dir=dir, cmid=cm.id,
                                         owner=a.title if label else cm.name, skips=skips))
        lines = [_restricted_line(u, course_page, r) for r in structure.restricted if r.topic == a.id]
        if lines:  # plan moodle-coverage §4.2 (D235): after the texts of the section
            parts.append('\n'.join(lines))
        sections.append((0 if a.parents is None else 1, replace_links(a.title, u.register), parts))
    url = PANDA+f'/course/view.php?id={course.id}'
    if skips is None or not skips.course_page:  # §3.3: a part is missing, the last version stays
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
        if a.id in destinations.files:
            continue  # a single file: no instructions.md (plan operator-config §5a.1)
        description = ''
        if a.module in PAGE_DESCRIPTIONS and page is not None and page.html:
            description = md(views.clean_description(page.html, a.name))
        node = course_page.select_one(f'#module-{a.id} .activity-altcontent')
        course_text = md(views.clean_description(str(node), a.name)) if node else ''
        if views.is_empty(description):
            description = course_text
        elif not views.is_empty(course_text) and _plain(course_text) not in _plain(description):
            description = description.strip() + '\n\n' + course_text  # no detail is lost (review R3)
        skipped = skips is not None and a.id in skips.activities
        texts.append(ActivityText(dir/INSTRUCTIONS, a.id, replace_links(a.name, u.register), a.module,
                                  PANDA+f'/mod/{a.module}/view.php?id={a.id}',
                                  _status(u, state, a.id, page), description,
                                  (a.module in PAGE_DESCRIPTIONS and page is None) or skipped,
                                  views.note(a.module) if page is not None and page.unsupported else None))
        if page is not None and page.assignment_page:  # plan quiz-submissions §5.1, user-decisions §3.3 (D154)
            # a generated file like every other (D86): a completely read page without online text removes it
            text = None if page.online_text is None else views.online_text_md(replace_links(a.name, u.register),
                                                                               md(page.online_text))
            drafts.append((dir/MY_SUBMISSION/ONLINE_TEXT, text))
        grade = by_cmid.get(a.id)
        if grade and md(grade.feedback).strip():
            drafts.append((dir/FEEDBACK, md(grade.feedback)))
    stems = announcement_stems(u, state, destinations.course, announcements) if announcements is not None else None
    for a in announcements or ():
        stem = stems[a.id]
        drafts.append((stem.with_name(stem.name + '.md'), md(a.html)))
        links.extend(replace(link, dir=stem, owner=stem.name) for link in a.links)
    entries = _entries(u, state, course, semester, structure, destinations, pages, stems, announcements,
                       now or datetime.now(UTC))
    _grade_items(u, state, course, grades)
    drafts.append((destinations.course/GRADES, _grades_text(state, course, grades, entries)))
    # Check all text outputs, paths and manifest values before the first folder move.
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
        if stems is not None:
            _place_announcements(u, state, stems, journal)
    finally:
        status.save(u.storage, state)  # renames already done stay recorded
        leave_folders(u, journal)
        journal.done()
    for kind, values in entries.items():
        for key, entry in values.items():
            state.manifest[kind][key] = entry
    for path, content in drafts:
        put(u.storage, path, content)
    for dir in destinations.sections.values():
        put(u.storage, dir/INSTRUCTIONS, None)  # sections get no file of their own (§6.3)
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
    items, legacy = {}, {}  # cmid -> its items in table order; a workshop has two (plan field-fixes-2 §3)
    for course_items in state.manifest['grade_items'].values():
        for key, item in course_items.items():
            if item.get('cmid') is not None:
                (items if key.startswith('item-') else legacy).setdefault(item['cmid'], []).append(item)
    items = {c: sorted(found, key=lambda i: i.get('position', 0)) for c, found in {**legacy, **items}.items()}
    for t in texts:
        description, note = t.description, t.note
        if t.keep_description and t.path.is_file() and not t.path.is_symlink():
            old = t.path.read_text(encoding='utf-8')
            if _DESCRIPTION in old:
                description = old.split(_DESCRIPTION, 1)[1]
            if note is None and _NOTE in old:  # a skipped activity keeps its note, too (review round 1, MCR-R4)
                note = old.split(_NOTE, 1)[1].split('\n\n## ', 1)[0].strip()
        content = views.activity_instructions(t.name, t.module, t.url, [e for e in events if e.activity == t.cmid],
                                              items.get(t.cmid, []), t.status, description, note=note)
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


def _submitted(state, cmid, page, now):
    """Plan calendar-confirmation §6.3 (D323): the first time a read page showed the own submission as submitted;
    gone when a read page shows another status; the stored one while the page is not read (A1 gate)."""
    stored = state.manifest["activities"].get(str(cmid), {}).get("submitted")
    if page is None:
        return stored
    if not page.assignment_page or not page.submitted:
        return None
    return stored or stamp(now)


def _entries(u, state, course, semester, structure, destinations, pages, stems, announcements, now) -> dict:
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
        if a.id in destinations.files:
            entry["file"] = True
        status = _status(u, state, a.id, pages.get(a.id))
        if status is not None:
            entry["status"] = status
        submitted = _submitted(state, a.id, pages.get(a.id), now)
        if submitted is not None:
            entry["submitted"] = submitted
        entries["activities"][str(a.id)] = entry
    for a in announcements or ():
        stem = stems[a.id]
        entries["announcements"][str(a.id)] = {"course": course.id, "date": a.date, "title": clean(a.title),
                                               "path": _rel(root, stem.with_name(stem.name + '.md'))}
    return entries
