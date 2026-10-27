"""Quellidentität; Anzeigenamen sind ausschließlich bei vorläufigen Prüfungen Teil der ID."""

import re
import unicodedata

_SEMESTER = r'(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})'
_TYPEN = ('abgabe', 'oeffnet', 'schliesst', 'cutoff', 'start', 'pruefung',
          'veranstaltung', 'anmeldung', 'abmeldung', 'vorlesungszeit', 'semester',
          'sonstiges', 'beurteilung-oeffnet', 'beurteilung-schliesst', 'vorlesungsfrei')


def _text(wert):
    if not isinstance(wert, str) or not wert.strip() or ':' in wert \
            or any(unicodedata.category(c).startswith('C') for c in wert):
        raise ValueError('ID-Freitext')
    return wert


def _zahl(wert):
    if type(wert) is not int or not 0 < wert < 10**18:
        raise ValueError('ID-Zahl')
    return str(wert)


def _semester(wert):
    if not isinstance(wert, str) or not re.fullmatch(_SEMESTER, wert):
        raise ValueError('Semester')
    return wert


def panda_event(eventid):
    return 'panda:event:' + _zahl(eventid)


def panda_cm(cmid, typ):
    if typ not in _TYPEN:
        raise ValueError('Termintyp')
    return f'panda:cm:{_zahl(cmid)}:{typ}'


def paul_sitzung(uid):
    return 'paul:sitzung:' + _text(uid)


def paul_pruefung(pruefungs_id):
    return 'paul:pruefung:' + _text(pruefungs_id)


def paul_pruefung_vorlaeufig(lv_nummer, bezeichnung):
    return f'paul:pruefung:{_text(lv_nummer)}:{_text(bezeichnung)}'


def uni_web(semester, zeile):
    return f'uni-web:{_semester(semester)}:{_text(zeile)}'


def regel(semester, regel_id, pruefung=None):
    result = f'regeln:{_semester(semester)}:{_text(regel_id)}'
    if pruefung is not None:
        if not isinstance(pruefung, str) or len(pruefung.split(':')) > 2:
            raise ValueError('Prüfungs-ID')
        result += ':' + ':'.join(_text(x) for x in pruefung.split(':'))
    return result


def pruefe(id, quelle):
    if not isinstance(id, str):
        raise ValueError('ID')
    teile = id.split(':')
    try:
        if teile[0] != quelle:
            raise ValueError('Quelle')
        if quelle == 'panda' and len(teile) == 3 and teile[1] == 'event':
            erwartung = panda_event(int(teile[2]))
        elif quelle == 'panda' and len(teile) == 4 and teile[1] == 'cm':
            erwartung = panda_cm(int(teile[2]), teile[3])
        elif quelle == 'paul' and len(teile) == 3 and teile[1] == 'sitzung':
            erwartung = paul_sitzung(teile[2])
        elif quelle == 'paul' and teile[1] == 'pruefung' and len(teile) in (3, 4):
            erwartung = paul_pruefung(teile[2]) if len(teile) == 3 else paul_pruefung_vorlaeufig(*teile[2:])
        elif quelle == 'uni-web' and len(teile) == 3:
            erwartung = uni_web(*teile[1:])
        elif quelle == 'regeln' and 3 <= len(teile) <= 5:
            erwartung = regel(teile[1], teile[2], ':'.join(teile[3:]) if len(teile) > 3 else None)
        else:
            raise ValueError('ID-Muster')
        if erwartung != id:
            raise ValueError('ID-Form')
    except (IndexError, TypeError) as exc:
        raise ValueError('ID-Muster') from exc
