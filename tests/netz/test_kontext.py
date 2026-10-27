"""Kontext: Bedingungen aus Plan §2.2, P6-Sperrbedingung (T-04), Abbruch."""

import pytest

from hilfen.policy_faelle import P, VIDEO_A, VIDEO_B, YT, YT_EMBED_LEHREND, YT_LINK, basis
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.netz.kontext import Herkunft, Kontext, Rolle, YtDlpAbgelehnt


@pytest.mark.parametrize(
    "ux, dm, ok",
    [
        (None, None, True),
        ("0", "1", True),
        (None, "1", True),
        ("0", None, True),
        (0, 1, True),
        ("1", "1", False),
        ("1", None, False),
        (1, 3, False),
        ("0", "4", False),
        (None, "4", False),
        (0, 4, False),
        ("true", "1", False),
        ("x", "1", False),
    ],
)
def test_praeferenzpruefung_t04(ux, dm, ok):
    k = Kontext()
    assert k.praeferenz_ok is False
    k.setze_praeferenzen(useexperimentalui=ux, displaymode=dm)
    assert k.praeferenz_ok is ok


def test_abbruch_ist_endgueltig():
    k = Kontext()
    assert k.abgebrochen is None
    k.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)
    k.abbrechen(Fehler.PASSWORT_ABGELAUFEN)
    assert k.abgebrochen == Fehler.LOGIN_FEHLGESCHLAGEN


def test_rolle_und_cm_zuordnung():
    k = Kontext()
    assert k.rolle(1) is None
    k.setze_rolle(1, Rolle.STUDIEREND)
    k.ordne_cm_zu(10, 1, "quiz")
    k.ordne_cm_zu(12, 1)
    assert k.rolle(1) is Rolle.STUDIEREND
    assert k.kurs_von_cm(10) == 1
    assert k.typ_von_cm(10) == "quiz"
    assert k.typ_von_cm(12) is None
    assert k.kurs_von_cm(11) is None


def test_herkunft_mehrere_kurse_und_normalisierung():
    k = Kontext()
    url = f"{P}/pluginfile.php/1/course/section/0/a.pdf"
    k.merke_link(url, Herkunft(regel="P4", kurs=1))
    k.merke_link(url, Herkunft(regel="P4", kurs=2))
    assert {h.kurs for h in k.herkuenfte(url)} == {1, 2}
    assert k.herkuenfte(url + "?x=1") == ()


def test_vermerke_zaehlt():
    k = Kontext()
    assert k.anzahl_gesendet("P2") == 0
    k.vermerke("P2", None)
    k.vermerke("P13", 4)
    assert k.anzahl_gesendet("P2") == 1
    assert k.anzahl_gesendet("P13", 4) == 1
    assert k.anzahl_gesendet("P13", 5) == 0


def test_starte_ytdlp_mit_panda_link():
    k = Kontext()
    basis(k)
    aufruf = k.starte_ytdlp(YT_LINK, kurs=1)
    assert aufruf.video == VIDEO_A
    assert aufruf.start_url == f"{YT}/watch?v={VIDEO_A}"
    assert k.aktueller_aufruf == aufruf
    k.beende_ytdlp(aufruf)
    assert k.aktueller_aufruf is None


def test_starte_ytdlp_embed_wird_watch():
    k = Kontext()
    basis(k)
    k.setze_rolle(2, Rolle.STUDIEREND)
    aufruf = k.starte_ytdlp(YT_EMBED_LEHREND, kurs=2)
    assert aufruf.video == VIDEO_B
    assert aufruf.start_url == f"{YT}/watch?v={VIDEO_B}"


@pytest.mark.parametrize(
    "url, kurs",
    [
        (YT_EMBED_LEHREND, 2),  # Kurs ohne Rolle studierend
        (YT_LINK, 2),  # Link nur unter Kurs 1 gemerkt
        (f"{YT}/watch?v={VIDEO_B}", 1),  # nie gemerkt
        (f"{YT}/playlist?list=PL123", 1),  # kein Einzelvideo
    ],
)
def test_starte_ytdlp_abgelehnt(url, kurs):
    k = Kontext()
    basis(k)
    k.merke_link(f"{YT}/playlist?list=PL123", Herkunft(regel="P5", kurs=1))
    with pytest.raises(YtDlpAbgelehnt):
        k.starte_ytdlp(url, kurs=kurs)
    assert k.aktueller_aufruf is None


def test_starte_ytdlp_nur_ein_offener_aufruf():
    k = Kontext()
    basis(k)
    k.starte_ytdlp(YT_LINK, kurs=1)
    with pytest.raises(YtDlpAbgelehnt):
        k.starte_ytdlp(YT_LINK, kurs=1)


def test_beende_ytdlp_macht_herkunft_ungueltig():
    k = Kontext()
    basis(k)
    aufruf = k.starte_ytdlp(YT_LINK, kurs=1)
    medium = "https://rr2---sn-x.googlevideo.com/videoplayback?id=1"
    k.merke_link(medium, Herkunft(regel="Y2", aufruf=aufruf.id, video=VIDEO_A))
    k.beende_ytdlp(aufruf)
    assert k.herkuenfte(medium) == ()
