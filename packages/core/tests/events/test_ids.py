import pytest

from upb_sync_core.events import ids


def test_ids_all_sources():
    assert ids.panda_event(9000001) == 'panda:event:9000001'
    assert ids.panda_cm(9900001, 'submission') == 'panda:cm:9900001:submission'
    assert ids.paul_session('999000000000001') == 'paul:session:999000000000001'
    assert ids.paul_exam('42') == 'paul:exam:42'
    assert ids.paul_exam_provisional('L.999.00001', 'Klausur') == 'paul:exam:L.999.00001:Klausur'
    assert ids.uni_web('WS2026-27', 'lecture-period') == 'uni-web:WS2026-27:lecture-period'
    assert ids.rule('WS2026-27', 'abmeldung', 'L.999.00001:Klausur') == 'rules:WS2026-27:abmeldung:L.999.00001:Klausur'


@pytest.mark.parametrize('fn,args', [(ids.panda_event,(True,)),(ids.panda_event,(-1,)),
    (ids.panda_cm,(1,'x:y')),(ids.paul_session,('a:b',)),(ids.paul_exam,('a\nb',)),
    (ids.paul_exam_provisional,('L.1','a:b')),(ids.uni_web,('../x','a')),
    (ids.rule,('SS2027','a','x:y:z'))])
def test_invalid_free_texts(fn,args):
    with pytest.raises(ValueError):
        fn(*args)


@pytest.mark.parametrize('id,source', [('panda:event:1','paul'),('panda:event:1:2','panda'),
    ('panda:cm:1:erfunden','panda'),('paul:session:','paul'),('rules:SS2027:a:b:c:d','rules')])
def test_check_patterns(id,source):
    with pytest.raises(ValueError):
        ids.check(id,source)


# Plan paul-timetable-fallback D560: content key shared by the ICS export and the month view
def test_paul_session_key_form_and_normalisation():
    from datetime import datetime
    import hashlib
    begin = datetime(2026, 11, 2, 8, 0, 30)
    h = hashlib.sha256('Kurs A'.encode()).hexdigest()[:16]
    assert ids.paul_session_key(begin, 'Kurs A') == f'paul:session:20261102T0800-{h}'
    assert ids.paul_session_key(begin, 'Kurs A', 2) == f'paul:session:20261102T0800-{h}~2'
    assert ids.session_title(' Kurs  A\n') == 'Kurs A'
    assert ids.session_title('Café') == 'Café'
    assert ids.paul_session_key(begin, ' Kurs  A ') == ids.paul_session_key(begin, 'Kurs A')
    for n in (0, 1, -1, True):
        with pytest.raises(ValueError):
            ids.paul_session_key(begin, 'Kurs A', n)
    with pytest.raises(ValueError):
        ids.paul_session_key(begin, '  ')


@pytest.mark.parametrize('id', ['paul:session:20261102T0800-0123456789abcdef', 'paul:session:20261102T0800-0123456789abcdef~2',
    'paul:session:20261102T0800-0123456789abcdef~12', 'paul:session:999000000000001', 'paul:session:abc'])
def test_check_paul_session_new_and_old(id):
    ids.check(id, 'paul')


@pytest.mark.parametrize('id', ['paul:session:20261102T0800-0123456789abcdef~1', 'paul:session:20261102T0800-0123456789ABCDEF',
    'paul:session:20261102T08-0123456789abcdef', 'paul:session:20261102T0800-0123456789abcde',
    'paul:session:20261102T0800-0123456789abcdef~02', 'paul:session:20261102T0800:0123456789abcdef',
    'paul:session:20261102Tx'])
def test_check_paul_session_reserved_form_strict(id):
    with pytest.raises(ValueError):
        ids.check(id, 'paul')
