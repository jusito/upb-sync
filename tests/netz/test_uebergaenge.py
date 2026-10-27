"""Weiterleitungen nach Policy §1.6 (T-02): Location, refresh, JS; Kette, Endziel, nur lesen."""

import pytest

from hilfen.policy_faelle import A, A3_FORM, C, P, P7_URL, P9_FORM, SITZUNG, W, paul
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.netz.client import KetteBeendet, ZielAbgelehnt, ZielNurGelesen
from panda_sync.netz.antwort import Antwort

PANDA = "panda.uni-paderborn.de"


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_erlaubtes_ziel_wird_gesendet(netz, status):
    pfad = P7_URL.split(PANDA)[1]
    netz.server.route("GET", PANDA, "/mod/resource/view.php", status=status, header={"Location": pfad})
    with netz.client.senden("GET", f"{P}/mod/resource/view.php?id=101&redirect=1", kurs=1) as antwort:
        ergebnis = netz.client.redirect(antwort, kurs=1)
    assert isinstance(ergebnis, Antwort)
    ergebnis.close()
    assert ergebnis.regel == "P7"
    assert netz.server.anfragen[-1].methode == "GET"
    assert netz.server.anfragen[-1].pfad == pfad


def test_303_nach_post_wird_get_ohne_body(netz, monkeypatch):
    import secrets

    token = secrets.token_hex(20)
    ziel = f"/calendar/export_execute.php?userid=7&authtoken={token}&preset_what=all&preset_time=custom"
    netz.server.route("POST", PANDA, "/calendar/export.php", status=303, header={"Location": f"{P}{ziel}"})
    with netz.client.senden("POST", f"{P}/calendar/export.php", form=P9_FORM) as antwort:
        ergebnis = netz.client.redirect(antwort)
    assert isinstance(ergebnis, Antwort), ergebnis
    ergebnis.close()
    letzte = netz.server.anfragen[-1]
    assert (letzte.methode, letzte.body, letzte.pfad) == ("GET", b"", ziel)


@pytest.mark.parametrize(
    "location",
    ["/login/logout.php", "https://example.org/", "https://panda.upb.de/my/courses.php", "/course/view.php?id=2"],
)
def test_unerlaubtes_ziel_nicht_abgerufen(netz, location):
    netz.server.route("GET", PANDA, "/course/view.php", status=302, header={"Location": location})
    with netz.client.senden("GET", f"{P}/course/view.php?id=1", kurs=1) as antwort:
        vorher = netz.stand()
        ergebnis = netz.client.redirect(antwort, kurs=1)
    assert ergebnis == ZielAbgelehnt(Fehler.REDIRECT_ZIEL_ABGELEHNT)
    assert netz.stand() == vorher


def test_307_auf_p2_abgelehnt(netz):
    netz.server.route("POST", PANDA, "/login/index.php", status=307, header={"Location": "/login/index.php"})
    form = {"username": "nutzer", "password": "<PASSWORT>", "logintoken": "t0ken"}
    with netz.client.senden("POST", f"{P}/login/index.php", form=form) as antwort:
        vorher = netz.stand()
        ergebnis = netz.client.redirect(antwort)
    assert isinstance(ergebnis, ZielAbgelehnt)
    assert netz.stand() == vorher


def test_kette_von_sechs_spruengen(netz):
    pfad = "/zv/3-3/studienorganisation/termine/"
    netz.server.route("GET", "www.uni-paderborn.de", pfad, status=302, header={"Location": pfad})
    antwort = netz.client.senden("GET", f"{W}{pfad}")
    for _ in range(5):
        naechste = netz.client.redirect(antwort)
        antwort.close()
        assert isinstance(naechste, Antwort)
        antwort = naechste
    vorher = netz.stand()
    ergebnis = netz.client.redirect(antwort)
    antwort.close()
    assert ergebnis == ZielAbgelehnt(Fehler.REDIRECT_LIMIT)
    assert netz.stand() == vorher
    assert len(netz.server.anfragen) == 6
    assert netz.logzeilen()[-1]["fehler"] == Fehler.REDIRECT_LIMIT


def test_p2_kette_endet_vor_my(netz):
    netz.server.route("POST", PANDA, "/login/index.php", status=303, header={"Location": f"{P}/login/index.php?testsession=12"})
    netz.server.route("GET", PANDA, "/login/index.php?testsession=12", status=303, header={"Location": f"{P}/my/"})
    form = {"username": "nutzer", "password": "<PASSWORT>", "logintoken": "t0ken"}
    with netz.client.senden("POST", f"{P}/login/index.php", form=form) as antwort:
        with netz.client.redirect(antwort) as test:
            assert test.regel == "P1"
            vorher = netz.stand()
            ende = netz.client.redirect(test)
    assert ende == KetteBeendet("P2")
    assert netz.stand() == vorher
    assert all("fehler" not in z for z in netz.logzeilen())


def test_p5_url_ziel_nur_gelesen(netz):
    netz.server.route("GET", PANDA, "/mod/url/view.php", status=303, header={"Location": "https://example.org/x"})
    with netz.client.senden("GET", f"{P}/mod/url/view.php?id=104", kurs=1) as antwort:
        vorher = netz.stand()
        ergebnis = netz.client.redirect(antwort, kurs=1)
    assert ergebnis == ZielNurGelesen("https://example.org/x")
    assert netz.stand() == vorher
    assert all("fehler" not in z for z in netz.logzeilen())


def test_paul_refresh_und_js(netz):
    netz.kontext.setze_paul_sitzung(SITZUNG)
    with netz.client.senden("GET", paul("MLSSTART", "000434")) as start:
        refresh = netz.client.ziel(paul("STARTPAGE_DISPATCH", "000434"), art="refresh", von=start)
        assert isinstance(refresh, Antwort)
        with refresh:
            js = netz.client.ziel(paul("MLSSTART", "000434"), art="js", von=refresh)
            assert isinstance(js, Antwort)
            js.close()
            vorher = netz.stand()
            for ziel in (
                f"{C}?APPNAME=CampusNet&PRGNAME=LOGOUT&ARGUMENTS=-N{SITZUNG},-N000434",
                "https://example.org/x",
            ):
                assert netz.client.ziel(ziel, art="js", von=refresh) == ZielAbgelehnt(Fehler.REDIRECT_ZIEL_ABGELEHNT)
            assert netz.stand() == vorher


@pytest.mark.parametrize("anhang, erlaubt", [("", True), ("&fremd=1", False), ("&client_id=ClassicWeb", False)])
def test_a4_nur_exakt_die_returnurl_aus_a3(netz, anhang, erlaubt):
    ziel = A3_FORM["ReturnUrl"] + anhang
    netz.server.route("POST", "paul-dsf.uni-paderborn.de", "/IdentityServer/Account/Login", status=302,
                      header={"Location": ziel})
    with netz.client.senden("POST", f"{A}/IdentityServer/Account/Login", form=A3_FORM) as antwort:
        vorher = netz.stand()
        ergebnis = netz.client.redirect(antwort)
    if erlaubt:
        assert isinstance(ergebnis, Antwort) and ergebnis.regel == "A4"
        ergebnis.close()
        assert netz.server.anfragen[-1].pfad == ziel
    else:
        assert ergebnis == ZielAbgelehnt(Fehler.REDIRECT_ZIEL_ABGELEHNT)
        assert netz.stand() == vorher
