"""Positiver P13-Nachweis; A1 verlangt unabhängige Entwarnung aus zwei Quellen."""

from dataclasses import dataclass

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.netz.kontext import Rolle
from panda_sync.quellen.panda.bewertungen import lese_bewertungen
from panda_sync.quellen.panda.seiten import PandaFehler


@dataclass(frozen=True)
class RollenNachweis:
    rolle: Rolle
    bewertungen: dict
    a1: frozenset[int]


def pruefe_rolle(sitzung, struktur):
    kurs = struktur.kurs
    for cmid, typ in struktur.module.items():
        sitzung.u.kontext.ordne_cm_zu(cmid, kurs, typ)
    cmids = {i for i, typ in struktur.module.items() if typ in ('quiz', 'assign')}
    lehrend = struktur.editmode
    geprueft, warnungen = {}, True
    if cmids:
        (daten,) = sitzung.ajax([('core_course_check_updates', {
            'courseid': kurs, 'tocheck': [{'contextlevel': 'module', 'id': i, 'since': 0} for i in sorted(cmids)],
            'filter': ['configuration']})])
        try:
            warnungen = not isinstance(daten.get('warnings'), list) or bool(daten['warnings'])
            for instance in daten['instances']:
                cmid = int(instance['id'])
                if cmid not in cmids or cmid in geprueft:
                    raise ValueError
                namen = {u['name'] for u in instance['updates']}
                lehrend = lehrend or any(n.startswith('user') for n in namen)
                geprueft[cmid] = namen
        except (ValueError, KeyError, TypeError, AttributeError):
            warnungen = True
            geprueft = {}
    bewertungen = {}
    rolle = Rolle.LEHREND if lehrend else Rolle.UNKLAR
    try:
        soup = sitzung.seite(f'/grade/report/user/index.php?id={kurs}', 'grade', kurs=kurs)
        if soup.select_one('div.zero-state, div.user-navigation, form.editmode-switch-form'):
            rolle = Rolle.LEHREND
        elif not lehrend and soup.select_one('table.user-grade'):
            bewertungen = lese_bewertungen(soup, struktur.module)
            rolle = Rolle.STUDIEREND
    except PandaFehler as exc:
        if exc.fehler == Fehler.SITZUNG_VERLOREN:
            raise
    sitzung.u.kontext.setze_rolle(kurs, rolle)
    a1 = frozenset(i for i, b in bewertungen.items() if rolle == Rolle.STUDIEREND and not warnungen and
                   struktur.module[i] == 'assign' and b.unbewertet and i in geprueft and 'grades' not in geprueft[i])
    return RollenNachweis(rolle, bewertungen, a1)
