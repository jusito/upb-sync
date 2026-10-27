"""PolicyClient mit Test-Transport: jeder Fall aus Plan §4 zum zweiten Mal, Cookies, Antwort, Timeouts."""

import secrets

import httpx

import pytest

from hilfen.policy_faelle import FAELLE, P, P7_URL, V1_URL, YT_LINK, Fall
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.netz.client import AntwortZurueckgehalten, NetzFehler, PolicyAbgelehnt
from panda_sync.netz.antwort import AntwortZuGross


def _sende(netz, fall: Fall):
    if fall.vorbereitung is not None:
        fall.vorbereitung(netz.kontext)
    headers = {**fall.headers, "Content-Type": "application/json"} if fall.roh is not None else fall.headers
    return netz.client.senden(
        fall.methode, fall.url, form=fall.form, json=fall.json, content=fall.roh, headers=headers,
        kurs=fall.kurs, ursprung=fall.ursprung,
    )


@pytest.mark.parametrize("fall", FAELLE, ids=str)
def test_fall_durch_den_client(netz, fall):
    vorher = netz.stand()
    if fall.erlaubt:
        with _sende(netz, fall) as antwort:
            assert antwort.status == 200
            assert antwort.regel == fall.regel
        assert netz.stand() == (vorher[0] + 1, vorher[1] + 1)
        gesendet = netz.server.anfragen[-1]
        assert gesendet.methode == fall.methode
        assert gesendet.host == httpx.URL(fall.url).host
    else:
        with pytest.raises(PolicyAbgelehnt) as info:
            _sende(netz, fall)
        assert info.value.fehler == fall.fehler
        assert netz.stand() == vorher, "Transportdelta muss 0 sein"
    (zeile,) = netz.logzeilen()
    assert zeile.get("regel") == fall.regel
    if not fall.erlaubt:
        assert zeile["fehler"] == fall.fehler


def test_cookies_nur_an_setzenden_host(netz):
    geheim = secrets.token_hex(12)
    netz.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php",
                      header={"Set-Cookie": f"MoodleSessionupblms={geheim}; path=/; HttpOnly; Secure"})
    with netz.client.senden("GET", f"{P}/my/courses.php") as antwort:
        assert "set-cookie" not in antwort.kopf
    assert netz.register.enthaelt(geheim)
    with netz.client.senden("GET", f"{P}/course/view.php?id=1", kurs=1):
        pass
    assert netz.server.anfragen[-1].header.get("Cookie") == f"MoodleSessionupblms={geheim}"
    with netz.client.senden("GET", V1_URL, kurs=1):
        pass
    assert "Cookie" not in netz.server.anfragen[-1].header
    aufruf = netz.kontext.starte_ytdlp(YT_LINK, kurs=1)
    with netz.client.senden("GET", aufruf.start_url):
        pass
    assert "Cookie" not in netz.server.anfragen[-1].header


def test_cookie_von_y_host_wird_nicht_gespeichert(netz):
    netz.server.route("GET", "www.youtube.com", "/watch", header={"Set-Cookie": "VISITOR=abcdef123456"})
    aufruf = netz.kontext.starte_ytdlp(YT_LINK, kurs=1)
    with netz.client.senden("GET", aufruf.start_url):
        pass
    with netz.client.senden("GET", aufruf.start_url):
        pass
    assert "Cookie" not in netz.server.anfragen[-1].header


def test_antwort_inhalt_strom_und_schliessen(netz):
    netz.server.route("GET", "panda.uni-paderborn.de", P7_URL.split("panda.uni-paderborn.de")[1], body=b"x" * 200_000)
    with netz.client.senden("GET", P7_URL, kurs=1) as antwort:
        teile = list(antwort.strom(chunk=64 * 1024))
    assert sum(len(t) for t in teile) == 200_000
    assert antwort.geschlossen
    with netz.client.senden("GET", P7_URL, kurs=1) as antwort:
        with pytest.raises(AntwortZuGross):
            antwort.inhalt(max_bytes=1000)
    with netz.client.senden("GET", P7_URL, kurs=1) as antwort:
        assert antwort.inhalt(max_bytes=300_000) == b"x" * 200_000


def test_range_header(netz):
    with netz.client.senden("GET", P7_URL, kurs=1, range=(100, None)):
        pass
    assert netz.server.anfragen[-1].header["Range"] == "bytes=100-"


def test_timeout_wird_netzfehler_ohne_url(netz):
    netz.server.route("POST", "panda.uni-paderborn.de", "/login/index.php", verzoegerung=0.5)
    form = {"username": "nutzer", "password": "<PASSWORT>", "logintoken": secrets.token_hex(8)}
    with pytest.raises(NetzFehler) as info:
        netz.client.senden("POST", f"{P}/login/index.php", form=form, timeout=0.1)
    fehler = info.value
    assert fehler.art == "timeout"
    assert "uni-paderborn" not in str(fehler) + repr(fehler) + repr(fehler.args)
    assert fehler.__cause__ is None and fehler.__context__ is None
    zeile = netz.logzeilen()[-1]
    assert zeile["fehler"] == Fehler.NETZ_TIMEOUT
    assert zeile["regel"] == "P2"
    # N-18, T-26: kein zweiter Login, auch nicht nach einem Timeout
    vorher = netz.stand()
    with pytest.raises(PolicyAbgelehnt) as info:
        netz.client.senden("POST", f"{P}/login/index.php", form=form)
    assert info.value.fehler == Fehler.LOGIN_LIMIT
    assert netz.stand() == vorher


def test_abgelehnt_traegt_keine_url(netz):
    geheim = secrets.token_hex(10)
    with pytest.raises(PolicyAbgelehnt) as info:
        netz.client.senden("GET", f"{P}/course/view.php?id=1&sesskey={geheim}", kurs=1)
    assert geheim not in str(info.value) + repr(info.value) + repr(info.value.args)


def test_ungueltige_url_wird_abgelehnt(netz):
    vorher = netz.stand()
    with pytest.raises(PolicyAbgelehnt):
        netz.client.senden("GET", "https://panda.uni-paderborn.de:99999/x")
    assert netz.stand() == vorher


@pytest.mark.parametrize("wert", ["1", "ab", "x9z"])
def test_kurzer_cookie_wert_bricht_lauf_ab_vor_freigabe(netz, wert):
    netz.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php",
                      header={"Set-Cookie": f"flag={wert}; path=/"}, body=f"Inhalt {wert}".encode())
    with pytest.raises(AntwortZurueckgehalten) as info:
        netz.client.senden("GET", f"{P}/my/courses.php")
    assert info.value.fehler == Fehler.SECRET_ZU_KURZ
    assert wert not in str(info.value) + repr(info.value.args)
    assert netz.kontext.abgebrochen == Fehler.SECRET_ZU_KURZ
    assert any(z.get("fehler") == Fehler.SECRET_ZU_KURZ for z in netz.logzeilen())
    vorher = netz.stand()
    with pytest.raises(PolicyAbgelehnt) as info:
        netz.client.senden("GET", f"{P}/my/courses.php")
    assert info.value.fehler == Fehler.LAUF_ABGEBROCHEN
    assert netz.stand() == vorher


def test_leerer_cookie_wert_loescht_ohne_abbruch(netz):
    netz.server.route("GET", "panda.uni-paderborn.de", "/my/courses.php",
                      header={"Set-Cookie": "MoodleSessionupblms=; Max-Age=0; path=/"})
    with netz.client.senden("GET", f"{P}/my/courses.php"):
        pass
    assert netz.kontext.abgebrochen is None
