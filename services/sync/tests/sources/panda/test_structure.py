import json

import pytest

from helpers.panda_routes import FIXTURES
from upb_sync.sources.panda.pages import PandaError, read
from upb_sync.sources.panda.structure import structure_of, check_course_page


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
    soup = read((FIXTURES/'html/kurs_unterabschnitte.html').read_bytes(), 'course', course=980011)
    # HTML save and HAR come from different points in time.
    with pytest.raises(PandaError):
        check_course_page(s, soup)
    reconstructed = read((FIXTURES/'html/kurs_unterabschnitte_rekonstruiert.html').read_bytes(), 'course', course=980011)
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
    soup = read((FIXTURES/'html/kurs.html').read_bytes(), 'course', course=980013)
    # moodle-coverage D240: the cms that the older HTML save lacks are returned (section pages load them)
    assert check_course_page(s, soup)
    # A consistent pair is synthetic; the real pair is never silently aligned.
    soup = read((FIXTURES/'html/kurs_rekonstruiert.html').read_bytes(), 'course', course=980013)
    check_course_page(s, soup)
    # moodle-coverage D235, D240: a visible cm without element on the page is returned, not an error
    gone = soup.select_one('[id^="module-"]')
    cmid = int(gone['id'].removeprefix('module-'))
    gone.decompose()
    assert check_course_page(s, soup) == {cmid}


def test_restricted_activities_and_view_links_mc6():
    """Plan moodle-coverage §4.2 (D235, D236): `uservisible: false` in a visible section is restricted, not an
    activity; every cmlist entry of a visible section counts for the page check; `url` gives `has_url`."""
    from upb_sync.sources.panda.structure import Restricted
    raw = json.loads((FIXTURES/'ajax/state_abdeckung.json').read_text())
    s = structure_of(raw, 980013)
    assert s.restricted == (Restricted(9900405, 'Abschlusstest', 9700402, 3), Restricted(9900411, 'Abgabe 3', 9700403, 5))
    assert {9900405, 9900411} <= s.all_cmids and not {9900405, 9900411} & s.cmids
    assert not {9900405, 9900411} & {a.id for a in s.activities}
    has_url = {a.id: a.has_url for a in s.activities}
    assert has_url[9900404] is False and has_url[9900401] is False and has_url[9900402] is True
    assert next(a for a in s.activities if a.id == 9900416).position == 4  # positions count the restricted cm
    soup = read((FIXTURES/'html/kurs_abdeckung.html').read_bytes(), 'course', course=980013)
    assert check_course_page(s, soup) == frozenset()


def test_page_check_subset_and_foreign_module_mc6_mc12():
    raw = json.loads((FIXTURES/'ajax/state_abdeckung.json').read_text())
    s = structure_of(raw, 980013)
    course = read((FIXTURES/'html/kurs_einzelseite.html').read_bytes(), 'course', course=980013)
    missing = check_course_page(s, course)
    assert missing == {a.id for a in s.activities if a.topic in (9700402, 9700403)}
    sections = [read((FIXTURES/f'html/abschnitt_{n}.html').read_bytes(), 'section', course=980013, format='topics')
                for n in (2, 3)]
    assert check_course_page(s, course, *sections) == frozenset()
    sections[1].select_one('#module-9900412')['id'] = 'module-9999999'
    with pytest.raises(PandaError) as e:
        check_course_page(s, course, *sections)
    assert e.value.error.value == 'structure_deviation'
