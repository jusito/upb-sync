from hilfen.panda_routen import PandaSzenario, seite
from panda_sync.quellen.panda import PandaQuelle
from tests.quellen.panda.test_lauf_panda import JETZT, fake_medien, frischer_lauf


def test_vier_assignment_zustaende_und_zweistufiges_c_gate(panda, netz, monkeypatch):
    from panda_sync.termine import panda as c
    u,r = panda
    scenario = PandaSzenario(r,vier=False)
    fake_medien(monkeypatch,netz)
    original_vor, original_schreibe = c.bereite_panda_vor, c.schreibe_panda
    rohdaten, schritte = [], []

    def vorbereiten(umgebung, roh, ziele, *, jetzt):
        rohdaten.append(roh)
        schritte.append('vorbereiten')
        return original_vor(umgebung,roh,ziele,jetzt=jetzt)

    def schreiben(umgebung, plan, state, *, vollstaendig, loeschen):
        assert schritte[-1]=='vorbereiten'
        assert loeschen==frozenset() and vollstaendig==plan.vollstaendig
        schritte.append('schreiben')
        return original_schreibe(umgebung,plan,state,vollstaendig=vollstaendig,loeschen=loeschen)

    monkeypatch.setattr(c,'bereite_panda_vor',vorbereiten)
    monkeypatch.setattr(c,'schreibe_panda',schreiben)
    for phase in range(4):
        if phase==1:
            scenario.bewertet.add(9900023)
        elif phase==2:
            scenario.bewertet.clear()
            scenario.assign_daten=False
        elif phase==3:
            r.get('/mod/assign/view.php',seite('assign',980011,9900023,'<div>Unbekannt</div>'))
        PandaQuelle(jetzt=JETZT).synchronisiere(u if phase==0 else frischer_lauf(u,netz))
    assert schritte == ['vorbereiten','schreiben']*4
    kurse = [next(k for k in roh.kurse if k.kurs==980011) for roh in rohdaten]
    assert all(roh.ics.startswith(b'BEGIN:VCALENDAR') and roh.monate for roh in rohdaten)
    assert all(k.cmids==frozenset({9900001,9900023,9900003,9900004,9900061}) for k in kurse)
    assert kurse[0].aufgabenseiten==frozenset({9900023})
    assert {d.label for d in kurse[0].daten if d.seite=='aufgabe'}=={'Öffnet:','Letzte Abgabemöglichkeit:'}
    assert kurse[1].aufgabenseiten==frozenset() and not any(d.seite=='aufgabe' for d in kurse[1].daten)
    assert kurse[2].aufgabenseiten==frozenset({9900023}) and not any(d.seite=='aufgabe' for d in kurse[2].daten)
    assert kurse[3].aufgabenseiten==frozenset() and not kurse[3].vollstaendig


def test_unerkannte_kursseite_keine_html_vollstaendigkeit(panda, netz, monkeypatch):
    u,r = panda
    PandaSzenario(r,vier=False)
    fake_medien(monkeypatch,netz)
    gesehen=[]
    from panda_sync.termine import panda as c
    original=c.bereite_panda_vor

    def vor(u,roh,ziele,*,jetzt):
        gesehen.extend(roh.kurse)
        assert 980011 not in ziele.kurse
        return original(u,roh,ziele,jetzt=jetzt)

    monkeypatch.setattr(c,'bereite_panda_vor',vor)
    r.get('/course/view.php',seite('kurs',980011,inhalt='<p>Leer</p>'))
    PandaQuelle(jetzt=JETZT).synchronisiere(u)
    assert not next(k for k in gesehen if k.kurs==980011).vollstaendig
