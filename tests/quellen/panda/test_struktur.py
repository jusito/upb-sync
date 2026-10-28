import json

import pytest

from hilfen.panda_routen import FIXTURES
from panda_sync.quellen.panda.seiten import PandaFehler, lese
from panda_sync.quellen.panda.struktur import struktur_von, pruefe_kursseite


def test_reale_16_unterabschnitte_und_technischer_modultyp():
    raw = json.loads((FIXTURES/'ajax/state_unterabschnitte.json').read_text())
    s = struktur_von(raw, 980011)
    assert len([a for a in s.abschnitte if a.eltern is not None]) == 16
    assert any(a.module == 'resource' for a in s.aktivitaeten)
    assert all(a.module != 'Datei' for a in s.aktivitaeten)
    for cm in raw['cm']:
        if cm.get('delegatesectionid'):
            child = next(a for a in s.abschnitte if a.id == int(cm['delegatesectionid']))
            parent = next(a for a in raw['section'] if a['id'] == cm['sectionid'])
            assert child.eltern == int(parent['id'])
            assert child.position == parent['cmlist'].index(cm['id'])+1
    soup = lese((FIXTURES/'html/kurs_unterabschnitte.html').read_bytes(), 'kurs', kurs=980011)
    # HTML-Speicherung und HAR stammen aus unterschiedlichen Zeitpunkten.
    with pytest.raises(PandaFehler):
        pruefe_kursseite(s, soup)
    rekonstruiert = lese((FIXTURES/'html/kurs_unterabschnitte_rekonstruiert.html').read_bytes(), 'kurs', kurs=980011)
    pruefe_kursseite(s, rekonstruiert)


def test_verborgener_abschnitt_entfaellt():
    raw = json.loads((FIXTURES/'ajax/state_kurs.json').read_text())
    hidden = raw['section'][0]
    hidden['visible'] = False
    s = struktur_von(raw, 980013)
    assert int(hidden['id']) not in {a.id for a in s.abschnitte}
    assert not set(map(int, hidden['cmlist'])) & {a.id for a in s.aktivitaeten}


@pytest.mark.parametrize('bruch', ['course', 'cm', 'cycle'])
def test_unbekannte_struktur_fail_closed(bruch):
    raw = json.loads((FIXTURES/'ajax/state_unterabschnitte.json').read_text())
    if bruch == 'course':
        raw['course']['id'] = '980099'
    elif bruch == 'cm':
        raw['section'][0]['cmlist'].append('9999999')
    else:
        raw['section'][0]['parentsectionid'] = raw['section'][0]['id']
    with pytest.raises(PandaFehler):
        struktur_von(raw, 980011)


def test_kursseite_cm_abgleich():
    raw = json.loads((FIXTURES/'ajax/state_kurs.json').read_text())
    s = struktur_von(raw, 980013)
    soup = lese((FIXTURES/'html/kurs.html').read_bytes(), 'kurs', kurs=980013)
    with pytest.raises(PandaFehler):
        pruefe_kursseite(s, soup)
    # Ein konsistentes Paar ist synthetisch; das reale Paar wird nie still angeglichen.
    soup = lese((FIXTURES/'html/kurs_rekonstruiert.html').read_bytes(), 'kurs', kurs=980013)
    pruefe_kursseite(s, soup)
    soup.select_one('[id^="module-"]').decompose()
    with pytest.raises(PandaFehler):
        pruefe_kursseite(s, soup)
