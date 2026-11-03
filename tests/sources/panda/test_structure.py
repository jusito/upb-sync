import json

import pytest

from helpers.panda_routes import FIXTURES
from panda_sync.sources.panda.pages import PandaError, read
from panda_sync.sources.panda.structure import structure_of, check_course_page


def test_real_16_subtopics_and_technical_module_type():
    raw = json.loads((FIXTURES/'ajax/state_unterabschnitte.json').read_text())
    s = structure_of(raw, 980011)
    assert len([a for a in s.topics if a.parents is not None]) == 16
    assert any(a.module == 'resource' for a in s.activities)
    assert all(a.module != 'Datei' for a in s.activities)
    for cm in raw['cm']:
        if cm.get('delegatesectionid'):
            child = next(a for a in s.topics if a.id == int(cm['delegatesectionid']))
            parent = next(a for a in raw['section'] if a['id'] == cm['sectionid'])
            assert child.parents == int(parent['id'])
            assert child.position == parent['cmlist'].index(cm['id'])+1
    soup = read((FIXTURES/'html/kurs_unterabschnitte.html').read_bytes(), 'kurs', kurs=980011)
    # HTML-Speicherung und HAR stammen aus unterschiedlichen Zeitpunkten.
    with pytest.raises(PandaError):
        check_course_page(s, soup)
    reconstructed = read((FIXTURES/'html/kurs_unterabschnitte_rekonstruiert.html').read_bytes(), 'kurs', kurs=980011)
    check_course_page(s, reconstructed)


def test_hidden_topic_omitted():
    raw = json.loads((FIXTURES/'ajax/state_kurs.json').read_text())
    hidden = raw['section'][0]
    hidden['visible'] = False
    s = structure_of(raw, 980013)
    assert int(hidden['id']) not in {a.id for a in s.topics}
    assert not set(map(int, hidden['cmlist'])) & {a.id for a in s.activities}


@pytest.mark.parametrize('fraction', ['course', 'cm', 'cycle'])
def test_unknown_structure_fail_closed(fraction):
    raw = json.loads((FIXTURES/'ajax/state_unterabschnitte.json').read_text())
    if fraction == 'course':
        raw['course']['id'] = '980099'
    elif fraction == 'cm':
        raw['section'][0]['cmlist'].append('9999999')
    else:
        raw['section'][0]['parentsectionid'] = raw['section'][0]['id']
    with pytest.raises(PandaError):
        structure_of(raw, 980011)


def test_course_page_cm_reconciliation():
    raw = json.loads((FIXTURES/'ajax/state_kurs.json').read_text())
    s = structure_of(raw, 980013)
    soup = read((FIXTURES/'html/kurs.html').read_bytes(), 'kurs', kurs=980013)
    with pytest.raises(PandaError):
        check_course_page(s, soup)
    # Ein konsistentes Paar ist synthetisch; das reale Paar wird nie still angeglichen.
    soup = read((FIXTURES/'html/kurs_rekonstruiert.html').read_bytes(), 'kurs', kurs=980013)
    check_course_page(s, soup)
    soup.select_one('[id^="module-"]').decompose()
    with pytest.raises(PandaError):
        check_course_page(s, soup)
