import pytest

from hilfen.panda_routen import ajax_aufrufe
from panda_sync.quellen.panda.kursliste import lese_kurse
from panda_sync.quellen.panda.sitzung import Sitzung

NAME = "core_course_get_enrolled_courses_by_timeline_classification"


def kurs(id):
    return {"id": id, "shortname": "L.999.00001.WS2627", "fullname": "Kurs", "startdate": 1790805600}


def test_paging_auch_dashboard_verborge_kurse(panda, netz):
    u, r = panda
    gesehen = []

    def timeline(args):
        gesehen.append(args)
        if args['classification'] == 'inprogress':
            return {'courses': [kurs(980011)] if args['offset'] == 0 else [], 'nextoffset': 50}
        return {'courses': [kurs(980011+args['offset']//50)] if args['offset'] < 100 else [],
                'nextoffset': args['offset']+50}

    r.funktionen[NAME] = timeline
    s = Sitzung(u)
    s.login()
    result = lese_kurse(s)
    assert result.vollstaendig
    assert [k.id for k in result.kurse] == [980011, 980012]
    assert [k.inprogress for k in result.kurse] == [True, False]
    assert {a['classification'] for a in gesehen} == {'allincludinghidden', 'inprogress'}
    assert all(set(a) == {'classification', 'limit', 'offset'} and a['limit'] == 50 for a in gesehen)


@pytest.mark.parametrize('modus', ['offset', 'limit', 'fehler', 'schema'])
def test_unvollstaendig_statt_stilles_ende(panda, netz, modus):
    u, r = panda

    def timeline(a):
        if a['classification'] == 'inprogress':
            return {'courses': [], 'nextoffset': 0}
        if modus == 'schema':
            return {'courses': ["unbekannt"], 'nextoffset': 50}
        if modus == 'fehler' and a['offset']:
            return {'error': True, 'exception': {'errorcode': 'unbekannt'}}
        return {'courses': [kurs(980011)], 'nextoffset': a['offset'] if modus == 'offset' else a['offset']+50}

    r.funktionen[NAME] = timeline
    s = Sitzung(u)
    s.login()
    result = lese_kurse(s)
    assert not result.vollstaendig
    assert len([a for a in ajax_aufrufe(netz.server) if a['args'].get('classification') == 'allincludinghidden']) == (20 if modus == 'limit' else 2 if modus == 'fehler' else 1)
