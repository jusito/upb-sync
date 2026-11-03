"""Quellidentität; Anzeigenamen sind ausschließlich bei vorläufigen Prüfungen Teil der ID."""

import re
import unicodedata

_SEMESTER = r'(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})'
_TYPES = ('abgabe', 'oeffnet', 'schliesst', 'cutoff', 'start', 'pruefung',
          'veranstaltung', 'anmeldung', 'abmeldung', 'vorlesungszeit', 'semester',
          'sonstiges', 'beurteilung-oeffnet', 'beurteilung-schliesst', 'vorlesungsfrei')


def _text(val):
    if not isinstance(val, str) or not val.strip() or ':' in val \
            or any(unicodedata.category(c).startswith('C') for c in val):
        raise ValueError('ID-Freitext')
    return val


def _number(val):
    if type(val) is not int or not 0 < val < 10**18:
        raise ValueError('ID-Zahl')
    return str(val)


def _semester(val):
    if not isinstance(val, str) or not re.fullmatch(_SEMESTER, val):
        raise ValueError('Semester')
    return val


def panda_event(eventid):
    return 'panda:event:' + _number(eventid)


def panda_cm(cmid, typ):
    if typ not in _TYPES:
        raise ValueError('Termintyp')
    return f'panda:cm:{_number(cmid)}:{typ}'


def paul_session(uid):
    return 'paul:sitzung:' + _text(uid)


def paul_exam(exam_id):
    return 'paul:pruefung:' + _text(exam_id)


def paul_exam_provisional(lv_nummer, label):
    return f'paul:pruefung:{_text(lv_nummer)}:{_text(label)}'


def uni_web(semester, line):
    return f'uni-web:{_semester(semester)}:{_text(line)}'


def rule(semester, rule_id, exam=None):
    result = f'regeln:{_semester(semester)}:{_text(rule_id)}'
    if exam is not None:
        if not isinstance(exam, str) or len(exam.split(':')) > 2:
            raise ValueError('Prüfungs-ID')
        result += ':' + ':'.join(_text(x) for x in exam.split(':'))
    return result


def check(id, quelle):
    if not isinstance(id, str):
        raise ValueError('ID')
    teile = id.split(':')
    try:
        if teile[0] != quelle:
            raise ValueError('Quelle')
        if quelle == 'panda' and len(teile) == 3 and teile[1] == 'event':
            expectation = panda_event(int(teile[2]))
        elif quelle == 'panda' and len(teile) == 4 and teile[1] == 'cm':
            expectation = panda_cm(int(teile[2]), teile[3])
        elif quelle == 'paul' and len(teile) == 3 and teile[1] == 'sitzung':
            expectation = paul_session(teile[2])
        elif quelle == 'paul' and teile[1] == 'pruefung' and len(teile) in (3, 4):
            expectation = paul_exam(teile[2]) if len(teile) == 3 else paul_exam_provisional(*teile[2:])
        elif quelle == 'uni-web' and len(teile) == 3:
            expectation = uni_web(*teile[1:])
        elif quelle == 'regeln' and 3 <= len(teile) <= 5:
            expectation = rule(teile[1], teile[2], ':'.join(teile[3:]) if len(teile) > 3 else None)
        else:
            raise ValueError('ID-Muster')
        if expectation != id:
            raise ValueError('ID-Form')
    except (IndexError, TypeError) as exc:
        raise ValueError('ID-Muster') from exc
