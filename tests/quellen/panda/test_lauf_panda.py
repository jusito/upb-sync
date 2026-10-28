import json
from datetime import UTC, datetime

import pytest

from hilfen.panda_routen import HOST, PandaSzenario, ajax_aufrufe
from panda_sync.ablage.state import lade
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.lauf import Zustand, exit_code
from panda_sync.medien.auftrag import MedienErgebnis
from panda_sync.quellen.panda import PandaQuelle

JETZT = datetime(2026,10,28,10,tzinfo=UTC)


def frischer_lauf(u, netz):
    from dataclasses import replace
    from panda_sync.netz.client import PolicyClient
    from panda_sync.netz.kontext import Kontext
    from panda_sync.netz.transport import Transport

    kontext = Kontext()
    return replace(u, kontext=kontext, client=PolicyClient(kontext,u.log,u.register,Transport(netz.umgebogen)))


def fake_medien(monkeypatch, netz, *, fehlerkurs=None):
    calls = []

    def verarbeite(links,u):
        links = tuple(links)
        calls.append(('verarbeite',len(netz.server.anfragen),links))
        return MedienErgebnis(True,frozenset({u.ablage.wurzel/'data/download.pdf'}),())

    def kodiere(u):
        calls.append(('kodiere',len(netz.server.anfragen),()))
        return {980011:MedienErgebnis(fehlerkurs!=980011,frozenset({u.ablage.wurzel/'data/video.mp4'}),())}

    monkeypatch.setattr('panda_sync.medien.sync.verarbeite',verarbeite)
    monkeypatch.setattr('panda_sync.medien.sync.kodiere_ausstehende',kodiere)
    return calls


def test_vier_kurse_positive_rolle_und_kein_lehrenden_exitfehler(panda, netz, monkeypatch):
    u,r = panda
    scenario = PandaSzenario(r,unterabschnitte=True)
    calls = fake_medien(monkeypatch,netz)
    quelle = PandaQuelle(jetzt=JETZT)
    result = quelle.synchronisiere(u)
    assert exit_code(result) == 1
    assert next(b for b in result if b.name=='panda:kurs:980090').fehler == Fehler.ROLLE_UNKLAR
    assert not any('980012' in b.name for b in result)
    assert sum(p.name=='kurs.json' for p in (u.ablage.wurzel/'data').rglob('*')) == 2
    assert len(list((u.ablage.wurzel/'data').rglob('*__s*'))) >= 22
    state = lade(u.ablage)
    assert state.kurse['980012']['rolle'] == 'lehrend'
    assert state.kurse['980090']['rolle'] == 'unklar'
    assert state.kurse['980013']['inprogress']
    assert calls[-1][0] == 'kodiere' and sum(c[0]=='kodiere' for c in calls)==1
    assert calls[-1][1] == len(netz.server.anfragen)
    assert {'data/download.pdf','data/video.mp4'} <= {str(p.relative_to(u.ablage.wurzel)) for p in quelle.bestaetigte_dateien[980011]}
    assert not any(a.pfad.startswith(('/mod/quiz/','/mod/workshop/')) or 'lang=' in a.pfad for a in netz.server.anfragen)
    assert all(a['args']['classification']!='all' for a in ajax_aufrufe(netz.server) if 'classification' in a['args'])
    assert not any(z.get('fehler') in ('rolle_fehlt','a1_fehlt','herkunft_fehlt') for z in netz.logzeilen())
    assert any(z.get('schritt')=='kurs_uebersprungen' and z.get('fehler')=='rolle_lehrend' for z in netz.logzeilen())


def test_einfacher_lauf_produktives_ce_und_integritaet(panda, netz):
    u,r = panda
    scenario = PandaSzenario(r,vier=False)
    result = PandaQuelle(jetzt=JETZT).synchronisiere(u)
    assert exit_code(result)==0
    kurse = list((u.ablage.wurzel/'data').rglob('kurs.json'))
    assert len(kurse)==2
    assert list((u.ablage.wurzel/'data').rglob('termine.json'))
    request_logs = [z for z in netz.logzeilen() if z.get('methode') and z.get('status')]
    assert all(z['regel'] in {f'P{i}' for i in range(1,14)} for z in request_logs)
    assert not any(z.get('fehler') for z in request_logs)


def test_kodierfehler_nur_betroffener_kurs(panda, netz, monkeypatch):
    u,r = panda
    PandaSzenario(r,vier=False)
    fake_medien(monkeypatch,netz,fehlerkurs=980011)
    result = PandaQuelle(jetzt=JETZT).synchronisiere(u)
    assert next(b for b in result if b.name=='panda:kurs:980011').zustand == Zustand.UNVOLLSTAENDIG
    assert next(b for b in result if b.name=='panda:kurs:980013').zustand == Zustand.VOLLSTAENDIG


@pytest.mark.parametrize('bruch',['timeout','login','fremder_kurs','struktur'])
def test_fehlgeschlagene_seite_kurs_unveraendert(panda, netz, monkeypatch, bruch):
    from hilfen.panda_routen import seite
    u,r = panda
    PandaSzenario(r,vier=False)
    fake_medien(monkeypatch,netz)
    alt = u.ablage.wurzel/'data/WS2026-27/alt__980011'
    alt.mkdir(parents=True)
    (alt/'bestand.txt').write_bytes(b'Alter Bestand')
    vorher = {p.relative_to(alt):(p.read_bytes(),p.stat().st_mtime_ns) for p in alt.rglob('*') if p.is_file()}
    if bruch=='timeout':
        netz.server.route('GET',HOST,'/mod/page/view.php',verzoegerung=.1)
        monkeypatch.setattr('panda_sync.netz.client.STANDARD_TIMEOUT',{'connect':.03,'read':.03,'write':.03,'pool':.03})
    elif bruch=='login':
        r.get('/mod/page/view.php',seite('login'))
    elif bruch=='fremder_kurs':
        r.get('/mod/page/view.php',seite('page',980099,9900001,'<div class="box generalbox">x</div>'))
    else:
        r.get('/course/view.php',seite('kurs',980011,'', '<li id="module-9999999"></li>'))
    result = PandaQuelle(jetzt=JETZT).synchronisiere(u)
    assert exit_code(result)==1
    assert vorher == {p.relative_to(alt):(p.read_bytes(),p.stat().st_mtime_ns) for p in alt.rglob('*') if p.is_file()}
    assert not any(p.name=='kurs.json' for p in alt.rglob('*'))


def test_bearbeiten_schalter_nach_rolle_ueberspringt(panda, netz, monkeypatch):
    u,r = panda
    scenario = PandaSzenario(r,vier=False)
    scenario.kursseite_editmode.add(980011)
    fake_medien(monkeypatch,netz)
    result = PandaQuelle(jetzt=JETZT).synchronisiere(u)
    assert exit_code(result)==0
    assert not any(b.name=='panda:kurs:980011' for b in result)
    assert lade(u.ablage).kurse['980011']['rolle']=='lehrend'
    assert not list((u.ablage.wurzel/'data').rglob('*__980011'))


def test_dry_run_kein_schreiben(panda, netz, monkeypatch):
    u,r = panda
    PandaSzenario(r,vier=False)
    fake_medien(monkeypatch,netz)
    u.dry_run = u.ablage.dry_run = True
    result = PandaQuelle(jetzt=JETZT).synchronisiere(u)
    assert exit_code(result)==0
    assert not list((u.ablage.wurzel/'data').iterdir())
    assert not list((u.ablage.wurzel/'state').iterdir())
    assert not list((u.ablage.wurzel/'abgaben').iterdir())


def test_zweiter_lauf_kein_byte_und_keine_mtime_geaendert(panda, netz):
    u,r = panda
    PandaSzenario(r,vier=False)
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(u))==0
    data = u.ablage.wurzel/'data'
    vorher = {p.relative_to(data):(p.read_bytes(),p.stat().st_mtime_ns) for p in data.rglob('*') if p.is_file()}
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(frischer_lauf(u,netz)))==0
    nachher = {p.relative_to(data):(p.read_bytes(),p.stat().st_mtime_ns) for p in data.rglob('*') if p.is_file()}
    assert vorher == nachher


def test_d40_bewertung_feedback_eigene_datei_review_bewahren_und_aktualisieren(panda, netz):
    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    scenario.bewertet.add(9900023)
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(u))==0
    ordner=next((u.ablage.wurzel/'data').rglob('*__m9900023'))
    eigene=ordner/'eigene_abgabe/loesung.txt'
    eigene.parent.mkdir()
    eigene.write_text('Eigene Lösung')
    quiz=next((u.ablage.wurzel/'data').rglob('*__m9900003'))
    review=quiz/'review__a930001.md'
    review.write_text('Alter Review')
    bestand={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in (ordner/'bewertung.json',ordner/'feedback.md',eigene,review)}
    scenario.bewertet.clear()
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(frischer_lauf(u,netz)))==0
    assert bestand=={p:(p.read_bytes(),p.stat().st_mtime_ns) for p in bestand}
    scenario.bewertet.add(9900023)
    scenario.bewertungswert='20'
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(frischer_lauf(u,netz)))==0
    assert json.loads((ordner/'bewertung.json').read_text())['grade']=='20'
    assert eigene.read_text()=='Eigene Lösung' and review.read_text()=='Alter Review'


def test_secrets_aus_allem_ausgegebenen_entfernt(panda, netz, monkeypatch, capsys):
    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    state=scenario.zustaende[980011]
    state['section'][0]['cmlist'].append('9900089')
    state['cm'].append({'id':'9900089','name':'Video','module':'vimp','sectionid':state['section'][0]['id'],'uservisible':True})
    original=scenario.course

    def html(request):
        route=original(request)
        links=r.ersetze('<a href="https://panda.uni-paderborn.de/course/view.php?id=980011&amp;sesskey=<SESSKEY>">Kurs</a><a href="https://videos.uni-paderborn.de/media/embed?key=<VIMP_KEY>">ViMP</a><a href="https://paul.uni-paderborn.de/?ARGUMENTS=<SESSKEY>">PAUL</a>')
        route.body=route.body.replace(b'Abschnittstext',links.encode())
        return route

    r.server.routen[('GET',HOST,'/course/view.php')]=html
    fake_medien(monkeypatch,netz)
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(u))==0
    ausgabe='\n'.join(p.read_text() for name in ('data','state','logs') for p in (u.ablage.wurzel/name).rglob('*') if p.is_file())
    ausgabe+=capsys.readouterr().err
    assert not u.register.enthaelt(ausgabe)
    assert '[Link entfernt]' in ausgabe
    assert all(u.register.enthaelt(r.secrets[k]) for k in ('LOGINTOKEN','SESSKEY','VIMP_KEY','VIMP_TOKEN','AUTHTOKEN'))


def test_ics_lehrendenkurs_auch_ohne_monatsmetadaten_nirgends_exportieren(panda, netz, monkeypatch):
    u,r=panda
    PandaSzenario(r)
    fake_medien(monkeypatch,netz)
    route=r.server.routen[('GET',HOST,'/calendar/export_execute.php')]
    event=b'BEGIN:VEVENT\r\nUID:93009999@panda.uni-paderborn.de\r\nSUMMARY:Lehrendenereignis\r\nCATEGORIES:Tutor\r\nDTSTART:20261108T100000Z\r\nDTEND:20261108T110000Z\r\nEND:VEVENT\r\n'
    route.body=route.body.replace(b'END:VCALENDAR',event+b'END:VCALENDAR')
    PandaQuelle(jetzt=JETZT).synchronisiere(u)
    ausgabe='\n'.join(p.read_text() for p in (u.ablage.wurzel/'data').rglob('*.json'))
    assert 'Lehrendenereignis' not in ausgabe
