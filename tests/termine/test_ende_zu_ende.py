import hashlib
import json
from collections import Counter
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from panda_sync.ablage.state import State
from panda_sync.lauf import exit_code
from panda_sync.termine.modell import Datum, Quelle, Teilquelle, Typ, von_json
from panda_sync.termine.panda import (PandaTermineRoh, PandaZiele, bereite_panda_vor, schreibe_panda)
from panda_sync.termine.speicher import lese, schreibe
from termine.test_modell import termin
from termine.test_panda import JETZT, kursroh, monat, zeile
from termine.test_speicher import ablage_fuer


def umgebung(tmp_path, *, dry_run=False):
    a,r,l,s = ablage_fuer(tmp_path,dry_run=dry_run)
    return SimpleNamespace(ablage=a,register=r,log=l,dry_run=dry_run),s


def ziele(tmp_path):
    return PandaZiele({980001:tmp_path/'data/WS2026-27/A__c980001',
                       980002:tmp_path/'data/WS2026-27/B__c980002'},
                      {'L.999.00001.WS2627':980001})


def roh(*,events=(),kurse=(),ics=b'BEGIN:VCALENDAR\nEND:VCALENDAR',monate=True,jetzt=JETZT):
    m = {'weeks':[{'days':[{'events':list(events)}]}]}
    return PandaTermineRoh(ics,jetzt,{(2026,10):m} if monate else None,jetzt,tuple(kurse))


def event(id=9000001,kurs=980001,cmid=9900001,zeit=None):
    e = monat()['weeks'][0]['days'][0]['events'][0].copy()
    e.update(id=id,course={'id':kurs},url=f'https://panda.uni-paderborn.de/mod/assign/view.php?id={cmid}')
    if zeit:
        e['timestart'] = int(zeit.timestamp())
    return e


def lauf(env,raw,targets,*,loeschen=None,vollstaendig=None,state=None):
    p = bereite_panda_vor(env,raw,targets,jetzt=raw.ics_abgerufen)
    state = State() if state is None else state
    b = schreibe_panda(env,p,state,vollstaendig=p.vollstaendig if vollstaendig is None else vollstaendig,
                       loeschen=p.vollstaendig if loeschen is None else loeschen)
    return p,b,state


def bestand(env,targets,kurs=980001):
    return lese(env.ablage,f'kurs-{kurs}',targets.kurse[kurs]/'termine.json').termine


def hash_dateien(tmp_path):
    return {p.relative_to(tmp_path).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in tmp_path.rglob('*') if p.is_file()}


def test_vorbereiten_schreibt_nichts_e2e_abrufe(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    raw = roh(events=[event()],kurse=[kursroh(zeile())])
    vorher = hash_dateien(tmp_path)
    plan = bereite_panda_vor(env,raw,targets,jetzt=JETZT)
    assert hash_dateien(tmp_path) == vorher
    s = State()
    assert exit_code(schreibe_panda(env,plan,s,vollstaendig=plan.vollstaendig)) == 0
    t, = bestand(env,targets)
    assert t.id == 'panda:event:9000001' and t.typ is Typ.ABGABE
    assert t.herkunft == {Teilquelle.PANDA_MONATSANSICHT,Teilquelle.PANDA_HTML}
    assert 'panda-html:980001' in s.abrufe
    assert s.abrufe['panda-ics']['abgerufen'] == '2026-10-27T10:00:00Z'
    assert s.abrufe['panda-monatsansicht']['von'] == '2026-09-30T22:00:00Z'
    assert (tmp_path/'state/termine/kurs-980001.json').read_bytes() == (targets.kurse[980001]/'termine.json').read_bytes()


@pytest.mark.parametrize('freigabe', ['keine','spaetes_h4','ja'])
def test_loeschfreigaben_und_alter_abruf(tmp_path,freigabe):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    alt = termin(zeit=Datum(date(2026,10,28),date(2026,10,28)))
    aussen = termin(id='panda:event:9000002',zeit=Datum(date(2026,9,1),date(2026,9,1)))
    schreibe(env.ablage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[alt,aussen])
    p,b,s = lauf(env,roh(),targets,loeschen=frozenset() if freigabe != 'ja' else None,
                 vollstaendig=frozenset() if freigabe=='spaetes_h4' else None)
    ts = bestand(env,targets)
    assert {t.id for t in ts} == ({aussen.id} if freigabe=='ja' else {alt.id,aussen.id})
    assert all(t.abgerufen == alt.abgerufen for t in ts)
    assert bool(s.abrufe) == (freigabe != 'spaetes_h4')
    if freigabe == 'spaetes_h4':
        assert exit_code(b) == 1


def test_ungueltige_freigaben_werden_abgelehnt(tmp_path):
    env,_ = umgebung(tmp_path)
    p = bereite_panda_vor(env,roh(monate=False),ziele(tmp_path),jetzt=JETZT)
    with pytest.raises(ValueError):
        schreibe_panda(env,p,State(),vollstaendig=frozenset({Teilquelle.PAUL_ICS}))
    with pytest.raises(ValueError):
        schreibe_panda(env,p,State(),vollstaendig=p.vollstaendig,loeschen=frozenset({Teilquelle.PANDA_MONATSANSICHT}))


@pytest.mark.parametrize('ics,monate', [(b'<html>Login</html>',True),(None,False)])
def test_unvollstaendige_quellen_schuetzen_bestand(tmp_path,ics,monate):
    env,stderr = umgebung(tmp_path)
    targets = ziele(tmp_path)
    alt = termin(herkunft=frozenset({Teilquelle.PANDA_ICS,Teilquelle.PANDA_MONATSANSICHT}))
    schreibe(env.ablage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[alt])
    _,b,s = lauf(env,roh(ics=ics,monate=monate),targets)
    assert exit_code(b) == 1 and bestand(env,targets) == (alt,)
    assert 'panda-ics' not in s.abrufe


def test_aufgabenseite_behalten_nach_bewertung_dann_wegfall(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    row = zeile(label='Letzte Abgabemöglichkeit:',seite='aufgabe')
    lauf(env,roh(kurse=[kursroh(row)]),targets)
    assert bestand(env,targets)[0].typ is Typ.CUTOFF
    lauf(env,roh(kurse=[kursroh(aufgabenseiten=frozenset())]),targets)
    assert len(bestand(env,targets)) == 1
    lauf(env,roh(kurse=[kursroh(cmids=frozenset(),aufgabenseiten=frozenset())]),targets)
    assert not bestand(env,targets)


def test_aufgabenseiten_cm_abloesung_durch_event(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    lauf(env,roh(kurse=[kursroh(zeile(seite='aufgabe'))]),targets)
    assert bestand(env,targets)[0].id == 'panda:cm:9900001:abgabe'
    lauf(env,roh(events=[event()],kurse=[kursroh(aufgabenseiten=frozenset())]),targets)
    assert {t.id for t in bestand(env,targets)} == {'panda:event:9000001'}


def test_html_im_behaltenen_event_ausserhalb_des_fensters(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    alt = termin(typ=Typ.ABGABE,aktivitaet=9900001,kurs=980001,
                 zeit=Datum(date(2026,9,1),date(2026,9,1)))
    schreibe(env.ablage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[alt])
    lauf(env,roh(kurse=[kursroh(zeile())]),targets)
    t, = bestand(env,targets)
    assert t.id == alt.id and t.zeit == alt.zeit
    assert Teilquelle.PANDA_HTML in t.herkunft


@pytest.mark.parametrize('variante', ['vollstaendig', 'ausserhalb', 'monat_fehlt',
                                    'ohne_loeschfreigabe', 'spaetes_h4'])
def test_html_ersetzt_nur_tatsaechlich_geloeschtes_altes_event(tmp_path,variante):
    from panda_sync.termine.zeit import aus_utc
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    altzeit = aus_utc(datetime(2026,9,28,10,tzinfo=UTC) if variante=='ausserhalb'
                      else datetime(2026,10,28,10,tzinfo=UTC))
    alt = termin(typ=Typ.ABGABE,kurs=980001,aktivitaet=9900001,zeit=altzeit,
                 herkunft=frozenset({Teilquelle.PANDA_ICS,Teilquelle.PANDA_MONATSANSICHT,
                                    Teilquelle.PANDA_HTML}))
    pfad = targets.kurse[980001]/'termine.json'
    schreibe(env.ablage,env.register,'kurs-980001',pfad,[alt])
    raw = roh(monate=variante!='monat_fehlt',
              kurse=[kursroh(zeile(wert='Donnerstag, 29. Oktober 2026, 12:00'))])
    vorher = hash_dateien(tmp_path)
    plan = bereite_panda_vor(env,raw,targets,jetzt=JETZT)
    assert hash_dateien(tmp_path) == vorher
    vollstaendig = frozenset() if variante=='spaetes_h4' else plan.vollstaendig
    loeschen = frozenset() if variante in ('ohne_loeschfreigabe','spaetes_h4') else vollstaendig
    schreibe_panda(env,plan,State(),vollstaendig=vollstaendig,loeschen=loeschen)
    t, = bestand(env,targets)
    if variante=='vollstaendig':
        assert t.id == 'panda:cm:9900001:abgabe'
        assert t.zeit.start.isoformat() == '2026-10-29T12:00:00+01:00'
        assert t.herkunft == {Teilquelle.PANDA_HTML}
    else:
        assert t.id == alt.id and t.zeit == alt.zeit
    assert pfad.read_bytes() == (tmp_path/'state/termine/kurs-980001.json').read_bytes()


def test_derselbe_plan_entscheidet_html_join_erst_mit_spaeter_freigabe(tmp_path):
    from panda_sync.termine.zeit import aus_utc
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    alt = termin(typ=Typ.ABGABE,kurs=980001,aktivitaet=9900001,
                 zeit=aus_utc(datetime(2026,10,28,10,tzinfo=UTC)),
                 herkunft=frozenset({Teilquelle.PANDA_ICS,Teilquelle.PANDA_MONATSANSICHT,
                                    Teilquelle.PANDA_HTML}))
    schreibe(env.ablage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[alt])
    raw = roh(kurse=[kursroh(zeile(wert='Donnerstag, 29. Oktober 2026, 12:00'))])
    plan = bereite_panda_vor(env,raw,targets,jetzt=JETZT)
    geplant = dict(plan.dateien)
    schreibe_panda(env,plan,State(),vollstaendig=plan.vollstaendig)
    assert bestand(env,targets)[0].id == alt.id
    schreibe_panda(env,plan,State(),vollstaendig=plan.vollstaendig,loeschen=plan.vollstaendig)
    t, = bestand(env,targets)
    assert t.id == 'panda:cm:9900001:abgabe'
    assert t.zeit.start.isoformat() == '2026-10-29T12:00:00+01:00'
    assert dict(plan.dateien) == geplant


def lauf_mit_aktuellem_und_behaltenem_override(tmp_path):
    from panda_sync.termine.zeit import aus_utc
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    alt = termin(id='panda:event:9000002',typ=Typ.ABGABE,kurs=980001,aktivitaet=9900001,
                 zeit=aus_utc(datetime(2027,10,27,9,tzinfo=UTC)),
                 herkunft=frozenset({Teilquelle.PANDA_ICS,Teilquelle.PANDA_MONATSANSICHT}))
    schreibe(env.ablage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[alt])
    aktuell = event(zeit=datetime(2026,10,28,10,tzinfo=UTC))
    ical = b'BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:9000001@panda.uni-paderborn.de\nSUMMARY:Aktuell\nDTSTART:20261028T100000Z\nEND:VEVENT\nEND:VCALENDAR'
    raw = replace(roh(ics=ical,kurse=[kursroh(zeile(wert='Mittwoch, 27. Oktober 2027, 11:00'))]),
                  monate={(2026,10):monat(aktuell),(2027,10):{'weeks':[]}})
    _,b,_ = lauf(env,raw,targets)
    assert exit_code(b) == 0
    return env,targets,alt


def test_override_html_gleiche_altzeit_geht_vor_aktuellem_event(tmp_path):
    env,targets,alt = lauf_mit_aktuellem_und_behaltenem_override(tmp_path)
    ts = {t.id:t for t in bestand(env,targets)}
    assert set(ts) == {'panda:event:9000001',alt.id}
    assert ts[alt.id].herkunft == alt.herkunft | {Teilquelle.PANDA_HTML}
    assert ts['panda:event:9000001'].herkunft == {Teilquelle.PANDA_ICS,Teilquelle.PANDA_MONATSANSICHT}


@pytest.mark.parametrize('korrekte_herkunft_vorgeben',[False,True])
def test_override_html_herkunft_schuetzt_beim_spaeteren_html_teilausfall(tmp_path,korrekte_herkunft_vorgeben):
    env,targets,alt = lauf_mit_aktuellem_und_behaltenem_override(tmp_path)
    pfad = targets.kurse[980001]/'termine.json'
    if korrekte_herkunft_vorgeben:
        # Kontrollprobe: Bei richtiger Herkunft muss der bestehende Löschschutz greifen.
        ts = [replace(t,herkunft=t.herkunft|{Teilquelle.PANDA_HTML}) if t.id == alt.id else t
              for t in bestand(env,targets)]
        schreibe(env.ablage,env.register,'kurs-980001',pfad,ts)
    spaeter = JETZT+timedelta(days=7)
    raw = replace(roh(jetzt=spaeter,kurse=[kursroh(vollstaendig=False,abgerufen=spaeter)]),
                  monate={(2027,10):{'weeks':[]}})
    _,b,_ = lauf(env,raw,targets)
    assert exit_code(b) == 1
    ts = {t.id:t for t in bestand(env,targets)}
    assert alt.id in ts and ts[alt.id].zeit == alt.zeit
    assert Teilquelle.PANDA_HTML in ts[alt.id].herkunft
    assert pfad.read_bytes() == (tmp_path/'state/termine/kurs-980001.json').read_bytes()


def test_zielwahl_allgemein_und_fremde_quellen(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    general = tmp_path/'data/WS2026-27/allgemein/termine.json'
    p = termin(id='paul:sitzung:42',quelle=Quelle.PAUL,herkunft=frozenset({Teilquelle.PAUL_ICS}))
    r = termin(id='regeln:WS2026-27:test',quelle=Quelle.REGELN,herkunft=frozenset({Teilquelle.REGELN}),verbindlich=False)
    schreibe(env.ablage,env.register,'allgemein-WS2026-27',general,[p,r])
    e = event()
    del e['course']
    lauf(env,roh(events=[e,event(9000002,kurs=980003)]),targets)
    ts = lese(env.ablage,'allgemein-WS2026-27',general).termine
    assert {t.id for t in ts} == {p.id,r.id,'panda:event:9000001'}
    assert all('9000002' not in p.read_text() for p in tmp_path.rglob('termine.json'))


@pytest.mark.parametrize('beschaedigung', ['geaendert','geloescht','kein_json'])
def test_data_aus_state_wiederherstellen_auch_nur_behalten(tmp_path,beschaedigung):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    alt = termin(zeit=Datum(date(2026,9,1),date(2026,9,1)))
    pfad = targets.kurse[980001]/'termine.json'
    schreibe(env.ablage,env.register,'kurs-980001',pfad,[alt])
    if beschaedigung=='geloescht':
        pfad.unlink()
    else:
        pfad.write_text('kein JSON' if beschaedigung=='kein_json' else pfad.read_text().replace('Termin','Lokal'))
    _,b,_ = lauf(env,roh(),targets)
    assert exit_code(b) == 0
    assert bestand(env,targets) == (alt,)
    assert pfad.read_bytes() == (tmp_path/'state/termine/kurs-980001.json').read_bytes()


def test_kaputtes_allgemein_sperrt_auch_fremde_quellen(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    pfad = tmp_path/'data/WS2026-27/allgemein/termine.json'
    schreibe(env.ablage,env.register,'allgemein-WS2026-27',pfad,[termin()])
    state = tmp_path/'state/termine/allgemein-WS2026-27.json'
    data = json.loads(state.read_text())
    data['termine'].append({'id':'kaputt'})
    state.write_text(json.dumps(data))
    vorher = (state.read_bytes(),pfad.read_bytes())
    _,b,_ = lauf(env,roh(),targets)
    assert exit_code(b) == 1
    assert (state.read_bytes(),pfad.read_bytes()) == vorher


@pytest.mark.parametrize('freigabe,gesperrt', [(True,False),(False,False),(True,True)])
def test_zielwechsel_ausserhalb_fenster(tmp_path,freigabe,gesperrt):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    alt = termin(typ=Typ.ABGABE,kurs=980001,aktivitaet=9900001,
                 zeit=Datum(date(2026,9,1),date(2026,9,1)))
    schreibe(env.ablage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[alt])
    if gesperrt:
        schreibe(env.ablage,env.register,'kurs-980002',targets.kurse[980002]/'termine.json',[])
        (tmp_path/'state/termine/kurs-980002.json').write_text('kein JSON')
    lauf(env,roh(events=[event(kurs=980002)]),targets,loeschen=None if freigabe else frozenset())
    assert bool(bestand(env,targets)) == (not freigabe or gesperrt)
    if not gesperrt:
        assert bestand(env,targets,980002)[0].id == alt.id


@pytest.mark.parametrize('fehler_bei',[3,5,7])
def test_gegenseitiger_zielwechsel_schreibabbruch_und_reparatur(tmp_path,monkeypatch,fehler_bei):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    for kurs,id in [(980001,9000001),(980002,9000002)]:
        schreibe(env.ablage,env.register,f'kurs-{kurs}',targets.kurse[kurs]/'termine.json',
                 [termin(id=f'panda:event:{id}',kurs=kurs)])
    original = env.ablage.schreibe_json
    anzahl = 0
    def fehlschlag(pfad,daten):
        nonlocal anzahl
        anzahl += 1
        if anzahl == fehler_bei:
            raise OSError('synthetischer Schreibfehler')
        return original(pfad,daten)
    monkeypatch.setattr(env.ablage,'schreibe_json',fehlschlag)
    raw = roh(events=[event(9000001,980002),event(9000002,980001,9900002)])
    _,b,_ = lauf(env,raw,targets)
    assert exit_code(b) == 1
    ids = Counter(t.id for kurs in targets.kurse for t in bestand(env,targets,kurs))
    assert ids['panda:event:9000001'] >= 1 and ids['panda:event:9000002'] >= 1
    monkeypatch.setattr(env.ablage,'schreibe_json',original)
    _,b,_ = lauf(env,raw,targets)
    assert exit_code(b) == 0
    assert [t.id for t in bestand(env,targets)] == ['panda:event:9000002']
    assert [t.id for t in bestand(env,targets,980002)] == ['panda:event:9000001']


def test_dry_run_und_zweiter_lauf(tmp_path):
    env,_ = umgebung(tmp_path,dry_run=True)
    targets = ziele(tmp_path)
    state = State()
    lauf(env,roh(events=[event()]),targets,state=state)
    assert not hash_dateien(tmp_path) and not state.abrufe
    assert {p.name for _,p in env.ablage.geplant} >= {'termine.json','kurs-980001.json'}
    env.dry_run = env.ablage.dry_run = False
    lauf(env,roh(events=[event()]),targets)
    vorher = bestand(env,targets)[0]
    lauf(env,roh(events=[event()],jetzt=JETZT+timedelta(days=1)),targets)
    nachher = bestand(env,targets)[0]
    assert nachher == replace(vorher,abgerufen=JETZT+timedelta(days=1))


def test_nullbestand_kennzahl_und_monatsstruktur(tmp_path):
    env,stderr = umgebung(tmp_path)
    targets = ziele(tmp_path)
    p,b,_ = lauf(env,roh(),targets)
    assert exit_code(b) == 0
    assert p.kennzahlen[Teilquelle.PANDA_ICS] == 0
    assert 'termine_panda_ics' in stderr.getvalue()
    alt = termin(herkunft=frozenset({Teilquelle.PANDA_MONATSANSICHT}))
    schreibe(env.ablage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',[alt])
    raw = replace(roh(),monate={(2026,10):{}})
    p,b,s = lauf(env,raw,targets)
    assert exit_code(b) == 1
    assert bestand(env,targets) == (alt,)
    assert 'panda-monatsansicht' not in s.abrufe


def test_termin_in_einem_und_300_tagen_angereichert(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    events,ical = [], ['BEGIN:VCALENDAR']
    for i,tage in enumerate((1,300),1):
        start = JETZT+timedelta(days=tage)
        e = event(9000000+i,cmid=9900000+i,zeit=start)
        events.append(e)
        ical += ['BEGIN:VEVENT',f'UID:{9000000+i}@panda.uni-paderborn.de',
                 'SUMMARY:Titel ist kein Typ',start.strftime('DTSTART:%Y%m%dT%H%M%SZ'),'END:VEVENT']
    ical.append('END:VCALENDAR')
    raw = roh(events=events,ics='\n'.join(ical).encode())
    lauf(env,raw,targets)
    ts = bestand(env,targets)
    assert len(ts) == 2
    assert all(t.typ is Typ.ABGABE and t.aktivitaet and t.zuordnung == 'sicher' for t in ts)
    assert all(t.herkunft == {Teilquelle.PANDA_ICS,Teilquelle.PANDA_MONATSANSICHT} for t in ts)


def test_ics_kategorien_und_identitaet_ueber_zielwechsel(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    ical = b'BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:9000001@panda.uni-paderborn.de\nSUMMARY:Alter Titel\nDTSTART:20261101T120000Z\nCATEGORIES:L.999.00001.WS2627\nEND:VEVENT\nEND:VCALENDAR'
    lauf(env,roh(ics=ical),targets)
    t, = bestand(env,targets)
    assert t.kurs == 980001 and t.zuordnung == 'offen' and t.typ is Typ.SONSTIGES
    raw = roh(ics=ical.replace(b'Alter Titel',b'Neuer Titel').replace(b'20261101',b'20261102'),
              events=[event(kurs=980002)])
    lauf(env,raw,targets)
    assert not bestand(env,targets)
    neu, = bestand(env,targets,980002)
    assert neu.id == t.id and neu.titel == 'Neuer Titel' and neu.zeit != t.zeit


def test_ausgeschlossener_kurs_bleibt_bytegleich(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    pfad = tmp_path/'data/WS2026-27/C__c980003/termine.json'
    schreibe(env.ablage,env.register,'kurs-980003',pfad,[termin(kurs=980003)])
    vorher = pfad.read_bytes()
    lauf(env,roh(events=[event(kurs=980003)]),targets)
    assert pfad.read_bytes() == vorher
    assert (tmp_path/'state/termine/kurs-980003.json').read_bytes() == vorher
    assert not bestand(env,targets) and not bestand(env,targets,980002)


def test_ungueltiges_html_blockiert_loeschen_aber_nicht_anderen_kurs(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    alt = termin(id='panda:cm:9900001:abgabe',typ=Typ.ABGABE,aktivitaet=9900001,
                 herkunft=frozenset({Teilquelle.PANDA_HTML}))
    for kurs in targets.kurse:
        schreibe(env.ablage,env.register,f'kurs-{kurs}',targets.kurse[kurs]/'termine.json',[replace(alt,kurs=kurs)])
    raw = roh(kurse=[kursroh(zeile(label='neues Label:')),
                    kursroh(kurs=980002,cmids=frozenset(),aufgabenseiten=frozenset())])
    _,b,s = lauf(env,raw,targets)
    assert exit_code(b) == 1
    assert len(bestand(env,targets)) == 1 and not bestand(env,targets,980002)
    assert 'panda-html:980001' not in s.abrufe and 'panda-html:980002' in s.abrufe


def test_bestandsfixtures_innerhalb_ausserhalb_und_fremde_quellen(tmp_path):
    from termine.test_fixtures import FIXTURES
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    kursbestand = von_json(json.loads((FIXTURES/'bestand_kurs.json').read_text()))
    fremd = von_json(json.loads((FIXTURES/'bestand_allgemein.json').read_text()))
    schreibe(env.ablage,env.register,'kurs-980001',targets.kurse[980001]/'termine.json',kursbestand)
    general = tmp_path/'data/WS2026-27/allgemein/termine.json'
    schreibe(env.ablage,env.register,'allgemein-WS2026-27',general,fremd)
    lauf(env,roh(),targets)
    assert {t.id for t in bestand(env,targets)} == {'panda:event:9200001','panda:event:9200002','panda:cm:9900001:abgabe'}
    assert lese(env.ablage,'allgemein-WS2026-27',general).termine == fremd


def test_override_gleiche_zeit_schlaegt_kleinste_event_id(tmp_path):
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    a,b = event(),event(9000002,zeit=datetime(2026,10,19,9,tzinfo=UTC))
    a['timestart'] = int(datetime(2026,10,19,8,tzinfo=UTC).timestamp())
    _,bereiche,_ = lauf(env,roh(events=[a,b],kurse=[kursroh(zeile())]),targets)
    assert exit_code(bereiche) == 0
    ts = {t.id:t for t in bestand(env,targets)}
    assert Teilquelle.PANDA_HTML not in ts['panda:event:9000001'].herkunft
    assert Teilquelle.PANDA_HTML in ts['panda:event:9000002'].herkunft


def test_november_nachtraeglicher_termin_und_ausfall(tmp_path):
    from panda_sync.termine import monate_zu_lesen
    env,_ = umgebung(tmp_path)
    targets = ziele(tmp_path)
    nov1 = datetime(2026,11,1,12,tzinfo=UTC)
    nov8 = datetime(2026,11,8,12,tzinfo=UTC)
    nov29 = datetime(2026,11,29,12,tzinfo=UTC)
    state = State()
    lauf(env,replace(roh(jetzt=nov1),monate={(2026,11):{'weeks':[]}}),targets,state=state)
    letzter = datetime.fromisoformat(state.abrufe['panda-monatsansicht']['abgerufen'])
    assert monate_zu_lesen(letzter,date(2026,10,1),nov8)[0] == (2026,11)
    erstellt = event(zeit=datetime(2026,11,2,12,tzinfo=UTC))
    raw = replace(roh(events=[erstellt],jetzt=nov8),monate={(2026,11):monat(erstellt)})
    lauf(env,raw,targets,state=state)
    assert len(bestand(env,targets)) == 1
    letzter = datetime.fromisoformat(state.abrufe['panda-monatsansicht']['abgerufen'])
    assert monate_zu_lesen(letzter,date(2026,10,1),nov29)[0] == (2026,11)
