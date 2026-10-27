import pytest

from panda_sync.termine import ids


def test_ids_aller_quellen():
    assert ids.panda_event(9000001) == 'panda:event:9000001'
    assert ids.panda_cm(9900001, 'abgabe') == 'panda:cm:9900001:abgabe'
    assert ids.paul_sitzung('999000000000001') == 'paul:sitzung:999000000000001'
    assert ids.paul_pruefung('42') == 'paul:pruefung:42'
    assert ids.paul_pruefung_vorlaeufig('L.999.00001', 'Klausur') == 'paul:pruefung:L.999.00001:Klausur'
    assert ids.uni_web('WS2026-27', 'vorlesungszeit') == 'uni-web:WS2026-27:vorlesungszeit'
    assert ids.regel('WS2026-27', 'abmeldung', 'L.999.00001:Klausur') == 'regeln:WS2026-27:abmeldung:L.999.00001:Klausur'


@pytest.mark.parametrize('fn,args', [(ids.panda_event,(True,)),(ids.panda_event,(-1,)),
    (ids.panda_cm,(1,'x:y')),(ids.paul_sitzung,('a:b',)),(ids.paul_pruefung,('a\nb',)),
    (ids.paul_pruefung_vorlaeufig,('L.1','a:b')),(ids.uni_web,('../x','a')),
    (ids.regel,('SS2027','a','x:y:z'))])
def test_ungueltige_freitexte(fn,args):
    with pytest.raises(ValueError):
        fn(*args)


@pytest.mark.parametrize('id,quelle', [('panda:event:1','paul'),('panda:event:1:2','panda'),
    ('panda:cm:1:erfunden','panda'),('paul:sitzung:','paul'),('regeln:SS2027:a:b:c:d','regeln')])
def test_pruefmuster(id,quelle):
    with pytest.raises(ValueError):
        ids.pruefe(id,quelle)
