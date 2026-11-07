"""Deletion phase at the end of a full run (spec §5.6; plan deletion §3–§8; D280–D292).

Only own content is deleted, only regular files (never through a symlink), folders only by `rmdir` when empty; nothing
outside `data/` and `state/` of SYNC_ROOT is touched.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CourseReading:
    """What the run read of one course (plan §3.3): the basis of its file, activity, section and announcement
    deletions. Paths are relative to the root (`data/…`)."""

    course: int
    complete: bool  # the area `panda:course:<id>` is complete
    sections: frozenset[int]
    activities: frozenset[int]
    seen: frozenset[str]  # targets that a link of this run confirmed, loaded, resumed or queued
    kept: frozenset[str]  # subtrees the run did not read on purpose: nothing below them is due
    announcements: frozenset[int] | None  # IDs of the completely read news forum, else None
    metrics: dict = field(default_factory=dict)  # sections, activities, files (plan §4.1)
