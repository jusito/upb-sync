"""Y3-Location-Nachweise entstehen aus echten Clientantworten, niemals aus Behauptungen."""

from dataclasses import replace

import httpx
import pytest

from hilfen.policy_faelle import YT_LINK, VIDEO_A
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.netz.antwort import Antwort
from panda_sync.netz.client import PolicyClient, ZielAbgelehnt
from panda_sync.netz.client import PolicyAbgelehnt
from panda_sync.netz.kontext import Herkunft, Ursprung
from panda_sync.netz.transport import Transport

SOURCE = 'https://rr1---sn-test.googlevideo.com/videoplayback?itag=137'
TARGET = 'https://rr2---sn-test.googlevideo.com/videoplayback?itag=137'


@pytest.fixture
def y3(netz):
    a = netz.kontext.starte_ytdlp(YT_LINK, 1)
    netz.kontext.merke_link(SOURCE, Herkunft('Y2', aufruf=a.id, video=VIDEO_A))
    yield netz
    netz.kontext.beende_ytdlp(a)


def start(n, *, location=TARGET, status=302):
    n.server.route('GET', 'rr1---sn-test.googlevideo.com', '/videoplayback', status=status,
                   header={} if location is None else {'Location':location})
    return n.client.senden('GET', SOURCE, kurs=1, headers={'Accept-Encoding':'identity', 'X-Private':'synthetic-private-header'},
                           range=(0, 9))


@pytest.mark.parametrize('status', [301, 302, 303, 307, 308])
@pytest.mark.parametrize('relativ', [False, True])
def test_redirect_nur_gebunden_mit_range_und_ohne_sonstige_header(y3, status, relativ):
    n = y3
    location = '/videoplayback?itag=137&final=1' if relativ else TARGET
    with start(n, location=location, status=status) as a:
        b = n.client.redirect(a, kurs=1)
        assert isinstance(b, Antwort)
        with b:
            assert b.regel == 'Y3' and b.sprung == 1
        vorher = n.stand()
        assert isinstance(n.client.redirect(a, kurs=1), ZielAbgelehnt)
        assert n.stand() == vorher  # derselbe Nachweis ist verbraucht
    req = n.server.anfragen[-1]
    assert req.header['Range'] == 'bytes=0-9' and req.header['Accept-Encoding'] == 'identity'
    assert not {'Cookie','Authorization','X-Private'} & req.header.keys()
    assert not n.kontext.herkuenfte(TARGET)
    assert not n.kontext._y3_antworten and n.kontext._y3_weiterleitung is None


@pytest.mark.parametrize('location', [None, 'https://evil.example/videoplayback',
    'https://rr2---sn-test.googlevideo.com/wrong', 'http://rr2---sn-test.googlevideo.com/videoplayback',
    'https://rr2---sn-test.googlevideo.com:444/videoplayback',
    'https://user@rr2---sn-test.googlevideo.com/videoplayback', YT_LINK,
    'https://[invalid', '/videoplayback?lang=en'])
def test_unzulaessige_location_nicht_im_transport(y3, location):
    with start(y3, location=location) as a:
        vorher = y3.stand()
        result = y3.client.redirect(a, kurs=1)
        assert isinstance(result, ZielAbgelehnt)
        assert y3.stand() == vorher
    assert not y3.kontext._y3_antworten and y3.kontext._y3_weiterleitung is None


@pytest.mark.parametrize('bruch', ['konstruiert', 'fremdclient', 'geschlossen', 'kurs', 'aufruf', 'video',
    'url', 'regel', 'methode', 'kette', 'sprung', 'ursprung', 'status', 'location', 'js'])
def test_keine_autoritaet_durch_gefaelschte_oder_veraenderte_bindung(y3, bruch):
    n = y3
    # Ein ohnehin bekannter Ziel-Link darf den fehlenden Antwortnachweis nicht verdecken.
    call = n.kontext.aktueller_aufruf
    n.kontext.merke_link(TARGET, Herkunft('Y2', aufruf=call.id, video=VIDEO_A))
    a = start(n)
    client, kurs = n.client, 1
    if bruch == 'konstruiert':
        a.close()
        a = Antwort(httpx.Response(302, headers={'Location':TARGET}), methode='GET', url=SOURCE,
                    regel='Y3', kette='Y3', ursprung=None)
    elif bruch == 'fremdclient':
        client = PolicyClient(n.kontext, n.log, n.register, Transport(n.umgebogen))
    elif bruch == 'geschlossen': a.close()
    elif bruch == 'kurs': kurs = 2
    elif bruch == 'aufruf':
        n.kontext.beende_ytdlp(call)
        n.kontext.starte_ytdlp(YT_LINK, 1)
    elif bruch == 'video': n.kontext._aufruf = replace(call, video='ZyXwVuTsRq9')
    elif bruch == 'status': a._response.status_code = 200
    elif bruch == 'location': a._kopf['Location'] = TARGET+'&changed=1'
    elif bruch != 'js':
        setattr(a, bruch, {'url':TARGET, 'regel':'Y1', 'methode':'POST', 'kette':'Y1', 'sprung':-10,
                          'ursprung':Ursprung('Y3','location','Y3',1)}[bruch])
    vorher = n.stand()
    try:
        result = client.ziel(TARGET, art='js', von=a, kurs=1) if bruch == 'js' else client.redirect(a, kurs=kurs)
        assert isinstance(result, ZielAbgelehnt)
        assert n.stand() == vorher
    finally:
        a.close()
        if client is not n.client: client.schliessen()
    assert not n.kontext._y3_antworten


@pytest.mark.parametrize('spruenge', [5, 6])
def test_fuenf_spruenge_keine_herkunfts_oder_limitabkuerzung(y3, spruenge):
    from urllib.parse import parse_qs, urlsplit
    from hilfen.testserver import Route
    n = y3
    def route(req):
        nr = int(parse_qs(urlsplit(req.pfad).query).get('hop',['0'])[0])
        return Route(200, {}, b'fertig') if nr == spruenge else Route(302, {'Location':f'/videoplayback?hop={nr+1}'}, b'')
    n.server.routen[('GET','rr1---sn-test.googlevideo.com','/videoplayback')] = route
    a = n.client.senden('GET', SOURCE, kurs=1)
    for _ in range(5):
        alt = a
        try: a = n.client.redirect(alt, kurs=1)
        finally: alt.close()
        assert isinstance(a, Antwort)
    try:
        if spruenge == 5: assert a.status == 200
        else:
            vorher = n.stand()
            assert n.client.redirect(a, kurs=1).fehler == Fehler.REDIRECT_LIMIT
            assert n.stand() == vorher
    finally: a.close()
    assert len(n.server.anfragen) == 6 and not n.kontext._y3_antworten


@pytest.mark.parametrize('bruch', ['range','encoding','header','host','methode','body','kurs','ziel','ursprung',
                                  'ursprung_entfernt','ursprung_fremdregel','geschlossen'])
def test_weiterleitung_bindet_tatsaechlichen_request(y3, monkeypatch, bruch):
    n = y3
    call=n.kontext.aktueller_aufruf
    n.kontext.merke_link(TARGET,Herkunft('Y2',aufruf=call.id,video=call.video))
    a = start(n)
    original = n.client.senden
    def manipuliert(methode, url, **kw):
        if bruch == 'range': kw['headers']['Range'] = 'bytes=1-9'
        if bruch == 'encoding': kw['headers']['Accept-Encoding'] = 'gzip'
        if bruch == 'header': kw['headers']['X-New'] = 'synthetic-private-header'
        if bruch == 'host': kw['headers']['Host'] = 'evil.example'
        if bruch == 'methode': methode = 'POST'
        if bruch == 'body': kw['content'] = b'synthetic-private-body'
        if bruch == 'kurs': kw['kurs'] = 2
        if bruch == 'ziel': url += '&changed=1'
        if bruch == 'ursprung': kw['ursprung'] = Ursprung('Y3','location','Y3',0)
        if bruch == 'ursprung_entfernt': kw['ursprung'] = None
        if bruch == 'ursprung_fremdregel': kw['ursprung'] = Ursprung('Y1','location','Y1',-10)
        if bruch == 'geschlossen': a.close()
        return original(methode, url, **kw)
    monkeypatch.setattr(n.client, 'senden', manipuliert)
    vorher = n.stand()
    try:
        assert isinstance(n.client.redirect(a, kurs=1), ZielAbgelehnt)
        assert n.stand() == vorher and n.kontext._y3_weiterleitung is None
    finally: a.close()


def test_location_wird_aus_unveraenderlichem_antwortnachweis_gelesen(y3,monkeypatch):
    from panda_sync.netz import client as modul
    a=start(y3)
    original=modul._y3_bindung
    def veraendert_waehrend_pruefung(antwort):
        bindung=original(antwort)
        antwort._kopf['Location']=TARGET+'&invented=1'
        return bindung
    monkeypatch.setattr(modul,'_y3_bindung',veraendert_waehrend_pruefung)
    try:
        b=y3.client.redirect(a,kurs=1)
        assert isinstance(b,Antwort)
        with b: assert b.url == TARGET
        assert y3.server.anfragen[-1].pfad == '/videoplayback?itag=137'
    finally: a.close()


def test_abgewiesener_strombody_verbraucht_weiterleitungsnachweis(y3,monkeypatch):
    a=start(y3)
    original=y3.client.senden
    def wiederverwendung(methode,url,**kw):
        with pytest.raises(PolicyAbgelehnt):
            original(methode,url,**kw,content=iter([b'synthetic-private-stream']))
        return original(methode,url,**kw)
    monkeypatch.setattr(y3.client,'senden',wiederverwendung)
    vorher=y3.stand()
    try:
        assert isinstance(y3.client.redirect(a,kurs=1),ZielAbgelehnt)
        assert y3.stand()==vorher and y3.kontext._y3_weiterleitung is None
    finally:a.close()


@pytest.mark.parametrize('art', ['behauptete_y3_herkunft','ursprung_ohne_nachweis','replay'])
def test_herkunft_oder_ursprung_allein_reichen_nicht(y3, art):
    n = y3
    call = n.kontext.aktueller_aufruf
    n.kontext.merke_link(TARGET,Herkunft('Y3' if art=='behauptete_y3_herkunft' else 'Y2',
                                      aufruf=call.id,video=call.video))
    if art == 'replay':
        with start(n) as a:
            b = n.client.redirect(a,kurs=1)
            assert isinstance(b,Antwort)
            b.close()
    vorher = n.stand()
    with pytest.raises(PolicyAbgelehnt):
        n.client.senden('GET',TARGET,kurs=1,headers={'Accept-Encoding':'identity','Range':'bytes=0-9'},
                        ursprung=None if art=='behauptete_y3_herkunft' else Ursprung('Y3','location','Y3',1))
    assert n.stand() == vorher


@pytest.mark.parametrize('name', ['Cookie','Authorization'])
def test_credentialheader_erzeugen_keinen_antwortnachweis(y3,name):
    vorher = y3.stand()
    with pytest.raises(PolicyAbgelehnt):
        y3.client.senden('GET',SOURCE,kurs=1,headers={name:'synthetic-private-credential'})
    assert y3.stand() == vorher and not y3.kontext._y3_antworten


def test_clientende_invalidiert_eigene_offene_nachweise(y3):
    a = start(y3)
    y3.client.schliessen()
    vorher = y3.stand()
    try:
        assert isinstance(y3.client.redirect(a,kurs=1),ZielAbgelehnt)
        assert y3.stand() == vorher and not y3.kontext._y3_antworten
    finally: a.close()


def test_zurueckgehaltene_cookieantwort_erzeugt_keinen_nachweis(y3,monkeypatch):
    from panda_sync.netz.antwort import AntwortZurueckgehalten
    antworten=[]
    original=y3.client._transport.sende
    def senden(request):
        r=original(request);antworten.append(r);return r
    monkeypatch.setattr(y3.client._transport,'sende',senden)
    y3.server.route('GET','rr1---sn-test.googlevideo.com','/videoplayback',status=302,
                    header={'Location':TARGET,'Set-Cookie':'invalid=abc'})
    with pytest.raises(AntwortZurueckgehalten): y3.client.senden('GET',SOURCE,kurs=1)
    assert all(a.is_closed for a in antworten) and not y3.kontext._y3_antworten
