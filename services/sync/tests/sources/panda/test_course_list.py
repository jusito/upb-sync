import pytest

from helpers.panda_routes import ajax_calls
from upb_sync.sources.panda.course_list import read_courses
from upb_sync.sources.panda.session import Session

NAME = "core_course_get_enrolled_courses_by_timeline_classification"


def course(id):
    return {"id": id, "shortname": "L.999.00001.WS2627", "fullname": "Kurs", "startdate": 1790805600}


def test_paging_also_dashboard_hidden_courses(panda, net):
    u, r = panda
    seen = []

    def timeline(args):
        seen.append(args)
        if args['classification'] == 'inprogress':
            return {'courses': [course(980011)] if args['offset'] == 0 else [], 'nextoffset': 50}
        return {'courses': [course(980011+args['offset']//50)] if args['offset'] < 100 else [],
                'nextoffset': args['offset']+50}

    r.functions[NAME] = timeline
    s = Session(u)
    s.login()
    result = read_courses(s)
    assert result.complete
    assert [k.id for k in result.courses] == [980011, 980012]
    assert [k.inprogress for k in result.courses] == [True, False]
    assert {a['classification'] for a in seen} == {'allincludinghidden', 'inprogress'}
    assert all(set(a) == {'classification', 'limit', 'offset'} and a['limit'] == 50 for a in seen)


@pytest.mark.parametrize('mode', ['offset', 'limit', 'error', 'schema'])
def test_incomplete_instead_of_silent_end(panda, net, mode):
    u, r = panda

    def timeline(a):
        if a['classification'] == 'inprogress':
            return {'courses': [], 'nextoffset': 0}
        if mode == 'schema':
            return {'courses': ["unknown"], 'nextoffset': 50}
        if mode == 'error' and a['offset']:
            return {'error': True, 'exception': {'errorcode': 'unknown'}}
        return {'courses': [course(980011)], 'nextoffset': a['offset'] if mode == 'offset' else a['offset']+50}

    r.functions[NAME] = timeline
    s = Session(u)
    s.login()
    result = read_courses(s)
    assert not result.complete
    assert len([a for a in ajax_calls(net.server) if a['args'].get('classification') == 'allincludinghidden']) == (20 if mode == 'limit' else 2 if mode == 'error' else 1)
