"""Read both timeline views completely; a safety limit is not the end of the list."""

from dataclasses import dataclass, replace

from upb_sync_core.moodle_text import plain_text
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.session import NET_ERROR

TIMELINE = "core_course_get_enrolled_courses_by_timeline_classification"


@dataclass(frozen=True)
class CourseEntry:
    id: int
    shortname: str
    fullname: str
    startdate: int
    inprogress: bool = False


@dataclass(frozen=True)
class CourseList:
    courses: tuple[CourseEntry, ...]
    complete: bool


def read_courses(session):
    courses, running = {}, set()
    complete = True
    for classification in ("allincludinghidden", "inprogress"):
        offset = 0
        try:
            for _ in range(20):
                (data,) = session.ajax([(TIMELINE, {"classification": classification, "limit": 50, "offset": offset})])
                if not isinstance(data["courses"], list):
                    raise ValueError
                if not data["courses"]:
                    break
                for raw in data["courses"]:
                    if type(raw["id"]) is not int or raw["id"] <= 1 or \
                            not isinstance(raw["shortname"], str) or not isinstance(raw["fullname"], str) or \
                            type(raw.get("startdate", 0)) is not int:
                        raise ValueError
                    # D572: both names come through format_string(); the ICS categories are decoded alike
                    course = CourseEntry(raw["id"], plain_text(raw["shortname"]), plain_text(raw["fullname"]),
                                         raw.get("startdate", 0))
                    if course.id in courses and courses[course.id] != course:
                        raise ValueError
                    courses[course.id] = course
                    if classification == "inprogress":
                        running.add(course.id)
                if type(data["nextoffset"]) is not int or data["nextoffset"] <= offset:
                    raise ValueError
                offset = data["nextoffset"]
            else:
                complete = False
        except PandaError as exc:
            if exc.error == ErrorCode.SESSION_LOST:
                raise
            complete = False
        except (*NET_ERROR, ValueError, TypeError, KeyError):
            complete = False
    return CourseList(tuple(replace(k, inprogress=k.id in running) for k in courses.values()), complete)
