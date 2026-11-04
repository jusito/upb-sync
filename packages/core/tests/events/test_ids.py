import pytest

from upb_sync_core.events import ids


def test_ids_all_sources():
    assert ids.panda_event(9000001) == 'panda:event:9000001'
    assert ids.panda_cm(9900001, 'abgabe') == 'panda:cm:9900001:abgabe'
    assert ids.paul_session('999000000000001') == 'paul:sitzung:999000000000001'
    assert ids.paul_exam('42') == 'paul:pruefung:42'
    assert ids.paul_exam_provisional('L.999.00001', 'Klausur') == 'paul:pruefung:L.999.00001:Klausur'
    assert ids.uni_web('WS2026-27', 'vorlesungszeit') == 'uni-web:WS2026-27:vorlesungszeit'
    assert ids.rule('WS2026-27', 'abmeldung', 'L.999.00001:Klausur') == 'regeln:WS2026-27:abmeldung:L.999.00001:Klausur'


@pytest.mark.parametrize('fn,args', [(ids.panda_event,(True,)),(ids.panda_event,(-1,)),
    (ids.panda_cm,(1,'x:y')),(ids.paul_session,('a:b',)),(ids.paul_exam,('a\nb',)),
    (ids.paul_exam_provisional,('L.1','a:b')),(ids.uni_web,('../x','a')),
    (ids.rule,('SS2027','a','x:y:z'))])
def test_invalid_free_texts(fn,args):
    with pytest.raises(ValueError):
        fn(*args)


@pytest.mark.parametrize('id,quelle', [('panda:event:1','paul'),('panda:event:1:2','panda'),
    ('panda:cm:1:erfunden','panda'),('paul:sitzung:','paul'),('regeln:SS2027:a:b:c:d','regeln')])
def test_check_patterns(id,quelle):
    with pytest.raises(ValueError):
        ids.check(id,quelle)
