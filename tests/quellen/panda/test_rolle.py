import pytest

from hilfen.panda_routen import seite, ajax_aufrufe
from panda_sync.netz.kontext import Rolle
from panda_sync.quellen.panda.rolle import pruefe_rolle
from panda_sync.quellen.panda.sitzung import Sitzung
from panda_sync.quellen.panda.struktur import struktur_von


def roh(kurs=980011):
    return {'course': {'id': str(kurs), 'sectionlist': ['9700001'], 'editmode': False},
            'section': [{'id': '9700001', 'title': 'Abschnitt', 'visible': True, 'cmlist': ['9900001']}],
            'cm': [{'id': '9900001', 'name': 'Aufgabe', 'module': 'assign', 'sectionid': '9700001', 'uservisible': True}]}


def grade(wert='-', zusatz=''):
    return seite('grade', 980011, inhalt=f'{zusatz}<table class="user-grade"><tr><th class="column-itemname"><a href="https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001">Aufgabe</a></th><td class="column-grade">{wert}</td><td class="column-feedback">Beispiel</td></tr></table>')


@pytest.mark.parametrize('signal,erwartet,a1', [
    ('studierend', Rolle.STUDIEREND, True), ('usergrades', Rolle.LEHREND, False),
    ('user-navigation', Rolle.LEHREND, False), ('zero-state', Rolle.LEHREND, False),
    ('editmode', Rolle.LEHREND, False), ('fehler', Rolle.UNKLAR, False),
    ('fremder_kurs', Rolle.UNKLAR, False), ('bewertet', Rolle.STUDIEREND, False),
    ('grades', Rolle.STUDIEREND, False), ('warning', Rolle.STUDIEREND, False),
    ('fehlende_instanz', Rolle.STUDIEREND, False),
    ('usergrades_ohne_warnungen', Rolle.LEHREND, False),
])
def test_positive_rolle_und_strenges_a1(panda, netz, signal, erwartet, a1):
    u, r = panda
    raw = roh()
    raw['course']['editmode'] = signal == 'editmode'
    updates = [{'name': 'usergrades' if signal=='usergrades_ohne_warnungen' else signal, 'itemids': []}] if signal in ('usergrades', 'grades', 'usergrades_ohne_warnungen') else []
    r.funktionen['core_course_check_updates'] = {'instances': [] if signal == 'fehlende_instanz' else [{'id': 9900001, 'updates': updates}],
                                              'warnings': [{'item': 'module', 'itemid': 9900001, 'warningcode': 'nonuservisible'}] if signal == 'warning' else []}
    if signal == 'usergrades_ohne_warnungen':
        del r.funktionen['core_course_check_updates']['warnings']
    html = grade('10' if signal == 'bewertet' else '-', f'<div class="{signal}"></div>' if signal in ('user-navigation', 'zero-state') else '')
    if signal == 'fehler':
        html = seite('grade', 980011, inhalt='Zugriff verweigert')
    if signal == 'fremder_kurs':
        html = html.replace('course-980011', 'course-980012')
    r.get('/grade/report/user/index.php', html)
    s = Sitzung(u)
    s.login()
    result = pruefe_rolle(s, struktur_von(raw, 980011))
    assert result.rolle == erwartet
    assert (9900001 in result.a1) == a1
    assert u.kontext.rolle(980011) == erwartet
    assert all(a['args'].get('filter') == ['configuration'] for a in ajax_aufrufe(netz.server) if a['methodname'] == 'core_course_check_updates')
    assert sum(a.pfad.startswith('/grade/report/user/index.php') for a in netz.server.anfragen) == 1
    assert not any(a.pfad.startswith('/course/') or a.pfad.startswith('/mod/') for a in netz.server.anfragen)
