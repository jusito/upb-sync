"""Read PANDA pages only after positive proof of structure and identity."""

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


def read(unparsed, type, *, course=None, cmid=None):
    soup = BeautifulSoup(unparsed, "html.parser")
    body = soup.body
    if body and body.get("id") == "page-login-index":
        raise PandaError(ErrorCode.SESSION_LOST)
    ids = {"course": {"page-course-view-topics", "page-course-view-section", "page-course-view-weeks"},
           "grade": {"page-grade-report-user-index"}, "courses": {"page-my-index", "page-my-courses"}}
    allowed = ids.get(type, {f"page-mod-{type}-view"})
    if body is None or body.get("id") not in allowed or not soup.select_one("#region-main"):
        raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
    classes = body.get("class", [])
    if course is not None and f"course-{course}" not in classes:
        raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
    if cmid is not None and f"cmid-{cmid}" not in classes:
        raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
    return soup


def date_lines(node, cmid, module_name, name, page):
    result = []
    for line in node.select('.activity-dates > div'):
        strong = line.find('strong')
        if strong is None:
            raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
        label = strong.get_text(' ', strip=True)
        text = line.get_text(' ', strip=True)
        if not label or not text.startswith(label):
            raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
        result.append(ActivityDate(cmid, module_name, page, name, label, text[len(label):].strip()))
    return tuple(result)
