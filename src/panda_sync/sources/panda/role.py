"""Positiver P13-Nachweis; A1 verlangt unabhängige Entwarnung aus zwei Quellen."""

from dataclasses import dataclass

from panda_sync.output.errors import ErrorCode
from panda_sync.net.context import Role
from panda_sync.sources.panda.grades import read_grades
from panda_sync.sources.panda.pages import PandaError


@dataclass(frozen=True)
class RoleProof:
    role: Role
    grades: dict
    a1: frozenset[int]


def check_role(session, structure):
    kurs = structure.kurs
    for cmid, typ in structure.module.items():
        session.u.context.assign_cm(cmid, kurs, typ)
    cmids = {i for i, typ in structure.module.items() if typ in ('quiz', 'assign')}
    teaching = structure.editmode
    checked, warnings = {}, True
    if cmids:
        (payload,) = session.ajax([('core_course_check_updates', {
            'courseid': kurs, 'tocheck': [{'contextlevel': 'module', 'id': i, 'since': 0} for i in sorted(cmids)],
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
    grades = {}
    role = Role.TEACHING if teaching else Role.UNCLEAR
    try:
        soup = session.page(f'/grade/report/user/index.php?id={kurs}', 'grade', kurs=kurs)
        if soup.select_one('div.zero-state, div.user-navigation, form.editmode-switch-form'):
            role = Role.TEACHING
        elif not teaching and soup.select_one('table.user-grade'):
            grades = read_grades(soup, structure.module)
            role = Role.STUDENT
    except PandaError as exc:
        if exc.error == ErrorCode.SESSION_LOST:
            raise
    session.u.context.set_role(kurs, role)
    a1 = frozenset(i for i, b in grades.items() if role == Role.STUDENT and not warnings and
                   structure.module[i] == 'assign' and b.ungraded and i in checked and 'grades' not in checked[i])
    return RoleProof(role, grades, a1)
