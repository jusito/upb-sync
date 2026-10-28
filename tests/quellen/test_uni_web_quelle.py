import hashlib
from pathlib import Path
from datetime import UTC,datetime,timedelta
from dataclasses import replace
import pytest
from panda_sync.ablage.state import State,speichere
from panda_sync.lauf import exit_code
from panda_sync.quellen.uni_web import UniWebRoh,bereite_uni_web_vor,schreibe_uni_web,UniWebQuelle
from panda_sync.termine.modell import Quelle
from panda_sync.termine.speicher import lese
F=Path(__file__).parents[1]/'fixtures'
JETZT=datetime(2026,10,28,10,tzinfo=UTC)


def vorbereiten(u):
    (u.ablage.wurzel/'config').mkdir(exist_ok=True)
    (u.ablage.wurzel/'config/fristen-regeln.yaml').write_bytes((Path(__file__).parents[2]/'config/fristen-regeln.yaml').read_bytes())


def roh():return UniWebRoh((F/'uniweb/termine.html').read_text(),(F/'uniweb/fristen.html').read_text())
def snapshot(u):return {str(p.relative_to(u.ablage.wurzel)):hashlib.sha256(p.read_bytes()).hexdigest() for d in ('data','state') for p in (u.ablage.wurzel/d).rglob('*') if p.is_file()}
def termine(u,sem='WS2026-27'):
    return lese(u.ablage,'allgemein-'+sem,u.ablage.wurzel/'data'/sem/'allgemein/termine.json').termine

def lauf(u,raw=None,jetzt=JETZT,loeschen=False):
    p=bereite_uni_web_vor(u,raw or roh(),jetzt=jetzt);s=State()
    b=schreibe_uni_web(u,p,s,vollstaendig=p.vollstaendig,loeschen=p.vollstaendig if loeschen else frozenset())
    return p,b,s


def test_prepare_pur_und_state_nutzdatei_gleich(d_umgebung):
    u=d_umgebung;vorbereiten(u);vorher=snapshot(u)
    alle_vorher={str(p):p.read_bytes() for p in u.ablage.wurzel.rglob('*') if p.is_file()}
    p=bereite_uni_web_vor(u,roh(),jetzt=JETZT)
    assert snapshot(u)==vorher
    assert {str(p):p.read_bytes() for p in u.ablage.wurzel.rglob('*') if p.is_file()}==alle_vorher
    s=State();assert exit_code(schreibe_uni_web(u,p,s,vollstaendig=p.vollstaendig))==0
    for sem in ('WS2026-27','SS2027'):
        assert (u.ablage.wurzel/f'data/{sem}/allgemein/termine.json').read_bytes()==(u.ablage.wurzel/f'state/termine/allgemein-{sem}.json').read_bytes()
    t=termine(u);assert any(x.id=='uni-web:WS2026-27:vorlesungszeit' for x in t)
    phase=next(x for x in t if x.id=='regeln:WS2026-27:lv-phase-2')
    assert phase.zeit.start.isoformat()=='2026-10-01T08:00:00+02:00' and phase.zeit.ende.isoformat()=='2026-10-31T23:59:00+01:00'
    assert all(not x.verbindlich and x.geltungsbereich for x in t if x.quelle==Quelle.REGELN)
    assert len(s.abrufe['uni-web']['semestergrenzen'])==2

@pytest.mark.parametrize('fehler',['fehlt','ungueltig','bezug'])
def test_regelfehler_kein_teilweises_ersetzen(d_umgebung,fehler):
    u=d_umgebung;vorbereiten(u);lauf(u);alt=[x for x in termine(u) if x.quelle==Quelle.REGELN]
    p=u.ablage.wurzel/'config/fristen-regeln.yaml'
    if fehler=='fehlt':p.unlink()
    elif fehler=='ungueltig':p.write_text('version: 9')
    else:
        import yaml
        d=yaml.safe_load(p.read_text());d['regeln'][0]['beginn']={'bezug':'vorlesungszeit.beginn'};p.write_text(yaml.safe_dump(d))
    raw=replace(roh(),termine=None) if fehler=='bezug' else roh()
    plan,b,_=lauf(u,raw,loeschen=True)
    assert exit_code(b)==1
    assert [x for x in termine(u) if x.quelle==Quelle.REGELN]==alt


def test_w2_warnung_bis_geprueft_und_unvollstaendige_panels(d_umgebung):
    u=d_umgebung;vorbereiten(u);_,_,s=lauf(u);speichere(u.ablage,s)
    raw=replace(roh(),fristen=roh().fristen.replace('15.08.','16.08.'))
    p=bereite_uni_web_vor(u,raw,jetzt=JETZT+timedelta(days=1));assert 'regeln_pruefen' in p.warnungen
    s2=State();schreibe_uni_web(u,p,s2,vollstaendig=p.vollstaendig);speichere(u.ablage,s2)
    p2=bereite_uni_web_vor(u,raw,jetzt=JETZT+timedelta(days=2));assert 'regeln_pruefen' in p2.warnungen
    path=u.ablage.wurzel/'config/fristen-regeln.yaml';path.write_text(path.read_text().replace("'2026-10-27'","'2026-11-01'"))
    assert 'regeln_pruefen' not in bereite_uni_web_vor(u,raw,jetzt=JETZT+timedelta(days=3)).warnungen
    assert exit_code(lauf(u,replace(raw,fristen='<html>Fehler</html>'))[1])==1


def test_uniweb_dry_run_und_mittwoch(d_umgebung,testserver):
    u=d_umgebung;vorbereiten(u)
    for path,name in [('/zv/3-3/studienorganisation/termine/','termine.html'),('/studium/paul-info/fristen-und-termine','fristen.html')]:testserver.route('GET','www.uni-paderborn.de',path,body=(F/'uniweb'/name).read_bytes())
    u.dry_run=True;u.ablage.dry_run=True;before=snapshot(u)
    assert exit_code(UniWebQuelle().synchronisiere(u))==0
    assert snapshot(u)==before and u.ablage.geplant



def test_nur_aktuelles_semester_ohne_vorschau(d_umgebung):
    from bs4 import BeautifulSoup
    u=d_umgebung;vorbereiten(u);soup=BeautifulSoup(roh().termine,'html.parser');aktiv=False
    for row in list(soup.select('table.contenttable')[0].select('tr')):
        if 'Vorschau Sommersemester' in row.get_text():aktiv=True
        if 'Wintersemester' in row.get_text():aktiv=False
        if aktiv:row.decompose()
    p,b,_=lauf(u,replace(roh(),termine=str(soup)))
    assert exit_code(b)==0 and all('SS2027' not in k for k in p.dateien)


def test_regel_loeschen_braucht_freigabe(d_umgebung):
    import yaml
    u=d_umgebung;vorbereiten(u);lauf(u)
    path=u.ablage.wurzel/'config/fristen-regeln.yaml';d=yaml.safe_load(path.read_text());d['regeln']=[r for r in d['regeln'] if r['id']!='lv-abmeldung'];path.write_text(yaml.safe_dump(d))
    lauf(u);assert any(t.id=='regeln:WS2026-27:lv-abmeldung' for t in termine(u))
    lauf(u,loeschen=True);assert not any(t.id=='regeln:WS2026-27:lv-abmeldung' for t in termine(u))


def test_unbekanntes_uniweb_label_als_sonstiges(d_umgebung):
    u=d_umgebung;vorbereiten(u)
    p,b,_=lauf(u,replace(roh(),termine=roh().termine.replace('Vorlesungszeit*','Sonderzeit')))
    assert 'termin_label_unbekannt' in p.warnungen
    assert any(t.typ=='sonstiges' and t.titel=='Sonderzeit' for t in termine(u))



def test_kw_sommerfrist_2028_bleibt_unverbindlich(d_umgebung):
    u=d_umgebung;vorbereiten(u)
    # Synthetischer Semesterrahmen; geprüft wird allein die allgemeine KW-Regel.
    t='<table class="contenttable"><tr><td><strong>Sommersemester 2028</strong></td><td></td></tr><tr><td>Semester</td><td>01.04.2028 - 30.09.2028</td></tr></table>'
    _,b,_=lauf(u,replace(roh(),termine=t),jetzt=datetime(2028,4,28,10,tzinfo=UTC))
    r=next(x for x in termine(u,'SS2028') if x.id=='regeln:SS2028:pruefung-phase-1-kw')
    assert exit_code(b)==0 and r.zeit.ende.isoformat()=='2028-06-28'
    assert r.quelle==Quelle.REGELN and r.verbindlich is False and r.geltungsbereich=='fakultaet-kw'
