"""Technical modules and ID tree from `get_state`; no localized type names."""

import json
import re
from dataclasses import dataclass

from upb_sync_core.moodle_text import plain_text
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.panda.pages import PandaError


@dataclass(frozen=True)
class Topic:
    id: int
    title: str
    position: int
    parents: int | None


@dataclass(frozen=True)
class Activity:
    id: int
    name: str
    module: str
    topic: int
    position: int
    has_url: bool = True  # `url` in `get_state`: the activity has its own page (plan moodle-coverage §4.2, D236)


@dataclass(frozen=True)
class Restricted:
    """A cm with `uservisible: false` in a visible section (D235): only a line in the course text."""
    id: int
    name: str
    topic: int
    position: int


@dataclass(frozen=True)
class Structure:
    course: int
    editmode: bool
    topics: tuple[Topic, ...]
    activities: tuple[Activity, ...]
    module: dict[int, str]
    cmids: frozenset[int]
    all_cmids: frozenset[int] = frozenset()  # every cmlist entry of a visible section, restricted ones too
    restricted: tuple[Restricted, ...] = ()


def _id(val):
    if isinstance(val, bool) or not re.fullmatch(r"[1-9][0-9]{0,17}", str(val)):
        raise ValueError
    return int(val)


def structure_of(unparsed, course):
    try:
        if isinstance(unparsed, str):
            unparsed = json.loads(unparsed)
        if _id(unparsed["course"]["id"]) != course or type(unparsed["course"]["editmode"]) is not bool:
            raise ValueError
        sections = {_id(s["id"]): s for s in unparsed["section"]}
        cms = {_id(c["id"]): c for c in unparsed["cm"]}
        order = [_id(n) for n in unparsed["course"]["sectionlist"]]
        if len(sections) != len(unparsed["section"]) or len(cms) != len(unparsed["cm"]) or \
                set(order) != set(sections) or len(order) != len(sections):
            raise ValueError
        delegates = {}
        assigned = set()
        for sid, section in sections.items():
            if not isinstance(section["title"], str) or not isinstance(section["cmlist"], list):
                raise ValueError
            for n, rawid in enumerate(section["cmlist"], 1):
                cmid = _id(rawid)
                if cmid in assigned or _id(cms[cmid]["sectionid"]) != sid:
                    raise ValueError
                assigned.add(cmid)
                cm = cms[cmid]
                if not isinstance(cm["module"], str) or not re.fullmatch(r"[a-z][a-z0-9_]*", cm["module"]) or not isinstance(cm["name"], str):
                    raise ValueError
                if cm.get("hasdelegatedsection"):
                    child = _id(cm["delegatesectionid"])
                    if child not in sections or child in delegates:
                        raise ValueError
                    delegates[child] = (sid, n)
        if assigned != set(cms):
            raise ValueError
        for sid, section in sections.items():
            parent = section.get("parentsectionid")
            if parent and (sid not in delegates or _id(parent) != delegates[sid][0]):
                raise ValueError
        topics, activities, visible, listed, restricted = [], [], set(), set(), []
        visited, path = set(), set()

        def visit(sid, position, parent=None, visible_parents=True):
            if sid in path or sid in visited:
                raise ValueError
            path.add(sid)
            visited.add(sid)
            section = sections[sid]
            visible_section = visible_parents and section.get("visible", True) is True
            if visible_section:
                topics.append(Topic(sid, plain_text(section["title"]), position, parent))
            for n, rawid in enumerate(section["cmlist"], 1):
                cmid = _id(rawid)
                cm = cms[cmid]
                visible_cm = visible_section and cm.get("uservisible", True) is True
                if visible_section:
                    listed.add(cmid)
                if visible_cm:
                    visible.add(cmid)
                elif visible_section:
                    restricted.append(Restricted(cmid, plain_text(cm["name"]), sid, n))
                if cm.get("hasdelegatedsection"):
                    visit(_id(cm["delegatesectionid"]), n, sid, visible_cm)
                elif visible_cm:
                    activities.append(Activity(cmid, plain_text(cm["name"]), cm["module"], sid, n, isinstance(cm.get("url"), str)))
            path.remove(sid)

        for position, sid in enumerate([i for i in order if i not in delegates], 1):
            visit(sid, position)
        if visited != set(sections):
            raise ValueError
        return Structure(course, unparsed["course"]["editmode"], tuple(topics), tuple(activities),
                        {i: c["module"] for i, c in cms.items()}, frozenset(visible), frozenset(listed),
                        tuple(restricted))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise PandaError(ErrorCode.STRUCTURE_DEVIATION) from None


def check_course_page(structure, *soups) -> frozenset[int]:
    """Plan moodle-coverage §4.2 (D235, D240): every `#module-<id>` of the course and section pages is a cm of
    `get_state`, restricted ones included; returns the visible cmids without an element on these pages."""
    ids = {int(m[1]) for soup in soups for e in soup.select('[id^="module-"]')
           if (m := re.fullmatch(r"module-([0-9]+)", e["id"]))}
    if not ids <= structure.all_cmids:
        raise PandaError(ErrorCode.STRUCTURE_DEVIATION)
    return frozenset(structure.cmids - ids)
