"""Redirects in allen Y3-Abrufphasen; Ressourcen- und Versionsbindung bleiben strikt."""

from urllib.parse import urlsplit

import pytest

from hilfen.medien_routen import range_route
from hilfen.policy_faelle import YT_LINK, VIDEO_A
from hilfen.testserver import Route
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import State, DateiEintrag
from panda_sync.medien.download import Lader, MedienFehler, _quellidentitaet, sha256
from panda_sync.netz.kontext import Herkunft

SOURCE = 'https://rr1---sn-test.googlevideo.com/videoplayback?itag=137'
TARGET = 'https://rr2---sn-test.googlevideo.com/videoplayback?itag=137'
PFAD = 'youtube/'+VIDEO_A


@pytest.fixture
def fall(netz, tmp_path, monkeypatch):
    call = netz.kontext.starte_ytdlp(YT_LINK, 1)
    netz.kontext.merke_link(SOURCE, Herkunft('Y2', aufruf=call.id, video=call.video))
    a = Ablage(tmp_path, netz.register, netz.log)
    antworten = []
    original = netz.client.senden
    def senden(*args, **kw):
        r = original(*args, **kw)
        antworten.append(r)
        if r.status in (301,302,303,307,308):
            def verboten(*args, **kw): raise AssertionError('Redirectbody gelesen')
            r.strom = verboten
        return r
    monkeypatch.setattr(netz.client, 'senden', senden)
    yield Lader(netz.client, a, State()), a, netz, antworten
    assert all(r.geschlossen for r in antworten)
    assert not netz.kontext._y3_antworten and netz.kontext._y3_weiterleitung is None
    netz.kontext.beende_ytdlp(call)


def route(n, url, handler):
    u = urlsplit(url)
    n.server.routen[('GET',u.hostname,u.path)] = handler


def lade(l, a, daten):
    return l.lade_youtube([{'url':SOURCE,'filesize':len(daten),'format_id':'137'}],1,a.wurzel/'data/video.mp4',PFAD)


@pytest.mark.parametrize('mehrere', [False, True])
def test_erst_und_folgeranges_folgen_originalquelle_ohne_extraprobes(fall, mehrere):
    l,a,n,_ = fall
    daten = b'x'*(10*1024*1024+5 if mehrere else 10)
    route(n,SOURCE,lambda req: Route(302,{'Location':TARGET},b'private-redirect-body'))
    route(n,TARGET,range_route(daten))
    ds, vs, gleich = lade(l,a,daten)
    assert not gleich and ds[0].teil.read_bytes() == daten
    assert len(n.server.anfragen) == (6 if mehrere else 4)  # Kopfrunde plus Stücke, je Redirect und Ziel
    assert vs[0]['quellidentitaet'] != _quellidentitaet(SOURCE,PFAD,'137')
    for nr in range(0,len(n.server.anfragen),2):
        x,y = n.server.anfragen[nr:nr+2]
        assert x.header['Range'] == y.header['Range']
        assert x.header['Accept-Encoding'] == y.header['Accept-Encoding'] == 'identity'


def test_ohne_etag_stuecke_an_redirectziel_des_kopfs_gebunden(fall):
    """Plan Medien-zweistufig §10 (M21): ersetzt den Einantwort-Fallback; Kopf und Stücke enden am selben Ziel."""
    l,a,n,_ = fall
    daten = b'x'*(10*1024*1024+5)
    route(n,SOURCE,lambda req: Route(302,{'Location':TARGET},b''))
    route(n,TARGET,range_route(daten, etag=None))
    ds,vs,_ = lade(l,a,daten)
    assert ds[0].teil.read_bytes() == daten
    assert [r.header['Range'] for r in n.server.anfragen] == [
        'bytes=0-0','bytes=0-0','bytes=0-10485759','bytes=0-10485759','bytes=10485760-10485764','bytes=10485760-10485764']
    assert vs[0]['quellidentitaet'] == _quellidentitaet(SOURCE,PFAD,'137',TARGET)
    assert vs[0]['etag'] is None


@pytest.mark.parametrize('bruch', ['terminal','etag','range','gesamt','encoding'])
def test_folgerange_darf_keine_ressource_oder_version_mischen(fall, bruch):
    l,a,n,_ = fall
    daten = b'x'*(10*1024*1024+5)
    nr = 0
    def quelle(req):
        nonlocal nr
        nr += 1
        return Route(302,{'Location':TARGET+('&new=1' if bruch=='terminal' and nr==3 else '')},b'')
    normal = range_route(daten)
    def terminal(req):
        r = normal(req)
        if nr == 3:  # Kopf, erstes Stück, Folgestück
            if bruch == 'etag': r.header['ETag'] = '"new"'
            if bruch == 'range': r.header['Content-Range'] = 'bytes 10485759-10485763/10485765'
            if bruch == 'gesamt': r.header['Content-Range'] = 'bytes 10485760-10485764/10485766'
            if bruch == 'encoding': r.header['Content-Encoding'] = 'gzip'
        return r
    route(n,SOURCE,quelle); route(n,TARGET,terminal)
    a.schreibe(a.wurzel/'data/video.mp4',b'alter bestand')
    with pytest.raises(MedienFehler) as info: lade(l,a,daten)
    assert info.value.fehler.value == 'youtube_version'
    assert info.value.schritt == {'terminal':'youtube_redirect_ressource','etag':'youtube_validator',
        'range':'youtube_range','gesamt':'youtube_gesamtgroesse','encoding':'youtube_encoding'}[bruch]
    assert info.value.__context__ is None and info.value.__cause__ is None
    assert not list((a.wurzel/'state').rglob('*.teil'))
    assert (a.wurzel/'data/video.mp4').read_bytes() == b'alter bestand'


@pytest.mark.parametrize('alt_redirect',[False,True])
def test_direkter_digest_und_cache_gegen_geaendertes_terminal(fall,alt_redirect):
    l,a,n,_ = fall
    daten = b'x'*10
    route(n,SOURCE,range_route(daten))
    if alt_redirect:
        route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
        route(n,TARGET,range_route(daten))
    ds,vs,_ = lade(l,a,daten)
    if not alt_redirect: assert vs[0]['quellidentitaet'] == _quellidentitaet(SOURCE,PFAD,'137')
    ziel = a.wurzel/'data/video.mp4'
    a.schreibe(ziel,b'kodiert')
    l.state.dateien=[DateiEintrag(PFAD,**ds[0].version,sha256=sha256(ziel),lokaler_pfad='data/video.mp4',
                                  kodiert=True,spuren=vs,quellidentitaet=ds[0].quellidentitaet)]
    route(n,SOURCE,lambda req: Route(302,{'Location':TARGET+'&new=1'},b''))
    route(n,TARGET,range_route(daten))
    ds2,vs2,gleich = lade(l,a,daten)
    assert not gleich and ds2 and vs2[0]['quellidentitaet'] != vs[0]['quellidentitaet']


def test_unveraenderter_redirectcache_braucht_keinen_body(fall,monkeypatch):
    l,a,n,antworten=fall
    daten=b'x'*10
    route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
    route(n,TARGET,range_route(daten))
    ds,vs,_=lade(l,a,daten)
    ziel=a.wurzel/'data/video.mp4';a.schreibe(ziel,b'kodiert')
    l.state.dateien=[DateiEintrag(PFAD,**ds[0].version,sha256=sha256(ziel),lokaler_pfad='data/video.mp4',
                                  kodiert=True,spuren=vs,quellidentitaet=ds[0].quellidentitaet)]
    original=n.client.senden
    def senden(*args,**kw):
        r=original(*args,**kw)
        kopfrunde=kw.get('range')==(0,0) or kw.get('headers',{}).get('Range')=='bytes=0-0'
        if r.status==206 and not kopfrunde:
            def verboten(*args,**kw):raise AssertionError('Body bei unverändertem Cache')
            r.strom=verboten
        return r
    monkeypatch.setattr(n.client,'senden',senden)
    vorher=len(n.server.anfragen)
    assert lade(l,a,daten)==([],vs,True)
    assert {r.header['Range'] for r in n.server.anfragen[vorher:]}=={'bytes=0-0'}


@pytest.mark.parametrize('metadatum',['url','sprung'])
def test_quellidentitaet_verwendet_tatsaechlichen_request_statt_mutabler_metadaten(fall,monkeypatch,metadatum):
    l,a,n,_=fall
    route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
    route(n,TARGET,range_route(b'x'*10))
    original=n.client.senden
    def senden(*args,**kw):
        r=original(*args,**kw)
        if r.status==206: setattr(r,metadatum,SOURCE if metadatum=='url' else 0)
        return r
    monkeypatch.setattr(n.client,'senden',senden)
    _,vs,_=lade(l,a,b'x'*10)
    assert vs[0]['quellidentitaet']==_quellidentitaet(SOURCE,PFAD,'137',TARGET)


@pytest.mark.parametrize('location', [None,'https://evil.example/private-synthetic-name', 'https://[private-synthetic-name'])
def test_abgelehnte_redirects_ohne_sensitive_kanal_oder_exceptionkette(fall, location):
    l,a,n,_ = fall
    route(n,SOURCE,lambda req: Route(302,{} if location is None else {'Location':location},b''))
    with pytest.raises(MedienFehler) as info: lade(l,a,b'x'*10)
    assert info.value.fehler.value == 'youtube_version'
    assert info.value.schritt.startswith('youtube_redirect_')
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert len(n.server.anfragen)==1
    assert 'private-synthetic-name' not in str(n.logzeilen())+n.log._stderr.getvalue()+repr(info.value.args)


@pytest.mark.parametrize('spruenge',[5,6])
def test_lader_beachtet_kettenlimit_und_schliesst_alle_antworten(fall,spruenge):
    from urllib.parse import parse_qs
    l,a,n,_ = fall
    def quelle(req):
        nr = int(parse_qs(urlsplit(req.pfad).query).get('hop',['0'])[0])
        if nr < spruenge: return Route(302,{'Location':f'/videoplayback?hop={nr+1}'},b'')
        return range_route(b'x'*10)(req)
    route(n,SOURCE,quelle)
    if spruenge == 5:
        assert lade(l,a,b'x'*10)[0][0].teil.read_bytes() == b'x'*10
    else:
        with pytest.raises(MedienFehler) as info: lade(l,a,b'x'*10)
        assert info.value.schritt == 'youtube_redirect_limit'
    assert len(n.server.anfragen) == (12 if spruenge == 5 else 6)  # Kopf und Stück folgen je der ganzen Kette


@pytest.mark.parametrize('laenge',[9,11])
def test_bodymenge_nach_redirect_bleibt_strikt(fall,monkeypatch,laenge):
    import httpx
    l,a,n,_ = fall
    nr = 0
    def antwort(geprueft):
        nonlocal nr
        nr += 1
        if str(geprueft.anfrage().url) == SOURCE:
            return httpx.Response(302,headers={'Location':TARGET},stream=httpx.ByteStream(b''))
        if geprueft.anfrage().headers.get('Range') == 'bytes=0-0':  # Kopfrunde korrekt
            return httpx.Response(206,headers={'ETag':'"v1"','Content-Range':'bytes 0-0/10'},
                                  stream=httpx.ByteStream(b'x'))
        return httpx.Response(206,headers={'ETag':'"v1"','Content-Range':'bytes 0-9/10'},
                              stream=httpx.ByteStream(b'x'*laenge))
    monkeypatch.setattr(n.client._transport,'sende',antwort)
    with pytest.raises(MedienFehler) as info: lade(l,a,b'x'*10)
    assert info.value.schritt == ('youtube_body_zu_kurz' if laenge==9 else 'youtube_body_zu_lang')
    assert nr==4 and not list((a.wurzel/'state').rglob('*.teil'))


def test_netzfehler_im_zielsprung_schliesst_antwort_ohne_exceptiontext(fall,monkeypatch):
    import httpx
    from panda_sync.netz.antwort import NetzFehler
    l,a,n,_=fall
    route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
    original=n.client._transport.sende
    def senden(request):
        if str(request.anfrage().url)==TARGET: raise httpx.ReadTimeout('synthetic-private-exception-url')
        return original(request)
    monkeypatch.setattr(n.client._transport,'sende',senden)
    with pytest.raises(NetzFehler) as info: lade(l,a,b'x'*10)
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert 'synthetic-private' not in str(n.logzeilen())+n.log._stderr.getvalue()+repr(info.value.args)


def test_roher_headerfehler_nach_redirect_hat_keine_exceptionkette(fall,monkeypatch):
    import httpx
    l,a,n,_=fall
    def antwort(request):
        if str(request.anfrage().url)==SOURCE:
            return httpx.Response(302,headers={'Location':TARGET},stream=httpx.ByteStream(b''))
        return httpx.Response(206,headers={'ETag':'"v1"','Content-Range':'bytes 0-9/10',
                                          'Content-Length':'synthetic-private-header'},stream=httpx.ByteStream(b''))
    monkeypatch.setattr(n.client._transport,'sende',antwort)
    with pytest.raises(MedienFehler) as info: lade(l,a,b'x'*10)
    assert info.value.schritt=='youtube_erstkopf'
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert 'synthetic-private' not in str(n.logzeilen())+n.log._stderr.getvalue()+repr(info.value.args)


def test_fehler_beim_schliessen_des_redirects_schliesst_auch_das_ziel(fall,monkeypatch):
    import httpx
    from panda_sync.netz.antwort import NetzFehler
    l,a,n,_=fall
    route(n,SOURCE,lambda req:Route(302,{'Location':TARGET},b''))
    route(n,TARGET,range_route(b'x'*10))
    original=n.client.senden
    def senden(*args,**kw):
        r=original(*args,**kw)
        if r.status==302:
            close=r._response.close
            def fehler():
                close()
                raise httpx.CloseError('synthetic-private-close-exception')
            r._response.close=fehler
        return r
    monkeypatch.setattr(n.client,'senden',senden)
    with pytest.raises(NetzFehler) as info: lade(l,a,b'x'*10)
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert 'synthetic-private' not in str(n.logzeilen())+n.log._stderr.getvalue()+repr(info.value.args)


@pytest.mark.parametrize('modus',['dry_run','cache','status'])
@pytest.mark.parametrize('beide_fehler',[False,True])
def test_alle_spurantworten_trotz_schliessfehler_schliessen(fall,monkeypatch,modus,beide_fehler):
    """Nie zwei offene Y3-Antworten (Plan Medien-zweistufig §10): der erste Schließfehler beendet die Spur."""
    import httpx
    from panda_sync.netz.antwort import NetzFehler
    l,a,n,antworten=fall
    call=n.kontext.aktueller_aufruf
    source2=SOURCE.replace('137','140');target2=TARGET.replace('137','140')
    n.kontext.merke_link(source2,Herkunft('Y2',aufruf=call.id,video=call.video))
    stroeme=[]
    class Strom(httpx.SyncByteStream):
        def __init__(self,nr,daten):self.nr,self.daten,self.geschlossen=nr,daten,False
        def __iter__(self):yield self.daten
        def close(self):
            self.geschlossen=True
            if self.nr==1:raise httpx.CloseError('synthetic-private-first-close')
            if self.nr==3 and beide_fehler:raise httpx.ReadTimeout('synthetic-private-second-close')
    def senden(geprueft):
        req=geprueft.anfrage()
        kopf=req.headers.get('Range')=='bytes=0-0'
        strom=Strom(len(stroeme),b'x' if kopf else b'x'*10);stroeme.append(strom)
        if req.url.host=='rr1---sn-test.googlevideo.com':
            return httpx.Response(302,headers={'Location':str(req.url.copy_with(host='rr2---sn-test.googlevideo.com'))},stream=strom)
        return httpx.Response(503 if modus=='status' and len(stroeme)==4 else 206,
            headers={'ETag':'"v1"','Content-Range':'bytes 0-0/10' if kopf else 'bytes 0-9/10',
                     'Content-Length':'1' if kopf else '10'},stream=strom)
    monkeypatch.setattr(n.client._transport,'sende',senden)
    ziel=a.wurzel/'data/video.mp4';a.schreibe(ziel,b'alter bestand')
    spuren=[{'url':url,'filesize':10,'format_id':fmt} for url,fmt in ((SOURCE,'137'),(source2,'140'))]
    if modus=='dry_run':a.dry_run=True
    if modus=='cache':
        version={'etag':'"v1"','groesse':10,'last_modified':None}
        vs=[{'format_id':fmt,'quellidentitaet':_quellidentitaet(url,PFAD,fmt,target),**version}
            for url,fmt,target in ((SOURCE,'137',TARGET),(source2,'140',target2))]
        l.state.dateien=[DateiEintrag(PFAD,**version,sha256=sha256(ziel),lokaler_pfad='data/video.mp4',
                                     kodiert=True,spuren=vs,quellidentitaet=vs[0]['quellidentitaet'])]
    with pytest.raises(NetzFehler) as info:l.lade_youtube(spuren,1,ziel,PFAD)
    assert info.value.art=='netz'  # erster bereinigter Fehler bleibt maßgeblich
    assert info.value.__cause__ is None and info.value.__context__ is None
    assert len(stroeme)==len(antworten)==2  # Redirect und Kopf der ersten Spur; danach öffnet keine weitere
    assert all(r.geschlossen for r in antworten) and all(s.geschlossen for s in stroeme)
    assert not n.kontext._y3_antworten and n.kontext._y3_weiterleitung is None
    assert ziel.read_bytes()==b'alter bestand'
    assert 'synthetic-private' not in str(n.logzeilen())+n.log._stderr.getvalue()+repr(info.value.args)


def test_produktiver_panda_youtube_redirect_und_strenger_f_bericht(netz,tmp_path,clips,monkeypatch,capsys):
    import json
    from datetime import UTC,datetime
    from hilfen.panda_routen import PandaRouten,PandaSzenario,HOST
    from hilfen.medien_routen import youtube_replay
    from panda_sync import cli
    from panda_sync.ausgabe.pilotbericht import auswerten
    from panda_sync.geheim.zugang import Zugang
    from panda_sync.netz.transport import Transport
    from panda_sync.quellen.panda import PandaQuelle

    r=PandaRouten(netz.server)
    scenario=PandaSzenario(r,vier=False)
    def seite(req):
        page=scenario.activity(req)
        page.body=page.body.replace(b'<p>Seitentext</p>',f'<a href="{YT_LINK}">Video</a>'.encode())
        return page
    netz.server.routen[('GET',HOST,'/mod/page/view.php')]=seite
    youtube_replay(netz,clips)
    original=netz.server.routen[('GET','rr1---sn-test.googlevideo.com','/videoplayback')]
    privat='synthetic-private-location-value'
    netz.server.routen[('GET','rr1---sn-test.googlevideo.com','/videoplayback')]=lambda req: Route(
        302,{'Location':'https://rr2---sn-test.googlevideo.com'+req.pfad+'&token='+privat},b'')
    netz.server.routen[('GET','rr2---sn-test.googlevideo.com','/videoplayback')]=original
    for name in ('data','state','abgaben','config'): (tmp_path/name).mkdir(exist_ok=True)
    def zugang(pfad,register,**kw):
        z=Zugang('synthetic-operator-name','synthetic-operator-password')
        register.merke(z.benutzer); register.merke(z.passwort)
        return z
    monkeypatch.setenv('PANDA_ROOT',str(tmp_path))
    monkeypatch.setenv('PANDA_LAUF_ID','fedcba9876543210')
    monkeypatch.setattr(cli,'lade_zugang',zugang)
    monkeypatch.setattr(cli,'Transport',lambda: Transport(netz.umgebogen))
    monkeypatch.setitem(cli.QUELLEN,'panda',lambda kurs:PandaQuelle(kurs=kurs,jetzt=datetime(2026,10,28,10,tzinfo=UTC)))
    from panda_sync.ablage import state as zustand
    from panda_sync.ablage.ablage import Ablage
    from panda_sync.geheim.register import SecretRegister
    stand=zustand.neuer_dienststand()  # laufender Kodierdienst (Plan Medien-zweistufig §7.3)
    stand['herzschlag']=zustand.zeitstempel(datetime.now(UTC))
    zustand.speichere_dienststand(Ablage(tmp_path,SecretRegister(),netz.log),stand)
    assert cli.main(['--quelle','panda','--kurs','980011']) == 0
    (log,)= [p for p in (tmp_path/'logs').iterdir() if p.stat().st_size and
              json.loads(p.read_text().splitlines()[0])['lauf']=='fedcba9876543210']
    bericht=auswerten(log,quelle='panda',kurs=980011)
    assert bericht['vollstaendig'] and bericht['requests']['Y3']==8  # je Spur Kopf und ein Stück, je über Redirect
    assert sum(bericht['requests'].values())==len(netz.server.anfragen)
    assert bericht['ffmpeg']['erfolgreich']==0  # kodiert wird nur im Kodierdienst (D58)
    assert len(zustand.lade(Ablage(tmp_path,SecretRegister(),netz.log)).kodierung)==1
    assert privat not in log.read_text()+capsys.readouterr().err
    assert all(privat not in p.read_text() for p in (tmp_path/'state').rglob('*.json'))
    zeilen=[json.loads(z) for z in log.read_text().splitlines()]
    for bruch in ('fehlender_request','diagnose_als_request'):
        kopie=json.loads(json.dumps(zeilen))
        if bruch=='fehlender_request':
            kopie.remove(next(z for z in kopie if z.get('regel')=='Y3' and 'dauer_ms' in z))
        else: next(z for z in kopie if z.get('schritt')=='youtube_redirect')['methode']='GET'
        pfad=tmp_path/(bruch+'.log');pfad.write_text('\n'.join(json.dumps(z) for z in kopie)+'\n')
        assert not auswerten(pfad,quelle='panda',kurs=980011)['vollstaendig']
