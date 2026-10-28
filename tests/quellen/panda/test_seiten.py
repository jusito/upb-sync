import pytest

from hilfen.panda_routen import FIXTURES, seite
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.quellen.panda.seiten import PandaFehler, lese


def test_redigierte_seiten_werden_erkannt():
    for file, typ, kurs, cm in [("kurs", "kurs", 980013, None), ("assign", "assign", 980011, 9900023),
                                ("folder", "folder", 980013, 9900051), ("vimp", "vimp", 980011, 9900031)]:
        assert lese((FIXTURES / "html" / (file+".html")).read_bytes(), typ, kurs=kurs, cmid=cm).select_one("#region-main")


@pytest.mark.parametrize("html", [seite("login"), seite("kurs", 980002), seite("folder", 980001), "<html>Fehler</html>"])
def test_fremde_seite_abgelehnt(html):
    with pytest.raises(PandaFehler):
        lese(html.encode(), "kurs", kurs=980001)


def test_fremde_cmid_abgelehnt():
    with pytest.raises(PandaFehler) as e:
        lese(seite("assign", 980001, 9900002).encode(), "assign", kurs=980001, cmid=9900001)
    assert e.value.fehler == Fehler.SEITE_UNERKANNT
