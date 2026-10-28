import io
from dataclasses import replace

import pytest

from panda_sync.ablage.ablage import Ablage, PfadUngueltig, SecretInAusgabe
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister
from panda_sync.termine.modell import Quelle, Teilquelle, Typ
from panda_sync.termine.speicher import lese, schreibe
from termine.test_modell import termin


def ablage_fuer(tmp_path, *, dry_run=False):
    register = SecretRegister()
    stderr = io.StringIO()
    log = Log.nur_stderr(register,streng=True,stderr=stderr)
    return Ablage(tmp_path,register,log,dry_run=dry_run),register,log,stderr


def test_state_massgeblich_fallback_und_wiederherstellung(tmp_path):
    ablage,register,_,_ = ablage_fuer(tmp_path)
    pfad = tmp_path/'data/WS2026-27/kurs__c980001/termine.json'
    assert lese(ablage,'kurs-980001',pfad).zustand == 'fehlt'
    schreibe(ablage,register,'kurs-980001',pfad,[termin()])
    state = tmp_path/'state/termine/kurs-980001.json'
    assert state.read_bytes() == pfad.read_bytes()
    pfad.write_text('kein JSON')
    bestand = lese(ablage,'kurs-980001',pfad)
    assert bestand.zustand == 'gueltig' and bestand.termine == (termin(),)
    schreibe(ablage,register,'kurs-980001',pfad,bestand.termine)
    assert state.read_bytes() == pfad.read_bytes()
    state.unlink()
    assert lese(ablage,'kurs-980001',pfad).termine == (termin(),)


@pytest.mark.parametrize('kaputt', ['kein JSON', '{"version":1,"termine":[{"id":"panda:event:1"}]}'])
def test_kaputter_massgeblicher_bestand_sperrt_komplett(tmp_path,kaputt):
    ablage,register,_,stderr = ablage_fuer(tmp_path)
    pfad = tmp_path/'data/WS2026-27/allgemein/termine.json'
    schreibe(ablage,register,'allgemein-WS2026-27',pfad,[termin()])
    state = tmp_path/'state/termine/allgemein-WS2026-27.json'
    state.write_text(kaputt)
    vorher = (state.read_bytes(),pfad.read_bytes())
    bestand = lese(ablage,'allgemein-WS2026-27',pfad)
    assert bestand.zustand == 'gesperrt'
    assert not bestand.termine
    assert (state.read_bytes(),pfad.read_bytes()) == vorher
    assert 'termine_bestand_ungueltig' in stderr.getvalue()


def test_kanonisierung_alle_textfelder_und_secret_atomar(tmp_path):
    ablage,register,_,_ = ablage_fuer(tmp_path)
    pfad = tmp_path/'data/WS2026-27/kurs__c980001/termine.json'
    link = 'https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001&sesskey=EXAMPLE'
    t = termin(titel='Titel '+link,ort=link,geltungsbereich=link,url=link,
               zeit=replace(termin().zeit,rohtext=link))
    schreibe(ablage,register,'kurs-980001',pfad,[t])
    text = pfad.read_text()
    assert 'sesskey' not in text
    assert text.count('https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001') == 5
    assert 'https://panda.uni-paderborn.de' in text
    register.merke('synthetisches-Geheimnis-12345')
    vorher = pfad.read_bytes()
    with pytest.raises(SecretInAusgabe):
        schreibe(ablage,register,'kurs-980001',pfad,[termin(titel='synthetisches-Geheimnis-12345')])
    assert pfad.read_bytes() == vorher
    assert (tmp_path/'state/termine/kurs-980001.json').read_bytes() == vorher


def test_vimp_link_wird_entfernt(tmp_path):
    ablage,register,_,_ = ablage_fuer(tmp_path)
    pfad = tmp_path/'data/WS2026-27/kurs__c980001/termine.json'
    t = termin(titel='Video https://videos.uni-paderborn.de/m/abc',
               url='https://videos.uni-paderborn.de/m/abc')
    schreibe(ablage,register,'kurs-980001',pfad,[t])
    assert 'videos.uni-paderborn.de' not in pfad.read_text()
    assert '[Link entfernt]' in pfad.read_text()


def test_schnittstelle_d_und_dry_run(tmp_path):
    from datetime import date
    from panda_sync.termine import ids
    from panda_sync.termine.modell import Vorbehalt
    from panda_sync.termine.semester import Semestergrenze, name
    ablage,register,_,_ = ablage_fuer(tmp_path,dry_run=True)
    p = termin(id=ids.paul_pruefung_vorlaeufig('L.999.00001','Klausur'),quelle=Quelle.PAUL,
               herkunft=frozenset({Teilquelle.PAUL_PRUEFUNGEN}),typ=Typ.PRUEFUNG,
               vorbehalt=frozenset({Vorbehalt.ID_VORLAEUFIG}))
    r = termin(id=ids.regel('WS2026-27','abmeldung','L.999.00001:Klausur'),quelle=Quelle.REGELN,
               herkunft=frozenset({Teilquelle.REGELN}),verbindlich=False,geltungsbereich='allgemein')
    assert Typ.VORLESUNGSFREI == 'vorlesungsfrei'
    g = Semestergrenze(name('WS',2026),date(2026,10,1),date(2027,3,31))
    assert Semestergrenze.von_json(g.zu_json()) == g
    pfad = tmp_path/'data/WS2026-27/allgemein/stundenplan.json'
    schreibe(ablage,register,'stundenplan-WS2026-27',pfad,[p,r])
    assert not pfad.exists()
    assert len(ablage.geplant) == 2


def test_identische_kanonisierte_bytes_bewahren_state_und_data_mtime(tmp_path):
    ablage,register,_,_ = ablage_fuer(tmp_path)
    pfad=tmp_path/'data/WS2026-27/kurs__980001/termine.json'
    original=termin(titel='Beispiel https://panda.uni-paderborn.de/course/view.php?id=980001&sesskey=EXAMPLE')
    schreibe(ablage,register,'kurs-980001',pfad,[original])
    state=tmp_path/'state/termine/kurs-980001.json'
    vorher={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in (state,pfad)}
    # Unterschiedliche Quell-URL, identische endgültige Ausgabe.
    gleich=replace(original,titel=original.titel.replace('EXAMPLE','OTHER_EXAMPLE'))
    schreibe(ablage,register,'kurs-980001',pfad,[gleich])
    assert vorher=={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in vorher}


@pytest.mark.parametrize('aktion',['veraendert','geloescht'])
def test_noop_repariert_lokale_data_weiter(tmp_path,aktion):
    ablage,register,_,_=ablage_fuer(tmp_path)
    pfad=tmp_path/'data/WS2026-27/kurs__980001/termine.json'
    schreibe(ablage,register,'kurs-980001',pfad,[termin()])
    state=tmp_path/'state/termine/kurs-980001.json'
    vorher=(state.read_bytes(),state.stat().st_mtime_ns)
    if aktion=='veraendert':
        pfad.write_bytes(b'Lokale Aenderung')
    else:
        pfad.unlink()
    schreibe(ablage,register,'kurs-980001',pfad,[termin()])
    assert pfad.read_bytes()==vorher[0]
    assert (state.read_bytes(),state.stat().st_mtime_ns)==vorher


@pytest.mark.parametrize('guard',['secret_name','secret_inhalt','symlink_datei','symlink_parent','fremde_wurzel','struktur'])
def test_gleichheit_umgeht_keinen_guard(tmp_path,guard):
    ablage,register,_,_=ablage_fuer(tmp_path)
    pfad=tmp_path/'data/WS2026-27/kurs__980001/termine.json'
    t=termin(titel='Vertraulicher Titel')
    schreibe(ablage,register,'kurs-980001',pfad,[t])
    vorher=pfad.read_bytes()
    error=PfadUngueltig
    if guard=='secret_name':
        register.merke('WS2026-27')
        error=SecretInAusgabe
    elif guard=='secret_inhalt':
        register.merke('Vertraulicher Titel')
        error=SecretInAusgabe
    elif guard=='symlink_datei':
        target=tmp_path/'kopie.json'
        pfad.rename(target)
        pfad.symlink_to(target)
    elif guard=='symlink_parent':
        target=tmp_path/'kopie'
        pfad.parent.rename(target)
        pfad.parent.symlink_to(target,target_is_directory=True)
    elif guard=='fremde_wurzel':
        ablage.wurzel=tmp_path/'andere_wurzel'
    else:
        object.__setattr__(t,'id','unbekannt')
        error=ValueError
    with pytest.raises(error):
        schreibe(ablage,register,'kurs-980001',pfad,[t])
    assert pfad.read_bytes()==vorher


def test_state_vor_data_und_fehler_stoppt_data(tmp_path,monkeypatch):
    ablage,register,_,_=ablage_fuer(tmp_path)
    pfad=tmp_path/'data/WS2026-27/kurs__980001/termine.json'
    schreibe(ablage,register,'kurs-980001',pfad,[termin()])
    state=tmp_path/'state/termine/kurs-980001.json'
    original=ablage.schreibe_json
    calls=[]

    def aufzeichnen(p,d):
        calls.append(p)
        original(p,d)

    monkeypatch.setattr(ablage,'schreibe_json',aufzeichnen)
    schreibe(ablage,register,'kurs-980001',pfad,[termin(titel='Neu')])
    assert calls==[state,pfad]
    vorher=pfad.read_bytes()

    def kaputt(p,d):
        assert p==state
        raise OSError

    monkeypatch.setattr(ablage,'schreibe_json',kaputt)
    with pytest.raises(OSError):
        schreibe(ablage,register,'kurs-980001',pfad,[termin(titel='Noch neuer')])
    assert pfad.read_bytes()==vorher
