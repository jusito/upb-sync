import pytest

from hilfen.panda_routen import HOST, PANDA, seite
from hilfen.testserver import Route
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.quellen.panda.seiten import PandaFehler
from panda_sync.quellen.panda.sitzung import Sitzung


def test_login_einmal_und_secrets(panda, netz):
    u, r = panda
    s = Sitzung(u)
    s.login()
    assert s.profilzeitzone == "Europa/Berlin"
    assert s.sesskey == r.secrets["SESSKEY"]
    assert all(u.register.enthaelt(r.secrets[k]) for k in ("SESSKEY", "LOGINTOKEN"))
    assert sum(a.methode == "POST" and a.pfad == "/login/index.php" for a in netz.server.anfragen) == 1
    assert not any(a.pfad == "/my/" for a in netz.server.anfragen)
    with pytest.raises(PandaFehler):
        s.login()
    assert sum(a.methode == "POST" and a.pfad == "/login/index.php" for a in netz.server.anfragen) == 1


@pytest.mark.parametrize("body,fehler", [
    ('<div class="confirmation">Your password has expired. Please change it now.</div>', Fehler.PASSWORT_ABGELAUFEN),
    ('<div class="confirmation">Ihr Kennwort ist abgelaufen.</div>', Fehler.PASSWORT_ABGELAUFEN),
    ('<form id="login"><div class="loginerrors">Fehler</div></form>', Fehler.LOGIN_FEHLGESCHLAGEN),
    ('<p>Unbekannt</p>', Fehler.LOGIN_FEHLGESCHLAGEN),
])
def test_p2_abbruch_ohne_folgerequest(panda, netz, body, fehler):
    u, r = panda
    r.login_antwort = r.html(seite("login", inhalt=body))
    with pytest.raises(PandaFehler) as e:
        Sitzung(u).login()
    assert e.value.fehler == fehler
    assert u.kontext.abgebrochen == fehler
    assert len(netz.server.anfragen) == 2


@pytest.mark.parametrize("text", ["Your password will expire in 3 days.", "Ihr Kennwort läuft in 3 Tagen ab."])
def test_p2_warnung_geht_weiter(panda, netz, text):
    u, r = panda
    r.login_antwort = r.html(seite("login", inhalt=f'<div class="confirmation">{text}</div>'))
    Sitzung(u).login()
    assert u.kontext.abgebrochen is None
    assert netz.server.anfragen[-1].pfad == "/my/courses.php"
    assert any(x.get("fehler") == "passwort_laeuft_ab" for x in netz.logzeilen())


def test_unbekanntes_login_feld_stoppt_vor_p2(panda, netz):
    u, r = panda
    r.login_formular = r.login_formular.replace('</form>', '<input name="rememberusername"></form>')
    with pytest.raises(PandaFehler) as e:
        Sitzung(u).login()
    assert e.value.fehler == Fehler.LOGIN_FORMULAR_UNBEKANNT
    assert len(netz.server.anfragen) == 1


def test_login_timeout_kein_retry(panda, netz, monkeypatch):
    u, r = panda
    r.login_antwort = Route(verzoegerung=0.1)
    monkeypatch.setattr("panda_sync.netz.client.STANDARD_TIMEOUT", {"connect": .03, "read": .03, "write": .03, "pool": .03})
    with pytest.raises(PandaFehler) as e:
        Sitzung(u).login()
    assert e.value.fehler == Fehler.LOGIN_FEHLGESCHLAGEN
    assert len(netz.server.anfragen) == 2


@pytest.mark.parametrize("antwort", [{"error": True, "exception": {"errorcode": "servicerequireslogin"}},
                                    {"error": True, "exception": {"errorcode": "invalidsesskey"}}])
def test_ajax_sitzungsverlust(panda, netz, antwort):
    u, r = panda
    s = Sitzung(u)
    s.login()
    r.funktionen["core_courseformat_get_state"] = antwort
    with pytest.raises(PandaFehler) as e:
        s.ajax([("core_courseformat_get_state", {"courseid": 980001})])
    assert e.value.fehler == Fehler.SITZUNG_VERLOREN
    assert u.kontext.abgebrochen == Fehler.SITZUNG_VERLOREN


def test_kalender_nur_redirect_exporttoken_nicht_zurueckgegeben(panda, netz):
    u, r = panda
    s = Sitzung(u)
    s.login()
    daten = s.kalender_ics()
    assert daten.startswith(b"BEGIN:VCALENDAR")
    assert u.register.enthaelt(r.secrets["AUTHTOKEN"])
    assert r.secrets["AUTHTOKEN"].encode() not in daten
    assert [a.methode for a in netz.server.anfragen[-3:]] == ["GET", "POST", "GET"]
    assert [x["regel"] for x in netz.logzeilen() if x.get("status")][-3:] == ["P8", "P9", "P10"]


def test_sitzung_verloren_redirect_nicht_verfolgt(panda, netz):
    u, r = panda
    s = Sitzung(u)
    s.login()
    u.kontext.setze_rolle(980001, "studierend")
    netz.server.route("GET", HOST, "/course/view.php", status=303, header={"Location": PANDA+"/login/index.php"})
    vorher = len(netz.server.anfragen)
    with pytest.raises(PandaFehler) as e:
        s.seite("/course/view.php?id=980001", "kurs", kurs=980001)
    assert e.value.fehler == Fehler.SITZUNG_VERLOREN
    assert len(netz.server.anfragen) == vorher+1


def test_unbekanntes_exporttoken_stoppt_vor_p10(panda, netz):
    u,r=panda
    s=Sitzung(u)
    s.login()
    netz.server.route('POST',HOST,'/calendar/export.php',status=303,
                      header={'Location':PANDA+'/calendar/export_execute.php?userid=999001&authtoken=x&preset_what=all&preset_time=custom'})
    vorher=len(netz.server.anfragen)
    with pytest.raises(PandaFehler):
        s.kalender_ics()
    assert len(netz.server.anfragen)==vorher+2
