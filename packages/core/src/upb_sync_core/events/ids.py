"""Source identity; display names are part of the ID only for provisional exams."""

import hashlib
import re
import unicodedata

_SEMESTER = r'(?:WS[0-9]{4}-[0-9]{2}|SS[0-9]{4})'
_TYPES = ('submission', 'opens', 'closes', 'cutoff', 'start', 'exam',
          'course-event', 'registration', 'deregistration', 'lecture-period', 'semester',
          'other', 'grading-opens', 'grading-closes', 'lecture-free')


def _text(val):
    if not isinstance(val, str) or not val.strip() or ':' in val \
            or any(unicodedata.category(c).startswith('C') for c in val):
        raise ValueError('ID free text')
    return val


def _number(val):
    if type(val) is not int or not 0 < val < 10**18:
        raise ValueError('ID number')
    return str(val)


def _semester(val):
    if not isinstance(val, str) or not re.fullmatch(_SEMESTER, val):
        raise ValueError('Semester')
    return val


def panda_event(eventid):
    return 'panda:event:' + _number(eventid)


def panda_cm(cmid, type):
    if type not in _TYPES:
        raise ValueError('event type')
    return f'panda:cm:{_number(cmid)}:{type}'


def paul_session(uid):
    """Old ID from an ICS UID: still readable (`check`), no longer produced (plan paul-timetable-fallback D560)."""
    if re.match(_SESSION_RESERVED, uid if isinstance(uid, str) else ''):
        raise ValueError('reserved session key')
    return 'paul:session:' + _text(uid)


# D560: ICS export and month view build the same key from start minute and normalised title.
_SESSION_RESERVED = r'[0-9]{8}T'
_SESSION_KEY = r'[0-9]{8}T[0-9]{4}-[0-9a-f]{16}(?:~(?:[2-9]|[1-9][0-9]+))?'


def session_title(title):
    """Title normalisation of both paths: NFC, every whitespace run (also NBSP) one space, trimmed."""
    if not isinstance(title, str):
        raise ValueError('title')
    return ' '.join(unicodedata.normalize('NFC', title).split())


def paul_session_base(begin, title):
    """Key without duplicate suffix: local start to the minute and the first 16 hex of SHA-256 of the title."""
    title = session_title(title)
    if not title:
        raise ValueError('title')
    return begin.strftime('%Y%m%dT%H%M') + '-' + hashlib.sha256(title.encode()).hexdigest()[:16]


def paul_session_key(begin, title, n=None):
    if n is not None and (type(n) is not int or n < 2):
        raise ValueError('duplicate number')
    return 'paul:session:' + paul_session_base(begin, title) + ('' if n is None else f'~{n}')


def paul_exam(exam_id):
    return 'paul:exam:' + _text(exam_id)


def paul_exam_provisional(paul_course_number, label):
    return f'paul:exam:{_text(paul_course_number)}:{_text(label)}'


def uni_web(semester, line):
    return f'uni-web:{_semester(semester)}:{_text(line)}'


def rule(semester, rule_id, exam=None):
    result = f'rules:{_semester(semester)}:{_text(rule_id)}'
    if exam is not None:
        if not isinstance(exam, str) or len(exam.split(':')) > 2:
            raise ValueError('exam ID')
        result += ':' + ':'.join(_text(x) for x in exam.split(':'))
    return result


def check(id, source):
    if not isinstance(id, str):
        raise ValueError('ID')
    parts = id.split(':')
    try:
        if parts[0] != source:
            raise ValueError('source')
        if source == 'panda' and len(parts) == 3 and parts[1] == 'event':
            expectation = panda_event(int(parts[2]))
        elif source == 'panda' and len(parts) == 4 and parts[1] == 'cm':
            expectation = panda_cm(int(parts[2]), parts[3])
        elif source == 'paul' and len(parts) == 3 and parts[1] == 'session':
            if re.match(_SESSION_RESERVED, parts[2]):
                if not re.fullmatch(_SESSION_KEY, parts[2]):
                    raise ValueError('session key')
                expectation = id
            else:
                expectation = paul_session(parts[2])
        elif source == 'paul' and parts[1] == 'exam' and len(parts) in (3, 4):
            expectation = paul_exam(parts[2]) if len(parts) == 3 else paul_exam_provisional(*parts[2:])
        elif source == 'uni-web' and len(parts) == 3:
            expectation = uni_web(*parts[1:])
        elif source == 'rules' and 3 <= len(parts) <= 5:
            expectation = rule(parts[1], parts[2], ':'.join(parts[3:]) if len(parts) > 3 else None)
        else:
            raise ValueError('ID pattern')
        if expectation != id:
            raise ValueError('ID form')
    except (IndexError, TypeError) as exc:
        raise ValueError('ID pattern') from exc
