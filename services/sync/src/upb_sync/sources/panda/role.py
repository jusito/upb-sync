"""Positive P13 proof; A1 requires an independent all-clear from two sources."""

from dataclasses import dataclass

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.context import Role
from upb_sync.sources.panda.grades import read_grade_rows
from upb_sync.sources.panda.pages import PandaError


@dataclass(frozen=True)
class RoleProof:
    role: Role
    grades: dict
    a1: frozenset[int]
    rows: tuple = ()  # every named P13 row (plan readability §4 grade_items)


def check_role(session, structure):
    course = structure.course
    for cmid, type in structure.module.items():
        session.u.context.assign_cm(cmid, course, type)
    cmids = {i for i, type in structure.module.items() if type in ('quiz', 'assign')}
    teaching = structure.editmode
    checked, warnings = {}, True
    if cmids:
        (payload,) = session.ajax([('core_course_check_updates', {
            'courseid': course, 'tocheck': [{'contextlevel': 'module', 'id': i, 'since': 0} for i in sorted(cmids)],
            'filter': ['configuration']})])
        try:
            warnings = not isinstance(payload.get('warnings'), list) or bool(payload['warnings'])
            for instance in payload['instances']:
                cmid = int(instance['id'])
                if cmid not in cmids or cmid in checked:
                    raise ValueError
                names = {u['name'] for u in instance['updates']}
                teaching = teaching or any(n.startswith('user') for n in names)
                checked[cmid] = names
        except (ValueError, KeyError, TypeError, AttributeError):
            warnings = True
            checked = {}
    grades, rows = {}, ()
    role = Role.TEACHING if teaching else Role.UNCLEAR
    try:
        soup = session.page(f'/grade/report/user/index.php?id={course}', 'grade', course=course)
        if soup.select_one('div.zero-state, div.user-navigation, form.editmode-switch-form'):
            role = Role.TEACHING
        elif not teaching and soup.select_one('table.user-grade'):
            rows = read_grade_rows(soup, structure.module)
            grades = {r.cmid: r for r in rows if r.cmid is not None}
            role = Role.STUDENT
    except PandaError as exc:
        if exc.error == ErrorCode.SESSION_LOST:
            raise
    session.u.context.set_role(course, role)
    a1 = frozenset(i for i, b in grades.items() if role == Role.STUDENT and not warnings and
                   structure.module[i] == 'assign' and b.ungraded and i in checked and 'grades' not in checked[i])
    return RoleProof(role, grades, a1, rows)
