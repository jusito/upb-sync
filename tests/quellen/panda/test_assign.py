import pytest

from hilfen.panda_routen import seite
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.quellen.panda.aktivitaeten import lese_aktivitaet
from panda_sync.quellen.panda.seiten import PandaFehler
from panda_sync.quellen.panda.sitzung import Sitzung
from panda_sync.quellen.panda.struktur import Aktivitaet


@pytest.mark.parametrize('gruppe', [False, True])
def test_assign_eigene_dateien_und_daten(panda, netz, gruppe):
    u, r = panda
    s = Sitzung(u)
    s.login()
    u.kontext.ordne_cm_zu(9900001, 980011, 'assign')
    u.kontext.setze_rolle(980011, 'studierend')
    u.kontext.setze_a1(9900001)
    html = '<div class="intro"><p>Aufgabentext</p></div><div class="submissionstatustable"><table><tr><th>Abgabestatus</th><td>Abgegeben</td></tr></table><div class="fileuploadsubmission"><a href="/pluginfile.php/960001/assignsubmission_file/submission_files/0/loesung.pdf">Eigene Datei</a></div></div><div class="activity-dates"><div><strong>Öffnet:</strong> Montag, 19. Oktober 2026, 11:00</div><div><strong>Letzte Abgabemöglichkeit:</strong> Montag, 26. Oktober 2026, 11:00</div></div>'
    if gruppe:
        html = html.replace('Abgegeben', 'Gruppenabgabe')
    r.get('/mod/assign/view.php', seite('assign', 980011, 9900001, html))
    result = lese_aktivitaet(s, Aktivitaet(9900001, 'Aufgabe', 'assign', 970001, 1), 980011, u.ablage.wurzel/'data/aufgabe')
    assert len(result.links) == 1
    assert result.links[0].ordner.name == 'eigene_abgabe'
    assert {d.label for d in result.daten} == {'Öffnet:', 'Letzte Abgabemöglichkeit:'}
    assert all(d.seite == 'aufgabe' and d.cmid == 9900001 for d in result.daten)
    assert result.aufgabenseite
    assert all('action=' not in a.pfad and 'comment_ajax' not in a.pfad for a in netz.server.anfragen)


def test_unbekannte_abgabestruktur_keine_teilfreigabe(panda):
    u, r = panda
    s = Sitzung(u)
    s.login()
    u.kontext.ordne_cm_zu(9900001, 980011, 'assign')
    u.kontext.setze_rolle(980011, 'studierend')
    u.kontext.setze_a1(9900001)
    r.get('/mod/assign/view.php', seite('assign', 980011, 9900001, '<div class="intro">Aufgabe</div>'))
    with pytest.raises(PandaFehler) as e:
        lese_aktivitaet(s, Aktivitaet(9900001, 'Aufgabe', 'assign', 970001, 1), 980011, u.ablage.wurzel/'data/aufgabe')
    assert e.value.fehler == Fehler.ABGABE_UNBEKANNT
