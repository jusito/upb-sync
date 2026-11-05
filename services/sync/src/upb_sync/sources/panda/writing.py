"""Course output only after complete reading (plan readability §4–§7).

Names without source IDs; the manifest in state.json is the identity. Folders follow renamed or moved
elements through renames that never replace (§5.4); unchanged bytes are not rewritten.
"""

import os
from dataclasses import dataclass, replace
from html import escape
from pathlib import Path

from upb_sync_core.storage import manifest as manifest_schema
from upb_sync_core.storage import state as status
from upb_sync_core.storage import paths
from upb_sync_core.storage.storage import PathInvalid, SecretInOutput
from upb_sync_core.output.links import replace_links
from upb_sync_core.output.markdown import markdown
from upb_sync.sources.panda.activities import media_links
from upb_sync.sources.panda.session import PANDA

ANNOUNCEMENTS = "announcements"
INSTRUCTIONS = "instructions.md"
FEEDBACK = "feedback.md"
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


def _move(u, state, moves):
    """`moves`: (current path or None, wish, temporary name in the wish folder). Two phases through the
    temporary names; a wish held by something outside this group raises PathInvalid before any rename."""
    storage = u.storage
    current = {c for c, wish, _ in moves if c is not None and c != wish}
    for c, wish, _ in moves:
        if c != wish and os.path.lexists(wish) and wish not in current:
            raise PathInvalid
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


def _current(u, state, kind, key, wish, letter):
    """§5.4 step 2: manifest path, leftover temporary name, or the wish path if nobody holds it (adoption)."""
    root = u.storage.root
    entry = state.manifest[kind].get(str(key))
    if entry is not None and (root / entry["path"]).is_dir() and not (root / entry["path"]).is_symlink():
        return root / entry["path"]
    tmp = wish.parent / f"{MOVE_PREFIX}{letter}{key}"
    if tmp.is_dir() and not tmp.is_symlink():
        return tmp
    if wish.is_dir() and not wish.is_symlink() and _holder(state.manifest, _rel(root, wish)) in (None, (kind, str(key))):
        return wish
    return None


def place(u, state, course, destinations) -> None:
    """Create or move course, section and activity folders top-down, carrying every path below."""
    items = [("c", "courses", course.id, destinations.course)]
    items += [("s", "sections", i, p) for i, p in destinations.sections.items()]
    items += [("m", "activities", i, p) for i, p in destinations.activities.items()]
    for depth in sorted({len(p.parts) for *_, p in items}):
        for parent in sorted({p.parent for *_, p in items if len(p.parts) == depth}):
            group = [(letter, kind, key, p) for letter, kind, key, p in items if len(p.parts) == depth and p.parent == parent]
            _move(u, state, [(_current(u, state, kind, key, p, letter), p, p.parent / f"{MOVE_PREFIX}{letter}{key}")
                             for letter, kind, key, p in group])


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


def _place_announcements(u, state, stems) -> None:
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
        _move(u, state, moves)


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


def write_course(u, course, semester, structure, destinations, course_page, pages, grades, announcements, state):
    """`grades`: the P13 rows of the course (GradeRow)."""
    root = u.storage.root
    drafts = []
    links = []

    def text(path, html):
        drafts.append((path, markdown(html, u.register).encode()))

    for a in structure.topics:
        element = course_page.select_one(f'li.section[data-id="{a.id}"], li.section[data-sectionid="{a.id}"]')
        summary = element.select_one('.summarytext, .summary') if element else None
        html = '<h1>'+escape(a.title)+'</h1>'+str(summary or '')
        links.extend(media_links(str(summary or ''), u, rule='P4', course=course.id,
                                dir=destinations.sections[a.id], owner=a.title))
        for cm in structure.activities:
            if cm.topic == a.id:
                node = course_page.select_one(f'#module-{cm.id} .activity-altcontent')
                if node:
                    if cm.module != 'label':
                        html += '<h2>'+escape(cm.name)+'</h2>'
                    html += str(node)
                    label = cm.module == 'label'
                    dir = destinations.sections[a.id] if label else destinations.activities[cm.id]
                    links.extend(media_links(str(node), u, rule='P4', course=course.id, dir=dir, cmid=cm.id,
                                             owner=a.title if label else cm.name))
        text(destinations.sections[a.id]/INSTRUCTIONS, html)
    by_cmid = {r.cmid: r for r in grades if r.cmid is not None}
    for a in structure.activities:
        if a.module == 'label':
            continue
        dir = destinations.activities[a.id]
        page = pages.get(a.id)
        if page is not None:
            if page.html is not None:
                text(dir/INSTRUCTIONS, page.html)
            links.extend(page.links)
        grade = by_cmid.get(a.id)
        if grade and markdown(grade.feedback, u.register).strip():
            text(dir/FEEDBACK, grade.feedback)
    stems = announcement_stems(u, state, destinations.course, announcements)
    for a in announcements:
        stem = stems[a.id]
        text(stem.with_name(stem.name + '.md'), a.html)
        links.extend(replace(link, dir=stem, owner=stem.name) for link in a.links)
    entries = _entries(u, course, semester, structure, destinations, pages, stems, announcements)
    # Check all text outputs, paths and manifest values before the first folder move, also in dry-run.
    for path, content in drafts:
        u.storage._parts(path, ('data',))
        if u.register.contains(str(path)) or u.register.contains(content):
            raise SecretInOutput
    if u.register.contains_structure(entries) or any(u.register.contains(str(p)) for p in _all_paths(destinations)):
        raise SecretInOutput
    try:
        place(u, state, course, destinations)
        _place_announcements(u, state, stems)
    finally:
        if not u.dry_run:
            status.save(u.storage, state)  # renames already done stay recorded
    for kind, values in entries.items():
        for key, entry in values.items():
            state.manifest[kind][key] = entry
    _grade_items(u, state, course, grades)
    for path, content in drafts:
        u.storage._parts(path, ('data',))
        if not path.exists() or path.read_bytes() != content:
            u.storage.write(path, content)
    _submissions(u, state, course, semester, structure)
    return tuple(links)


def _all_paths(destinations):
    return [destinations.course, *destinations.sections.values(), *destinations.activities.values()]


def _entries(u, course, semester, structure, destinations, pages, stems, announcements) -> dict:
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
        page = pages.get(a.id)
        if page is not None and page.status is not None:
            entry["status"] = {clean(k): clean(v) for k, v in page.status.items()}
        entries["activities"][str(a.id)] = entry
    for a in announcements:
        stem = stems[a.id]
        entries["announcements"][str(a.id)] = {"course": course.id, "date": a.date, "title": clean(a.title),
                                               "path": _rel(root, stem.with_name(stem.name + '.md'))}
    return entries
