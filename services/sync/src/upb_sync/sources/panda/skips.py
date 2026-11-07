"""Plan moodle-coverage §3 (D234): an element that the run does not recognize skips only itself."""

from upb_sync_core.net.client import PolicyRejected
from upb_sync_core.net.response import NetError, ResponseTooLarge
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.panda.pages import PandaError, SecretUnmemorable

# `comparison` of `step=element_skipped` (spec §7.3, Nachtrag 2026-11-06)
ELEMENTS = frozenset({"activity_page", "book", "section_page", "course_page_text", "activity_dates", "embedded_media",
                      "announcements"})
# What an element boundary catches; `Skips.skip` lets the exceptions of §3.4 through.
ELEMENT_ERRORS = (PandaError, PolicyRejected, NetError, ResponseTooLarge)
_COURSE_PAGE = frozenset({"section_page", "course_page_text"})
_DATES = frozenset({"activity_dates", "section_page", "course_page_text"})


def code_of(exc) -> ErrorCode:
    if isinstance(exc, NetError):
        return ErrorCode.NET_TIMEOUT if exc.kind == "timeout" else ErrorCode.NET_ERROR
    if isinstance(exc, ResponseTooLarge):
        return ErrorCode.RESPONSE_TOO_LARGE
    return exc.error


class Skips:
    """The skipped elements of one course in this run; `log=False` only collects (a second pass over the same text)."""

    def __init__(self, environment, course: int, *, log: bool = True):
        self.u, self.course, self.log = environment, course, log
        self.first: ErrorCode | None = None  # first cause outside the announcements: the course area (§3.5)
        self.announcements: ErrorCode | None = None
        self.activities: set[int] = set()  # activities whose page was not read in this run
        self.course_page = False  # a part of the course or a section page is missing: its instructions.md stays
        self.dates = False  # date lines are missing: the course events are incomplete
        self.not_loaded = 0  # `pluginfile` links of components that P7 does not allow (§6.4)

    def skip(self, element: str, exc, cmid: int | None = None) -> None:
        """Records the element and logs it; the exceptions of §3.4 (secrets, lost session, run abort) go on."""
        if element not in ELEMENTS:
            raise ValueError(element)
        if isinstance(exc, SecretUnmemorable) or self.u.context.aborted is not None or \
                (isinstance(exc, PandaError) and exc.error == ErrorCode.SESSION_LOST) or \
                not isinstance(exc, ELEMENT_ERRORS):
            raise exc
        code = code_of(exc)
        if self.log:
            self.u.log.event(level="warning", source="panda", step="element_skipped", error=code,
                             ids=[self.course] if cmid is None else [self.course, cmid], comparison=element)
        if element == "announcements":
            self.announcements = self.announcements or code
            return
        self.first = self.first or code
        if element in ("activity_page", "book") and cmid is not None:
            self.activities.add(cmid)
        self.course_page = self.course_page or element in _COURSE_PAGE
        self.dates = self.dates or element in _DATES
