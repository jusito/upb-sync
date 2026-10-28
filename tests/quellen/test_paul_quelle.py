import json
from dataclasses import replace
from datetime import UTC,date,datetime,timedelta
import pytest
from panda_sync.ablage.state import State,speichere
from panda_sync.lauf import exit_code
from panda_sync.quellen.paul import PaulRoh,lese_paul,bereite_paul_vor,schreibe_paul
from panda_sync.termine.modell import Teilquelle,Zuordnung,Unbekannt
from panda_sync.termine.speicher import lese,schreibe
from quellen.test_uni_web_quelle import F,JETZT,vorbereiten,snapshot,termine,lauf as uni_lauf


def raw(pruefungen=None,monate=None):
    return PaulRoh({'WS2026-27':(F/'paul/pruefungen.html').read_text()} if pruefungen is None else pruefungen,{(2026,10):(F/'paul/oktober.ics').read_bytes()} if monate is None else monate)


def lauf(u,r=None,loeschen=False):
    p=bereite_paul_vor(u,r or raw(),jetzt=JETZT);s=State()
    b=schreibe_paul(u,p,s,vollstaendig=p.vollstaendig,loeschen=p.vollstaendig if loeschen else frozenset())
    return p,b,s

def sitzungen(u):return lese(u.ablage,'stundenplan-WS2026-27',u.ablage.wurzel/'data/WS2026-27/allgemein/stundenplan.json').termine


def test_readonly_prepare_c_zeit_modell_ids_und_orte(d_umgebung):
    u=d_umgebung;vorbereiten(u);before=snapshot(u)
    alle_vorher={str(p):p.read_bytes() for p in u.ablage.wurzel.rglob('*') if p.is_file()}
    p=bereite_paul_vor(u,raw(),jetzt=JETZT);assert snapshot(u)==before
    assert {str(p):p.read_bytes() for p in u.ablage.wurzel.rglob('*') if p.is_file()}==alle_vorher
    assert exit_code(schreibe_paul(u,p,State(),vollstaendig=p.vollstaendig))==0
    assert len(sitzungen(u))==12 and all(t.ort=='A 1 101' and t.typ=='veranstaltung' and t.zuordnung==Zuordnung.OFFEN and t.url is None for t in sitzungen(u))
    ts=termine(u);exams=[t for t in ts if t.typ=='pruefung'];assert len(exams)==8
    assert all(t.vorbehalt=={'id-vorlaeufig'} and t.verbindlich for t in exams)
    assert sum(isinstance(t.zeit,Unbekannt) for t in exams)==4
    assert any(t.id.startswith('regeln:WS2026-27:pruefung-abmeldung:') and t.zeit.start==date(2027,2,7) for t in ts)

@pytest.mark.parametrize('anzahl,zuordnung',[(0,'offen'),(1,'sicher'),(2,'offen')])
def test_lv_nur_eindeutig_aus_shortname(d_umgebung,anzahl,zuordnung):
    u=d_umgebung;vorbereiten(u)
    for n in range(anzahl):
        p=u.ablage.wurzel/f'data/WS2026-27/Kurs{n}/kurs.json';p.parent.mkdir(parents=True);p.write_text(json.dumps(dict(id=980001+n,shortname='L.999.00001.WS2627',fullname='Gleicher Titel')))
    lauf(u)
    ts=[t for t in termine(u) if t.lv_nummer=='L.999.00001'];assert ts and all(t.zuordnung==zuordnung for t in ts)
    assert all((t.kurs==980001) if anzahl==1 else t.kurs is None for t in ts)

@pytest.mark.parametrize('freigabe',[False,True])
def test_sitzungen_loeschfreigabe_monat_aussen(d_umgebung,freigabe):
    u=d_umgebung;vorbereiten(u);lauf(u);alt=sitzungen(u)
    import re
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le')
    events=list(re.finditer(r'BEGIN:VEVENT.*?END:VEVENT\r\n',text,re.S));klein=text[:events[-2].start()]+text[events[-1].end():]
    lauf(u,raw(monate={(2026,10):klein.encode('utf-16-le')}),loeschen=freigabe)
    assert len(sitzungen(u))==(10 if freigabe else 12)

@pytest.mark.parametrize('variante',['null','fremde_zeilen','template'])
def test_unbelegte_leerliste_erhaelt_pruefungen_und_t2(d_umgebung,variante):
    u=d_umgebung;vorbereiten(u);lauf(u);alt=termine(u)
    from bs4 import BeautifulSoup
    s=BeautifulSoup(raw().pruefungen['WS2026-27'],'html.parser')
    for tr in s.select('tr.tbdata'):
        if variante=='null':tr.decompose()
        elif variante=='fremde_zeilen':tr['class']='fremd'
    text=str(s).replace('filename: exam_registration.htm','unbekannt') if variante=='template' else str(s)
    p,b,_=lauf(u,raw(pruefungen={'WS2026-27':text}),loeschen=True)
    assert exit_code(b)==1
    assert {t.id for t in termine(u)}=={t.id for t in alt}


def test_getrennte_laeufe_t2_vollstaendig_neu(d_umgebung):
    u=d_umgebung;vorbereiten(u);lauf(u,loeschen=True)
    vorher={t.id for t in termine(u) if 'pruefung-abmeldung' in t.id};assert vorher
    uni_lauf(u,loeschen=True)
    assert {t.id for t in termine(u) if 'pruefung-abmeldung' in t.id}==vorher
    from bs4 import BeautifulSoup
    s=BeautifulSoup(raw().pruefungen['WS2026-27'],'html.parser')
    s.select_one('tr.tbdata').decompose()
    lauf(u,raw(pruefungen={'WS2026-27':str(s)}),loeschen=True)
    nach={t.id for t in termine(u) if 'pruefung-abmeldung' in t.id}
    assert nach<vorher and any(t.id=='regeln:WS2026-27:lv-phase-1' for t in termine(u))

@pytest.mark.parametrize('variante',['geaendert','geloescht','state_kaputt'])
def test_c_state_massgeblich_gesperrt_bleibt(d_umgebung,variante):
    u=d_umgebung;vorbereiten(u);lauf(u)
    p=u.ablage.wurzel/'data/WS2026-27/allgemein/stundenplan.json';s=u.ablage.wurzel/'state/termine/stundenplan-WS2026-27.json';original=s.read_bytes()
    if variante=='geloescht':p.unlink()
    elif variante=='geaendert':p.write_text('lokal')
    else:s.write_text('{"version":1,"termine":[{}]}')
    before=snapshot(u);plan,b,_=lauf(u)
    if variante=='state_kaputt':assert exit_code(b)==1 and snapshot(u)==before
    else:assert p.read_bytes()==s.read_bytes()==original


def test_request_monate_semester_und_keine_aktionslinks(d_umgebung,paul_mock,testserver):
    u=d_umgebung;vorbereiten(u)
    r=lese_paul(u,State(),jetzt=JETZT)
    assert set(r.monate)=={(2026,10),(2026,11),(2026,12),(2027,1),(2027,2),(2027,3)}
    assert set(r.pruefungen)=={'WS2026-27','SS2027'}
    from urllib.parse import parse_qs,urlsplit
    prgs=[parse_qs(urlsplit(a.pfad).query).get('PRGNAME',[''])[0] for a in testserver.anfragen]
    assert not set(prgs)&{'REGEXAM','EXAMUNREG','EXAMDETAILS','COURSEDETAILS','LOGOUT','MONTH','SCHEDULER','ACTION'}
    assert all('policy_verboten' not in p.read_text() for p in (u.ablage.wurzel/'logs').iterdir())


@pytest.mark.parametrize('freigabe',[False,True])
def test_pruefungen_und_regeln_brauchen_eigene_loeschfreigabe(d_umgebung,freigabe):
    u=d_umgebung;vorbereiten(u);lauf(u);alt=termine(u)
    from bs4 import BeautifulSoup
    soup=BeautifulSoup(raw().pruefungen['WS2026-27'],'html.parser');soup.select_one('tr.tbdata').decompose()
    lauf(u,raw(pruefungen={'WS2026-27':str(soup)}),loeschen=freigabe)
    neu=termine(u)
    assert sum(t.typ=='pruefung' for t in neu)==(7 if freigabe else 8)
    assert sum('pruefung-abmeldung' in t.id for t in neu)==sum('pruefung-abmeldung' in t.id for t in alt)-(1 if freigabe else 0)


def test_vergangener_monat_und_semester_werden_nicht_gedeckt(d_umgebung):
    from panda_sync.termine.modell import Datum
    u=d_umgebung;vorbereiten(u);lauf(u)
    alt=replace(sitzungen(u)[0],id='paul:sitzung:999000000000099',zeit=Datum(date(2026,9,20),date(2026,9,20)))
    p=u.ablage.wurzel/'data/WS2026-27/allgemein/stundenplan.json'
    schreibe(u.ablage,u.register,'stundenplan-WS2026-27',p,(*sitzungen(u),alt))
    altsem=u.ablage.wurzel/'data/SS2026/allgemein/termine.json'
    alter_termin=replace(next(t for t in termine(u) if t.typ=='pruefung'),zeit=Datum(date(2026,5,20),date(2026,5,20)))
    schreibe(u.ablage,u.register,'allgemein-SS2026',altsem,(alter_termin,))
    altbytes=altsem.read_bytes()
    lauf(u,loeschen=True)
    assert altsem.read_bytes()==altbytes
    assert (u.ablage.wurzel/'state/termine/allgemein-SS2026.json').read_bytes()==altbytes
    assert alt in sitzungen(u)
    assert len(sitzungen(u))==13


def test_spaete_h4_freigabe_keine_abrufe_keine_loeschung(d_umgebung):
    u=d_umgebung;vorbereiten(u);lauf(u);vorher=sitzungen(u)
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le');leer=(text[:text.index('BEGIN:VEVENT')]+'END:VCALENDAR').encode('utf-16-le')
    p=bereite_paul_vor(u,raw(monate={(2026,10):leer}),jetzt=JETZT)
    voll=p.vollstaendig-{Teilquelle.PAUL_ICS};s=State()
    b=schreibe_paul(u,p,s,vollstaendig=voll,loeschen=voll)
    assert exit_code(b)==1 and sitzungen(u)==vorher and not any(k.startswith('paul-ics:') for k in s.abrufe)
    with pytest.raises(ValueError):schreibe_paul(u,p,s,vollstaendig=voll,loeschen=p.vollstaendig)


@pytest.mark.parametrize('kaputt',['loginseite','fremde_zone'])
def test_teilmonate_loginfehler_und_legitime_nullbestände(d_umgebung,kaputt):
    u=d_umgebung;vorbereiten(u)
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le');leer=(text[:text.index('BEGIN:VEVENT')]+'END:VCALENDAR').encode('utf-16-le')
    defekt=b'<html>Login</html>' if kaputt=='loginseite' else text.replace('CampusNetZeit','FremdeZone').encode('utf-16-le')
    p,b,s=lauf(u,raw(monate={(2026,10):raw().monate[(2026,10)],(2026,11):defekt,(2026,12):leer}))
    assert exit_code(b)==1 and len(sitzungen(u))==12
    assert next(x for x in b if x.name=='paul:sitzungen:2026-12').zustand=='vollstaendig'
    assert next(x for x in b if x.name=='paul:sitzungen:2026-11').zustand=='unvollstaendig'
    assert 'paul-ics:2026-12' in s.abrufe and 'paul-ics:2026-11' not in s.abrufe

@pytest.mark.parametrize('start,end,monat,art,mehrdeutig',[('20261025T023000','20261025T033000',(2026,10),'zeitpunkt',True),('20270328T023000','20270328T033000',(2027,3),'unbekannt',False)])
def test_zeitumstellungen_ueber_c(d_umgebung,start,end,monat,art,mehrdeutig):
    u=d_umgebung;vorbereiten(u)
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le')
    zone=text[:text.index('BEGIN:VEVENT')]
    e='BEGIN:VEVENT\r\nUID:999000000000001\r\nSUMMARY:Synthetisch\r\nDTSTART;TZID=CampusNetZeit:'+start+'\r\nDTEND;TZID=CampusNetZeit:'+end+'\r\nLOCATION:A 1 101\r\nEND:VEVENT\r\nEND:VCALENDAR'
    lauf(u,raw(monate={monat:(zone+e).encode('utf-16-le')}))
    t,=sitzungen(u)
    assert t.zu_json()['zeit']['art']==art
    if art=='zeitpunkt':assert t.zeit.mehrdeutig==mehrdeutig and t.zeit.start.isoformat()=='2026-10-25T02:30:00+02:00'


def test_c7_herkunft_nur_im_selben_lauf(d_umgebung,paul_mock,testserver,tmp_path):
    from panda_sync.netz.client import PolicyAbgelehnt,PolicyClient
    from panda_sync.netz.transport import Transport
    from panda_sync.netz.kontext import Kontext
    from hilfen.testserver import UmbiegenderTransport
    u=d_umgebung;vorbereiten(u);lese_paul(u,State(),jetzt=JETZT)
    stand=len(testserver.anfragen)
    anderer=PolicyClient(Kontext(),u.log,u.register,Transport(UmbiegenderTransport(testserver.port)))
    try:
        with pytest.raises(PolicyAbgelehnt) as e:anderer.senden('GET',paul_mock.filetransfer)
        assert e.value.fehler.value=='herkunft_fehlt' and len(testserver.anfragen)==stand
    finally:anderer.schliessen()


def test_fehler_eines_monats_verhindert_andere_monate_nicht(d_umgebung,paul_mock,testserver):
    from bs4 import BeautifulSoup
    u=d_umgebung;vorbereiten(u);soup=BeautifulSoup(paul_mock.fixture('export.html'),'html.parser')
    soup.select_one('option[value="Y2026M11"]').decompose();paul_mock.formular=str(soup)
    rawdata=lese_paul(u,State(),jetzt=JETZT)
    assert rawdata.monate[(2026,11)] is None and rawdata.fehler['paul:sitzungen:2026-11']=='paul_monat_fehlt'
    assert sum(x is not None for x in rawdata.monate.values())==5
    assert exit_code(lauf(u,rawdata)[1])==1 and len(sitzungen(u))==12


def test_state_grenzen_und_frueher_gewaehltes_semester(d_umgebung,paul_mock,testserver):
    from bs4 import BeautifulSoup
    from urllib.parse import parse_qs,urlsplit
    u=d_umgebung;vorbereiten(u);_,_,s=uni_lauf(u);speichere(u.ablage,s)
    soup=BeautifulSoup(paul_mock.fixture('pruefungen.html'),'html.parser')
    for o in soup.select('option'):
        o.attrs.pop('selected',None)
        if o.get_text(strip=True)=='SS 2026':o['selected']=''
    paul_mock.listen[None]=str(soup)
    r=lese_paul(u,s,jetzt=JETZT)
    assert set(r.pruefungen)=={'WS2026-27','SS2027'}
    prgs=[parse_qs(urlsplit(a.pfad).query).get('PRGNAME') for a in testserver.anfragen]
    assert prgs.count(['EXAMREGISTRATION'])==3
    p=bereite_paul_vor(u,r,jetzt=JETZT)
    assert 'semestergrenzen_ersatz' not in p.warnungen


def test_monatsgrenze_nach_berliner_ortsdatum(d_umgebung,paul_mock):
    u=d_umgebung;vorbereiten(u)
    r=lese_paul(u,State(),jetzt=datetime(2026,10,31,23,30,tzinfo=UTC))
    assert min(r.monate)==(2026,11) and (2026,10) not in r.monate



def test_export_versionswarnungen_bleiben_sichtbar(d_umgebung,paul_mock):
    u=d_umgebung;vorbereiten(u)
    original=paul_mock.fixture
    def fixture(name):
        text=original(name)
        return text.replace('14.10.008','99.0') if name in ('export.html','download.html') else text
    paul_mock.fixture=fixture
    rawdata=lese_paul(u,State(),jetzt=JETZT)
    assert 'paul_version' in bereite_paul_vor(u,rawdata,jetzt=JETZT).warnungen


def test_c7_ohne_c5_delta_null_und_verbotene_links_nie_gemerkt(d_umgebung,paul_mock,testserver):
    from panda_sync.netz.client import PolicyAbgelehnt
    from urllib.parse import urljoin
    from bs4 import BeautifulSoup
    u=d_umgebung;vorbereiten(u)
    with pytest.raises(PolicyAbgelehnt) as e:u.client.senden('GET',paul_mock.filetransfer)
    assert e.value.fehler.value=='herkunft_fehlt' and len(testserver.anfragen)==0
    lese_paul(u,State(),jetzt=JETZT)
    for a in BeautifulSoup(paul_mock.fixture('pruefungen.html'),'html.parser').select('a[href]'):
        assert not u.kontext.herkuenfte(urljoin('https://paul.uni-paderborn.de/scripts/mgrqispi.dll',a['href']))



def einzel_ics(tag='20261102',uid='999000000000098'):
    text=(F/'paul/oktober.ics').read_bytes().decode('utf-16-le')
    return (text[:text.index('BEGIN:VEVENT')]+'BEGIN:VEVENT\r\nUID:'+uid+'\r\nSUMMARY:Synthetisch\r\nDTSTART;TZID=CampusNetZeit:'+tag+'T100000\r\nDTEND;TZID=CampusNetZeit:'+tag+'T110000\r\nLOCATION:A 1 101\r\nEND:VEVENT\r\nEND:VCALENDAR').encode('utf-16-le')


def test_zusaetzlicher_zeitzonenuebergang_blockiert_nur_betroffenen_monat(d_umgebung):
    from panda_sync.termine.abdeckung import deckt
    u=d_umgebung;vorbereiten(u)
    _,_,state=lauf(u,raw(monate={(2026,10):raw().monate[(2026,10)],(2026,11):einzel_ics()}))
    alter_abruf=dict(state.abrufe['paul-ics:2026-11'])
    alt=sitzungen(u);alt_nov=next(t for t in alt if t.zeit.start.month==11)
    text=einzel_ics(uid='999000000000097').decode('utf-16-le')
    kaputt=text.replace('END:STANDARD','RDATE:20260601T030000\r\nEND:STANDARD').encode('utf-16-le')
    p=bereite_paul_vor(u,raw(monate={(2026,10):raw().monate[(2026,10)],(2026,11):kaputt}),jetzt=JETZT+timedelta(days=7))
    b=schreibe_paul(u,p,state,vollstaendig=p.vollstaendig,loeschen=p.vollstaendig);s=state
    bereiche={x.name:x for x in b}
    assert exit_code(b)==1 and bereiche['paul:sitzungen:2026-11'].fehler=='ics_zeitzone'
    assert bereiche['paul:sitzungen:2026-10'].zustand=='vollstaendig'
    assert alt_nov in sitzungen(u) and len(sitzungen(u))==13
    assert not deckt(p.dateien['stundenplan-WS2026-27'].abdeckung[Teilquelle.PAUL_ICS],alt_nov)
    assert s.abrufe['paul-ics:2026-11']==alter_abruf
    assert s.abrufe['paul-ics:2026-10']['abgerufen']=='2026-11-04T10:00:00Z'
    assert s.abrufe['paul-pruefungen:WS2026-27'] and len([t for t in termine(u) if t.typ=='pruefung'])==8


@pytest.mark.parametrize('quelle',['pruefung','sitzung'])
def test_ungueltige_quell_id_schuetzt_nur_betroffenen_bereich(d_umgebung,quelle):
    from bs4 import BeautifulSoup
    from panda_sync.termine.abdeckung import deckt
    u=d_umgebung;vorbereiten(u)
    _,_,state=lauf(u,raw(monate={(2026,10):raw().monate[(2026,10)],(2026,11):einzel_ics()}))
    alte_abrufe={k:dict(v) for k,v in state.abrufe.items()}
    alt=termine(u);alt_nov=next(t for t in sitzungen(u) if t.zeit.start.month==11)
    soup=BeautifulSoup(raw().pruefungen['WS2026-27'],'html.parser')
    if quelle=='pruefung':soup.select_one('tr.tbdata').find_all('td')[2].append('\u200b')
    else:soup.select_one('tr.tbdata').decompose()
    text=raw().monate[(2026,10)].decode('utf-16-le')
    import re
    events=list(re.finditer(r'BEGIN:VEVENT.*?END:VEVENT\r\n',text,re.S))
    oktober=(text[:events[-1].start()]+text[events[-1].end():]).encode('utf-16-le')
    uid='999000000000097'+('\u200b' if quelle=='sitzung' else '')
    ss=BeautifulSoup(raw().pruefungen['WS2026-27'],'html.parser')
    for option in ss.select('option'):
        option.attrs.pop('selected',None)
        if option.get_text(strip=True)=='SS 2027':option['selected']=''
    rawdata=raw(pruefungen={'WS2026-27':str(soup),'SS2027':str(ss)},monate={(2026,10):oktober,(2026,11):einzel_ics(uid=uid)})
    p=bereite_paul_vor(u,rawdata,jetzt=JETZT+timedelta(days=7))
    b=schreibe_paul(u,p,state,vollstaendig=p.vollstaendig,loeschen=p.vollstaendig);s=state
    bereiche={x.name:x for x in b}
    assert exit_code(b)==1
    assert bereiche['paul:sitzungen:2026-10'].zustand=='vollstaendig'
    assert bereiche['paul:pruefungen:SS2027'].zustand=='vollstaendig'
    assert s.abrufe['paul-ics:2026-10']['abgerufen']=='2026-11-04T10:00:00Z'
    assert s.abrufe['paul-pruefungen:SS2027']['abgerufen']=='2026-11-04T10:00:00Z'
    assert len([t for t in sitzungen(u) if t.zeit.start.month==10])==11
    assert len([t for t in termine(u,'SS2027') if t.typ=='pruefung'])==8
    if quelle=='pruefung':
        assert bereiche['paul:pruefungen:WS2026-27'].fehler=='paul_pruefungen_unbekannt'
        assert s.abrufe['paul-pruefungen:WS2026-27']==alte_abrufe['paul-pruefungen:WS2026-27']
        assert Teilquelle.PAUL_PRUEFUNGEN not in p.dateien['allgemein-WS2026-27'].abdeckung
        assert [t for t in termine(u) if t.typ=='pruefung']==[t for t in alt if t.typ=='pruefung']
        assert {t.id for t in termine(u) if 'pruefung-abmeldung' in t.id}=={t.id for t in alt if 'pruefung-abmeldung' in t.id}
        assert bereiche['paul:sitzungen:2026-11'].zustand=='vollstaendig' and alt_nov not in sitzungen(u)
    else:
        assert bereiche['paul:sitzungen:2026-11'].fehler=='ics_ungueltig'
        assert s.abrufe['paul-ics:2026-11']==alte_abrufe['paul-ics:2026-11'] and alt_nov in sitzungen(u)
        assert not deckt(p.dateien['stundenplan-WS2026-27'].abdeckung[Teilquelle.PAUL_ICS],alt_nov)
        assert bereiche['paul:pruefungen:WS2026-27'].zustand=='vollstaendig'
        assert 'paul-pruefungen:WS2026-27' in s.abrufe
        assert len([t for t in termine(u) if t.typ=='pruefung'])==7
