"""Positive P13 proof; A1 requires an independent all-clear from two sources."""

from dataclasses import dataclass, field

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.context import Role
from upb_sync.sources.panda.grades import read_grade_rows
from upb_sync.sources.panda.pages import PandaError


@dataclass(frozen=True)
class RoleProof:
    role: Role
    grades: dict  # cmid -> its P13 rows; a workshop has two (plan field-fixes-2 §3)
    a1: frozenset[int]
    rows: tuple = ()  # every named P13 row (plan readability §4 grade_items)
    # §3.4 Q (D141): attempt IDs per quiz from the P11 reply, ascending; quizzes with a warning are skipped
    attempts: dict = field(default_factory=dict)
    attempts_skipped: frozenset[int] = frozenset()
    attempts_valid: bool = True
    a1_skipped: dict = field(default_factory=dict)  # cmid -> failed part of A1, for the log (D460)


def _is_id(value) -> bool:
    return type(value) is int and value > 0


def _attempts(payload, quizzes, requested):
    """Attempt IDs per requested quiz and the quizzes with a warning; ValueError for an invalid reply (§3.4 Q):
    no object, a type error, or an instance that was not requested or comes twice."""
    if not isinstance(payload, dict) or not isinstance(payload.get('instances'), list) \
            or not isinstance(payload.get('warnings'), list):
        raise ValueError
    attempts, seen = {}, set()
    for instance in payload['instances']:
        if not isinstance(instance, dict) or not _is_id(instance.get('id')) or instance['id'] in seen \
                or instance['id'] not in requested \
                or not isinstance(instance.get('updates'), list):
            raise ValueError
        seen.add(instance['id'])
        for update in instance['updates']:
            if not isinstance(update, dict) or not isinstance(update.get('name'), str):
                raise ValueError
            if update['name'] == 'attempts' and instance['id'] in quizzes:
                ids = update.get('itemids', [])
                if not isinstance(ids, list) or not all(_is_id(i) for i in ids) or len(set(ids)) != len(ids):
                    raise ValueError
                attempts[instance['id']] = tuple(sorted(ids))
    skipped = set()
    for warning in payload['warnings']:
        if not isinstance(warning, dict):
            raise ValueError
        if warning.get('item') == 'module' and warning.get('itemid') in quizzes:
            skipped.add(warning['itemid'])
    return {c: ids for c, ids in attempts.items() if c not in skipped}, frozenset(skipped)


def check_role(session, structure):
    course = structure.course
    # plan moodle-coverage §8: the sections of the course may be loaded by P4 as section pages
    session.u.context.set_structure(course, structure.module, [t.id for t in structure.topics])
    cmids = {i for i, type in structure.module.items() if type in ('quiz', 'assign')}
    teaching = structure.editmode
    checked, warnings = {}, True
    quizzes = {i for i in cmids if structure.module[i] == 'quiz'}
    attempts, skipped, attempts_valid = {}, frozenset(), True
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
        try:
            attempts, skipped = _attempts(payload, quizzes, cmids)
        except ValueError:
            attempts, skipped, attempts_valid = {}, frozenset(), False
        for cmid, ids in attempts.items():
            session.u.context.remember_attempts(course, cmid, ids)
    grades, rows = {}, ()
    role = Role.TEACHING if teaching else Role.UNCLEAR
    try:
        soup = session.page(f'/grade/report/user/index.php?id={course}', 'grade', course=course)
        if soup.select_one('div.zero-state, div.user-navigation, form.editmode-switch-form'):
            role = Role.TEACHING
        elif not teaching and soup.select_one('table.user-grade'):
            rows = read_grade_rows(soup, structure.module)
            for r in rows:
                if r.cmid is not None:
                    grades.setdefault(r.cmid, []).append(r)
            role = Role.STUDENT
    except PandaError as exc:
        if exc.error == ErrorCode.SESSION_LOST:
            raise
    session.u.context.set_role(course, role)
    a1_skipped = _a1_skipped(structure, grades, checked, warnings) if role == Role.STUDENT else {}
    a1 = frozenset(i for i, type in structure.module.items()
                   if role == Role.STUDENT and type == 'assign' and i not in a1_skipped)
    return RoleProof(role, grades, a1, rows, attempts, skipped, attempts_valid, a1_skipped)


def _a1_skipped(structure, grades, checked, warnings):
    """The first failed part of A1 (§3.4) per assignment; an assignment without an entry meets A1."""
    result = {}
    for i, type in structure.module.items():
        if type != 'assign':
            continue
        if i not in grades:
            result[i] = 'grade_row_missing'
        elif not all(x.ungraded for x in grades[i]):
            result[i] = 'graded'
        elif warnings or i not in checked:
            result[i] = 'updates_unknown'
        elif 'grades' in checked[i]:
            result[i] = 'grade_record'
    return result
