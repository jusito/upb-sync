import pytest

from helpers.panda_routes import page, ajax_calls
from upb_sync_core.net.context import Role
from upb_sync.sources.panda.role import check_role
from upb_sync.sources.panda.session import Session
from upb_sync.sources.panda.structure import structure_of


def unparsed(kurs=980011):
    return {'course': {'id': str(kurs), 'sectionlist': ['9700001'], 'editmode': False},
            'section': [{'id': '9700001', 'title': 'Abschnitt', 'visible': True, 'cmlist': ['9900001']}],
            'cm': [{'id': '9900001', 'name': 'Aufgabe', 'module': 'assign', 'sectionid': '9700001', 'uservisible': True}]}


def grade(val='-', extra=''):
    return page('grade', 980011, content=f'{extra}<table class="user-grade"><tr><th class="column-itemname" id="row_501_77"><a href="https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001">Aufgabe</a></th><td class="column-grade">{val}</td><td class="column-feedback">Beispiel</td></tr></table>')


@pytest.mark.parametrize('signal,expected,a1', [
    ('studierend', Role.STUDENT, True), ('usergrades', Role.TEACHING, False),
    ('user-navigation', Role.TEACHING, False), ('zero-state', Role.TEACHING, False),
    ('editmode', Role.TEACHING, False), ('fehler', Role.UNCLEAR, False),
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
    if signal == 'fehler':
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
