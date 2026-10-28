from urllib.parse import parse_qs,urlsplit
import pytest
from panda_sync.quellen.paul_login import anmelden,PaulLoginFehler
from panda_sync.ausgabe.fehler import Fehler


def regeln(testserver):
    result=[]
    for a in testserver.anfragen:
        p=urlsplit(a.pfad)
        if '/Account/Login' in p.path:result.append('A3' if a.methode=='POST' else 'A2')
        elif p.path.endswith('/callback'):result.append('A4')
        elif '/authorize' in p.path:result.append('A1')
        else:result.append('C1' if parse_qs(p.query).get('PRGNAME')==['LOGINCHECK'] else 'C2')
    return result


def test_login_genaue_kette_und_secrets(d_umgebung,paul_mock,testserver):
    assert anmelden(d_umgebung)==paul_mock.session
    assert regeln(testserver)==['A1','A2','A3','A4','C1','C2','C2']
    assert d_umgebung.kontext.paul_sitzung==paul_mock.session
    body=parse_qs(testserver.anfragen[2].body.decode())
    assert body['RememberLogin']==['false'] and body['button']==['login']
    for wert in (paul_mock.session,paul_mock.token,paul_mock.returnurl,paul_mock.code,paul_mock.session_state,paul_mock.cookie):
        assert d_umgebung.register.enthaelt(wert)
    assert d_umgebung.kontext.abgebrochen is None

@pytest.mark.parametrize('variante,code,abbruch,a3',[('login_extra','paul_login_formular',False,0),('c1_ohne_refresh','paul_login_kette',False,1),('session_falsch','paul_login_kette',False,1),('a3_status','login_fehlgeschlagen',True,1),('a1_status','paul_login_kette',False,0)])
def test_login_gegenproben(d_umgebung,paul_mock,variante,code,abbruch,a3):
    setattr(paul_mock,variante,200 if variante=='a3_status' else 500 if variante=='a1_status' else True)
    with pytest.raises(PaulLoginFehler) as e:anmelden(d_umgebung)
    assert e.value.fehler.value==code
    assert (d_umgebung.kontext.abgebrochen is not None)==abbruch
    assert d_umgebung.kontext.anzahl_gesendet('A3')==a3


def test_a3_timeout_bricht_lauf_ab_kein_zweiter_versuch(d_umgebung,paul_mock):
    paul_mock.a3_delay=.1
    original=d_umgebung.client.senden
    def senden(methode,url,**kw):
        if methode=='POST':kw['timeout']=.01
        return original(methode,url,**kw)
    d_umgebung.client.senden=senden
    with pytest.raises(PaulLoginFehler):anmelden(d_umgebung)
    assert d_umgebung.kontext.abgebrochen==Fehler.LOGIN_FEHLGESCHLAGEN
    assert d_umgebung.kontext.anzahl_gesendet('A3')==1
    with pytest.raises(PaulLoginFehler):anmelden(d_umgebung)
    assert d_umgebung.kontext.anzahl_gesendet('A3')==1


@pytest.mark.parametrize('ziel',['A1','A4'])
def test_netzfehler_ausserhalb_a3_kein_laufabbruch(d_umgebung,paul_mock,ziel):
    from panda_sync.netz.antwort import NetzFehler
    original=d_umgebung.client.senden
    def senden(methode,url,**kw):
        if (ziel=='A1' and '/connect/authorize?' in url) or (ziel=='A4' and '/callback?' in url):raise NetzFehler('timeout')
        return original(methode,url,**kw)
    d_umgebung.client.senden=senden
    with pytest.raises(PaulLoginFehler) as e:anmelden(d_umgebung)
    assert e.value.fehler.value=='paul_login_kette' and d_umgebung.kontext.abgebrochen is None



def test_fremdes_a4_ziel_nach_a3_abbruch_vor_dem_get(d_umgebung,paul_mock,testserver):
    from hilfen.testserver import Route
    original=paul_mock.route
    def route(a):
        if a.host.endswith('paul-dsf.uni-paderborn.de') and a.methode=='POST':return Route(302,{'Location':paul_mock.returnurl+'&fremd=1'})
        return original(a)
    for key in list(testserver.routen):
        if key[1].endswith('paul-dsf.uni-paderborn.de'):testserver.routen[key]=route
    with pytest.raises(PaulLoginFehler) as e:anmelden(d_umgebung)
    assert e.value.fehler.value=='login_fehlgeschlagen'
    assert d_umgebung.kontext.anzahl_gesendet('A3')==1 and d_umgebung.kontext.anzahl_gesendet('A4')==0
