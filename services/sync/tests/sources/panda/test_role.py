import pytest

from helpers.panda_routes import page, ajax_calls
from upb_sync_core.net.context import Role
from upb_sync.sources.panda.role import check_role
from upb_sync.sources.panda.session import Session
from upb_sync.sources.panda.structure import structure_of


def unparsed(course=980011):
    return {'course': {'id': str(course), 'sectionlist': ['9700001'], 'editmode': False},
            'section': [{'id': '9700001', 'title': 'Abschnitt', 'visible': True, 'cmlist': ['9900001']}],
            'cm': [{'id': '9900001', 'name': 'Aufgabe', 'module': 'assign', 'sectionid': '9700001', 'uservisible': True}]}


def grade(val='-', extra=''):
    return page('grade', 980011, content=f'{extra}<table class="user-grade"><tr><th class="column-itemname" id="row_501_77"><a href="https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001">Aufgabe</a></th><td class="column-grade">{val}</td><td class="column-feedback">Beispiel</td></tr></table>')


@pytest.mark.parametrize('signal,expected,a1', [
    ('student', Role.STUDENT, True), ('usergrades', Role.TEACHING, False),
    ('user-navigation', Role.TEACHING, False), ('zero-state', Role.TEACHING, False),
    ('editmode', Role.TEACHING, False), ('error', Role.UNCLEAR, False),
    ('fremder_kurs', Role.UNCLEAR, False), ('bewertet', Role.STUDENT, False),
    ('grades', Role.STUDENT, False), ('warning', Role.STUDENT, False),
    ('fehlende_instanz', Role.STUDENT, False),
    ('usergrades_ohne_warnungen', Role.TEACHING, False),
])
def test_positive_role_and_strict_a1(panda, net, signal, expected, a1):
    u, r = panda
    raw = unparsed()
    raw['course']['editmode'] = signal == 'editmode'
    updates = [{'name': 'usergrades' if signal=='usergrades_ohne_warnungen' else signal, 'itemids': []}] if signal in ('usergrades', 'grades', 'usergrades_ohne_warnungen') else []
    r.functions['core_course_check_updates'] = {'instances': [] if signal == 'fehlende_instanz' else [{'id': 9900001, 'updates': updates}],
                                              'warnings': [{'item': 'module', 'itemid': 9900001, 'warningcode': 'nonuservisible'}] if signal == 'warning' else []}
    if signal == 'usergrades_ohne_warnungen':
        del r.functions['core_course_check_updates']['warnings']
    html = grade('10' if signal == 'bewertet' else '-', f'<div class="{signal}"></div>' if signal in ('user-navigation', 'zero-state') else '')
    if signal == 'error':
        html = page('grade', 980011, content='Zugriff verweigert')
    if signal == 'fremder_kurs':
        html = html.replace('course-980011', 'course-980012')
    r.get('/grade/report/user/index.php', html)
    s = Session(u)
    s.login()
    result = check_role(s, structure_of(raw, 980011))
    assert result.role == expected
    assert (9900001 in result.a1) == a1
    assert u.context.role(980011) == expected
    assert all(a['args'].get('filter') == ['configuration'] for a in ajax_calls(net.server) if a['methodname'] == 'core_course_check_updates')
    assert sum(a.path.startswith('/grade/report/user/index.php') for a in net.server.requests) == 1
    assert not any(a.path.startswith('/course/') or a.path.startswith('/mod/') for a in net.server.requests)


def _quizzes():
    raw = unparsed()
    raw['section'][0]['cmlist'] += ['9900002', '9900003', '9900004']
    raw['cm'] += [{'id': str(i), 'name': f'Test {i}', 'module': 'quiz', 'sectionid': '9700001', 'uservisible': True}
                  for i in (9900002, 9900003, 9900004)]
    return raw


@pytest.mark.parametrize('case', ['valid', 'not_object', 'itemids_type', 'itemid_bool', 'duplicate_id', 'foreign_id',
                                  'warnings_type', 'updates_type', 'foreign_id_no_attempts'])
def test_attempt_ids_per_quiz_instance(panda, net, case):
    """QS4, §3.4 Q: attempt IDs per quiz from the P11 reply; a warning skips only its quiz; a missing quiz has none;
    an invalid reply gives no attempt at all."""
    u, r = panda
    reply = {'instances': [
        {'contextlevel': 'module', 'id': 9900002, 'updates': [{'name': 'attempts', 'itemids': [811, 805]},
                                                               {'name': 'grades', 'itemids': [7]}]},
        {'contextlevel': 'module', 'id': 9900003, 'updates': [{'name': 'attempts', 'itemids': [812]}]}],
        'warnings': [{'item': 'module', 'itemid': 9900003, 'warningcode': 'nonuservisible', 'message': 'x'}]}
    if case == 'not_object':
        reply = [reply]
    elif case == 'itemids_type':
        reply['instances'][0]['updates'][0]['itemids'] = ['811']
    elif case == 'itemid_bool':
        reply['instances'][0]['updates'][0]['itemids'] = [True]
    elif case == 'duplicate_id':
        reply['instances'].append({'id': 9900002, 'updates': []})
    elif case == 'foreign_id':
        reply['instances'].append({'id': 9900099, 'updates': [{'name': 'attempts', 'itemids': [900]}]})
    elif case == 'warnings_type':
        reply['warnings'] = {'item': 'module'}
    elif case == 'foreign_id_no_attempts':  # review round 1, F8: a foreign instance makes the reply invalid
        reply['instances'] = [{'contextlevel': 'module', 'id': 9900099, 'updates': [{'name': 'configuration'}]}]
        reply['warnings'] = []
    elif case == 'updates_type':
        reply['instances'][1]['updates'] = {'name': 'attempts'}
    r.functions['core_course_check_updates'] = reply
    r.get('/grade/report/user/index.php', grade())
    s = Session(u)
    s.login()
    result = check_role(s, structure_of(_quizzes(), 980011))
    if case == 'valid':
        assert result.attempts == {9900002: (805, 811)}
        assert result.attempts_skipped == frozenset({9900003})
        assert result.attempts_valid
        assert u.context.attempt_known(980011, 9900002, 805) and u.context.attempt_known(980011, 9900002, 811)
        assert not u.context.attempt_known(980011, 9900003, 812)  # warning: this quiz only is skipped
        assert not u.context.attempt_known(980011, 9900004, 805)  # neither in instances nor in warnings
    else:
        assert not result.attempts_valid and result.attempts == {}
        assert not any(u.context.attempt_known(980011, c, a) for c in (9900002, 9900003, 9900099)
                       for a in (805, 811, 812, 900))
    assert not any('/mod/quiz/' in a.path for a in net.server.requests)


def test_workshop_with_two_grade_items_is_student_field_fixes_2(panda, net):
    """Plan field-fixes-2 §3 (course 72242): two P13 rows of one workshop make the role `student`, not unclear."""
    u, r = panda
    raw = unparsed()
    raw['section'][0]['cmlist'] += ['9900020']
    raw['cm'].append({'id': '9900020', 'name': 'Final Paper', 'module': 'workshop', 'sectionid': '9700001',
                      'uservisible': True})
    r.functions['core_course_check_updates'] = {'instances': [{'id': 9900001, 'updates': []}], 'warnings': []}
    rows = ''.join(f'<tr><th class="column-itemname" id="row_{item}_77"><a href="https://panda.uni-paderborn.de/mod/'
                   f'workshop/view.php?id=9900020">Final Paper ({kind})</a></th><td class="column-grade">-</td></tr>'
                   for item, kind in ((502, 'Einreichung'), (503, 'Beurteilung')))
    r.get('/grade/report/user/index.php', grade().replace('</table>', rows + '</table>'))
    s = Session(u)
    s.login()
    result = check_role(s, structure_of(raw, 980011))
    assert result.role == Role.STUDENT and u.context.role(980011) == Role.STUDENT
    assert [x.key for x in result.rows if x.cmid == 9900020] == ['item-502', 'item-503']
    assert 9900001 in result.a1
