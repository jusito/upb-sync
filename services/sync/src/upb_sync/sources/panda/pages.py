"""Read PANDA pages only after positive proof of structure and identity."""

import re

from bs4 import BeautifulSoup

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.events.panda import ActivityDate


class PandaError(Exception):
    def __init__(self, error):
        super().__init__(error.value)
        self.error = error


class SecretUnmemorable(PandaError):
    """A key or token in a text that the register cannot remember (too short): the whole course fails, no element
    boundary catches it (plan moodle-coverage §3.4)."""


# Plan moodle-coverage §4.1 (D240): the course page of every format, `section-…` is a section page
_FORMAT = r"[a-z][a-z0-9_]{0,39}"
_COURSE_PAGE = re.compile(rf"page-course-view-(?!section-)({_FORMAT})")


def course_format(soup) -> str:
    """The format of a recognized course page (`topics` from `page-course-view-topics`)."""
    return _COURSE_PAGE.fullmatch(soup.body.get("id"))[1]


def read(unparsed, type, *, course=None, cmid=None, format=None):
    """`type` `section`: the section page of a course page in `format`."""
    soup = BeautifulSoup(unparsed, "html.parser")
    body = soup.body
    if body and body.get("id") == "page-login-index":
        raise PandaError(ErrorCode.SESSION_LOST)
    ids = {"grade": {"page-grade-report-user-index"}, "courses": {"page-my-index", "page-my-courses"},
           "section": {f"page-course-view-section-{format}"} if format else set(),
           "book_print": {"page-mod-book-print"}}
    allowed = ids.get(type, {f"page-mod-{type}-view"})
    known = body is not None and (_COURSE_PAGE.fullmatch(body.get("id") or "") is not None if type == "course"
                                  else body.get("id") in allowed)
    # the print view of a book has the layout `embedded` without `#region-main` (plan moodle-coverage §5.4, D243)
    if not known or not soup.select_one("div.book" if type == "book_print" else "#region-main"):
        raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
    classes = body.get("class", [])
    if course is not None and f"course-{course}" not in classes:
        raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
    if cmid is not None and f"cmid-{cmid}" not in classes:
        raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
    return soup


def date_lines(node, cmid, module_name, name, page):
    result = []
    for line in node.select('.activity-dates > div') if node is not None else ():
        strong = line.find('strong')
        if strong is None:
            raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
        label = strong.get_text(' ', strip=True)
        text = line.get_text(' ', strip=True)
        if not label or not text.startswith(label):
            raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
        result.append(ActivityDate(cmid, module_name, page, name, label, text[len(label):].strip()))
    return tuple(result)
