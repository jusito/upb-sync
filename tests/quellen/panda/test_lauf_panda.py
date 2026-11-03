import json
from datetime import UTC, datetime

import pytest

from hilfen.panda_routen import HOST, PandaSzenario, ajax_aufrufe
from panda_sync.ablage.state import lade
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.lauf import Bereich, Zustand, exit_code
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


class _Aufrufe(list):
    kurse = None  # ausgewertete Kurse des letzten Kodierstands


def fake_medien(monkeypatch, netz, *, fehlerkurs=None):
    calls = _Aufrufe()

    def verarbeite(links,u):
        links = tuple(links)
        calls.append(('verarbeite',len(netz.server.anfragen),links))
        return MedienErgebnis(True,frozenset({u.ablage.wurzel/'data/download.pdf'}),())

    def kodierstand(u, kurse, *, pilot=False):
        calls.append(('kodierstand',len(netz.server.anfragen),()))
        calls.kurse = tuple(sorted(kurse))
        return Bereich('panda:kodierung', Zustand.UNVOLLSTAENDIG if fehlerkurs in kurse else Zustand.VOLLSTAENDIG,
                       Fehler.FFMPEG_FEHLER if fehlerkurs in kurse else None)

    monkeypatch.setattr('panda_sync.medien.sync.verarbeite',verarbeite)
    monkeypatch.setattr('panda_sync.medien.kodierung.kodierstand',kodierstand)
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
    assert calls[-1][0] == 'kodierstand' and sum(c[0]=='kodierstand' for c in calls)==1
    assert calls[-1][1] == len(netz.server.anfragen)
    assert calls.kurse == (980011, 980013)  # ausgewertete Kurse, ohne Lehrende und Unklare
    assert {'data/download.pdf'} <= {str(p.relative_to(u.ablage.wurzel)) for p in quelle.bestaetigte_dateien[980011]}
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


def test_kodierfehler_nur_im_meldebereich(panda, netz, monkeypatch):
    """Plan Medien-zweistufig §7.3: ein Kodierfehler macht den Kursbereich nicht mehr unvollständig."""
    u,r = panda
    PandaSzenario(r,vier=False)
    fake_medien(monkeypatch,netz,fehlerkurs=980011)
    result = PandaQuelle(jetzt=JETZT).synchronisiere(u)
    assert next(b for b in result if b.name=='panda:kurs:980011').zustand == Zustand.VOLLSTAENDIG
    assert next(b for b in result if b.name=='panda:kodierung').fehler == Fehler.FFMPEG_FEHLER
    assert exit_code(result) == 1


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


@pytest.mark.parametrize("bruch", ["unbekannt", "unvollstaendig"])
def test_pilot_ohne_vollstaendige_passende_inventur_keine_kursrequests(panda, netz, bruch):
    u, r = panda
    s = PandaSzenario(r, vier=False)
    if bruch == "unvollstaendig":
        original = r.funktionen['core_course_get_enrolled_courses_by_timeline_classification']
        r.funktionen['core_course_get_enrolled_courses_by_timeline_classification'] = lambda a: (
            {'courses': None} if a['classification'] == 'inprogress' else original(a))
    result = PandaQuelle(kurs=980099 if bruch == 'unbekannt' else 980011, jetzt=JETZT).synchronisiere(u)
    assert exit_code(result) == 1
    assert not any(a['methodname'] != 'core_course_get_enrolled_courses_by_timeline_classification'
                   for a in ajax_aufrufe(netz.server))
    assert not any(a.pfad.startswith(('/course/', '/grade/', '/mod/', '/calendar/')) for a in netz.server.anfragen)
    assert not list((u.ablage.wurzel/'data').iterdir())
    assert not list((u.ablage.wurzel/'state').iterdir())


def _bestand(wurzel):
    return {p.relative_to(wurzel): (p.read_bytes(), p.stat().st_mtime_ns)
            for name in ('data', 'state', 'abgaben') for p in (wurzel/name).rglob('*') if p.is_file()}


def test_pilot_nur_gewaehlter_kurs_globale_kalender_allgemein_wiederholung_dryrun(panda, netz):
    from urllib.parse import parse_qs, urlsplit
    u, r = panda
    s = PandaSzenario(r, vier=False)
    # Fremden Bestand und Rolleninfo durch einen vollständigen Lauf anlegen.
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(u)) == 0
    fremd = next((u.ablage.wurzel/'data').rglob('*__980013'))
    vorher = {p:(p.read_bytes(), p.stat().st_mtime_ns) for p in fremd.rglob('*') if p.is_file()}
    rolle = dict(lade(u.ablage).kurse['980013'])
    route = r.server.routen[('GET', HOST, '/calendar/export_execute.php')]
    def event(uid, titel, kategorie):
        return (f'BEGIN:VEVENT\r\nUID:{uid}@panda.uni-paderborn.de\r\nSUMMARY:{titel}\r\n'
                f'CATEGORIES:{kategorie}\r\nDTSTART:20261108T100000Z\r\nDTEND:20261108T110000Z\r\nEND:VEVENT\r\n').encode()
    route.body = route.body.replace(b'END:VCALENDAR',
        event(93009990, 'Ausgewaehlt', s.kurse[980011]['shortname']) +
        event(93009991, 'FremderKurs', 'Langzeitkurs') +
        event(93009992, 'AllgemeinesEvent', 'site') + b'END:VCALENDAR')
    start = len(netz.server.anfragen)
    quelle = PandaQuelle(kurs=980011, jetzt=JETZT)
    assert exit_code(quelle.synchronisiere(frischer_lauf(u, netz))) == 0
    requests = netz.server.anfragen[start:]
    for a in requests:
        if a.pfad.startswith(('/course/', '/grade/')):
            assert parse_qs(urlsplit(a.pfad).query)['id'] == ['980011']
    assert all(a['args'].get('courseid', 980011) in (1, 980011) for req in requests if req.pfad.startswith('/lib/ajax/') for a in json.loads(req.body))
    assert lade(u.ablage).kurse['980013'] == rolle
    assert vorher == {p:(p.read_bytes(), p.stat().st_mtime_ns) for p in vorher}
    assert set(quelle.bestaetigte_dateien) <= {980011}
    texte = '\n'.join(p.read_text() for p in (u.ablage.wurzel/'data').rglob('termine.json'))
    assert 'Ausgewaehlt' in texte and 'AllgemeinesEvent' in texte and 'FremderKurs' not in texte
    assert any(a.pfad.startswith('/calendar/export') for a in requests)
    v = _bestand(u.ablage.wurzel)
    trocken = frischer_lauf(u, netz)
    trocken.dry_run = trocken.ablage.dry_run = True
    assert exit_code(PandaQuelle(kurs=980011, jetzt=JETZT).synchronisiere(trocken)) == 0
    assert _bestand(u.ablage.wurzel) == v



@pytest.mark.parametrize('url_redirect', [False, True])
def test_cli_pilot_durch_produktives_bce_zu_validiertem_bericht(panda, netz, monkeypatch, url_redirect):
    from panda_sync import cli
    from panda_sync.ausgabe.pilotbericht import auswerten
    from panda_sync.netz.transport import Transport
    u, r = panda
    scenario = PandaSzenario(r, vier=False)
    if url_redirect:
        state = scenario.zustaende[980011]
        state['section'][0]['cmlist'].append('9900091')
        state['cm'].append({'id':'9900091','name':'Externer Link','module':'url',
                           'sectionid':state['section'][0]['id'],'uservisible':True})
        netz.server.route('GET', HOST, '/mod/url/view.php', status=303,
                          header={'Location':'https://example.org/zulassiges-ziel'})
    (u.ablage.wurzel/'config').mkdir()
    monkeypatch.setenv('PANDA_ROOT', str(u.ablage.wurzel))
    monkeypatch.setenv('PANDA_LAUF_ID', 'fedcba9876543210')
    monkeypatch.setattr(cli, 'lade_zugang', lambda pfad, register, **kw: u.zugang)
    monkeypatch.setattr(cli, 'Transport', lambda: Transport(netz.umgebogen))
    monkeypatch.setitem(cli.QUELLEN, 'panda', lambda kurs: PandaQuelle(kurs=kurs, jetzt=JETZT))
    assert cli.main(['--quelle', 'panda', '--kurs', '980011']) == 0
    logs = [p for p in (u.ablage.wurzel/'logs').iterdir()
            if p.stat().st_size and json.loads(p.read_text().splitlines()[0])['lauf'] == 'fedcba9876543210']
    assert len(logs) == 1
    bericht = auswerten(logs[0], quelle='panda', kurs=980011, lauf='fedcba9876543210')
    assert bericht['vollstaendig'] is True
    assert bericht['requests']['P2'] == 1
    assert bericht['abgelehnt'] == 0
    assert bericht['wandzeit_ms'] >= 0
    assert bericht['modus'] == 'schreibend'
    assert sum(bericht['requests'].values()) == len(netz.server.anfragen)
    assert not list((u.ablage.wurzel/'data').rglob('*__980013'))
    zeilen = [json.loads(z) for z in logs[0].read_text().splitlines()]
    diagnose = {k:zeilen[0][k] for k in ('zeit','lauf','stufe','quelle')}
    diagnose.update(schritt='netz_body', vergleich='read_error', ids=[980011])
    mit_diagnose = u.ablage.wurzel/'diagnose.log'
    mit_diagnose.write_text('\n'.join(json.dumps(z) for z in [*zeilen[:-1], diagnose, zeilen[-1]])+'\n')
    erweitert = auswerten(mit_diagnose, quelle='panda', kurs=980011)
    assert erweitert == bericht
    for zusatz in ({'methode':'GET'}, {'regel':'P7'}, {'status':200}, {'body':'SyntheticPrivateValue'}):
        mit_diagnose.write_text('\n'.join(json.dumps(z) for z in [*zeilen[:-1], {**diagnose, **zusatz}, zeilen[-1]])+'\n')
        assert not auswerten(mit_diagnose, quelle='panda', kurs=980011)['vollstaendig']
    for bruch in ('methode','host','regel','quelle','status','dauer_ms','requests','fremdregel','doppelt',
                  'abschluss_fehlt','abschluss_doppelt','abschluss_zaehler','abschluss_ablehnungen'):
        kopie = json.loads(json.dumps(zeilen))
        requests = [z for z in kopie if 'methode' in z and 'dauer_ms' in z]
        if bruch in ('methode','host','regel','quelle','status','dauer_ms'):
            for z in requests: del z[bruch]
        elif bruch == 'requests': kopie = [z for z in kopie if 'methode' not in z]
        elif bruch == 'fremdregel': requests[0]['regel'] = 'W1'
        elif bruch == 'doppelt': kopie.insert(1,dict(requests[0]))
        elif bruch == 'abschluss_fehlt': kopie = [z for z in kopie if z.get('schritt') != 'netz_abschluss']
        elif bruch == 'abschluss_doppelt':
            kopie.insert(-1,dict(next(z for z in kopie if z.get('schritt') == 'netz_abschluss')))
        elif bruch in ('abschluss_zaehler','abschluss_ablehnungen'):
            next(z for z in kopie if z.get('schritt') == 'netz_abschluss')['wert' if bruch == 'abschluss_zaehler' else 'anzahl'] += 1
        pfad = u.ablage.wurzel/(bruch+'.log')
        pfad.write_text('\n'.join(json.dumps(z) for z in kopie)+'\n')
        assert auswerten(pfad,quelle='panda',kurs=980011)['vollstaendig'] is False, bruch
    if url_redirect:
        assert any(z.get('schritt') == 'ziel_nur_gelesen' for z in zeilen)
        assert bericht['requests']['P5'] == sum(z.get('regel') == 'P5' and 'dauer_ms' in z for z in zeilen)
        # Derselbe produktive Quellpfad durch die F-Orchestrierung: Erfolg bleibt 0.
        import importlib.util
        from pathlib import Path
        spec = importlib.util.spec_from_file_location('live_check_probe', Path(__file__).resolve().parents[3]/'scripts/runtime/live_check.py')
        runner = importlib.util.module_from_spec(spec); spec.loader.exec_module(runner)
        def quelllauf(args, wurzel, lauf):
            monkeypatch.setenv('PANDA_LAUF_ID', lauf)
            return cli.main(['--quelle','panda','--kurs','980011'])
        monkeypatch.setattr(runner, '_quelllauf', quelllauf)
        monkeypatch.chdir(u.ablage.wurzel)
        assert runner.main(['--quelle','panda','--kurs','980011']) == 0



def test_pilot_bewahrt_globalen_monatsfortschritt_fuer_spaeteren_gesamtlauf(panda, netz, tmp_path):
    from dataclasses import replace
    from panda_sync.ablage.ablage import Ablage
    u, r = panda
    PandaSzenario(r, vier=False)
    jetzt = datetime(2026,11,10,10,tzinfo=UTC)
    event = {'id': 93008881, 'name': 'Nur im Oktober', 'timestart': 1791626400,
             'timeduration': 0, 'eventtype': 'course', 'modulename': '', 'course': {'id': 980013}}
    r.funktionen['core_calendar_get_calendar_monthly_view'] = lambda a: {
        'year': a['year'], 'month': a['month'], 'weeks': [{'days': [{'events': [event]}]}]
        if (a['year'],a['month']) == (2026,10) else []}
    assert exit_code(PandaQuelle(kurs=980011, jetzt=jetzt).synchronisiere(u)) == 0
    pilot_fortschritt = lade(u.ablage).abrufe.get('panda-monatsansicht')
    start = len(netz.server.anfragen)
    assert exit_code(PandaQuelle(jetzt=jetzt).synchronisiere(frischer_lauf(u, netz))) == 0
    aufrufe = [a for req in netz.server.anfragen[start:] if req.pfad.startswith('/lib/ajax/')
               for a in json.loads(req.body) if a['methodname'] == 'core_calendar_get_calendar_monthly_view']
    assert (2026,10) in {(a['args']['year'],a['args']['month']) for a in aufrufe}
    assert pilot_fortschritt is None
    fortschritt = lade(u.ablage).abrufe['panda-monatsansicht']
    fremd = next((u.ablage.wurzel/'data').rglob('*__980013'))/'termine.json'
    termine = json.loads(fremd.read_text())['termine']
    assert any(t['id'] == 'panda:event:93008881' for t in termine)
    # Frischer Gesamtlauf ist die unabhängige Bestands-/Quell-ID-Kontrolle.
    kontrolle = tmp_path/'kontrolle'
    for name in ('data','state','abgaben'): (kontrolle/name).mkdir(parents=True)
    frisch = replace(frischer_lauf(u,netz), ablage=Ablage(kontrolle,u.register,u.log))
    assert exit_code(PandaQuelle(jetzt=jetzt).synchronisiere(frisch)) == 0
    kontrolltermine = json.loads((next((kontrolle/'data').rglob('*__980013'))/'termine.json').read_text())['termine']
    assert termine == kontrolltermine
    assert lade(frisch.ablage).abrufe['panda-monatsansicht'] == fortschritt
    # Ein späterer Pilot darf einen vorhandenen globalen Fortschritt ebenfalls nicht verändern.
    assert exit_code(PandaQuelle(kurs=980011, jetzt=datetime(2026,11,20,10,tzinfo=UTC)).synchronisiere(frischer_lauf(u,netz))) == 0
    assert lade(u.ablage).abrufe['panda-monatsansicht'] == fortschritt


# Kodierstand, Meldebereich panda:kodierung und Gemeldet-Marke (Plan Medien-zweistufig §4.3a, §7.3; M5, M6)

from datetime import timedelta

from panda_sync.ablage import state as zustand
from panda_sync.medien import kodierung

SEIT = '2026-11-03T09:00:00.000000Z'


def _auftrag_im_state(u, k, kurs, *, cmid=None, kopien=()):
    s = lade(u.ablage)
    s.kodierung[k] = {'eingaben':[k], 'quellinhalt_sha256':'1'*64, 'quellpfad':f'vimp/m{cmid or 1}',
                      'version':{'etag':None,'groesse':1,'last_modified':None}, 'quellidentitaet':None,
                      'spuren':[], 'audio':None, 'dauer':None, 'kurs':kurs, 'cmid':cmid,
                      'kopien':[dict(k) for k in kopien], 'seit':SEIT}
    zustand.speichere(u.ablage, s)


def _dienststand(u, *, herzschlag=0, epoche='e'*32, verworfen=(), wiederholungen=None):
    d = zustand.neuer_dienststand()
    d['epoche'] = epoche
    d['herzschlag'] = None if herzschlag is None else zustand.zeitstempel(datetime.now(UTC)-timedelta(minutes=herzschlag))
    d['verworfen'] = [{'nr':nr, 'auftrag':f'{nr:016x}', 'kurs':kurs, 'cmid':cmid, 'fehler':fehler, 'zeit':SEIT}
                      for nr, kurs, cmid, fehler in verworfen]
    d['wiederholungen'] = {f'{nr:016x}':{'nr':nr, 'kurs':kurs, 'cmid':cmid, 'fehler':fehler, 'anzahl':anzahl,
                                         'zuletzt':SEIT} for nr, kurs, cmid, fehler, anzahl in (wiederholungen or ())}
    d['naechste_nr'] = 1 + max([m[0] for m in verworfen] + [m[0] for m in (wiederholungen or ())] + [0])
    zustand.speichere_dienststand(u.ablage, d)


def _zeilen(netz, schritt):
    return [z for z in netz.logzeilen() if z.get('schritt') == schritt]


@pytest.fixture
def ku(panda):
    u, _ = panda
    return u


def test_standzeile_offene_auftraege_bei_aktivem_dienst_vollstaendig(ku, netz):
    _auftrag_im_state(ku, 'a'*16, 980011, cmid=5)
    _auftrag_im_state(ku, 'b'*16, 980013)
    _dienststand(ku, herzschlag=1)
    b = kodierung.kodierstand(ku, {980011, 980013})
    assert b == Bereich('panda:kodierung', Zustand.VOLLSTAENDIG)
    (z,) = _zeilen(netz, 'kodierung_stand')
    assert (z['kennzahl'], z['wert'], z['anzahl'], z['vergleich']) == ('auftraege', 2, 0, 'dienst_aktiv')
    assert z['quelle'] == 'panda'


@pytest.mark.parametrize('herz,erwartet', [('fehlt', 'kodierdienst_fehlt'), ('ungueltig', 'kodierdienst_fehlt'),
                                           (16, 'kodierdienst_still')])
def test_offen_ohne_aktiven_dienst_exit_1(ku, netz, herz, erwartet):
    _auftrag_im_state(ku, 'a'*16, 980011)
    if herz == 'ungueltig':
        (ku.ablage.wurzel/'state/kodierdienst.json').write_text('{"version": 1}')
    elif herz != 'fehlt':
        _dienststand(ku, herzschlag=herz)
    b = kodierung.kodierstand(ku, {980011})
    assert b.zustand == Zustand.UNVOLLSTAENDIG and b.fehler == Fehler(erwartet)
    assert exit_code([b]) == 1
    assert _zeilen(netz, 'kodierung_stand')[0]['vergleich'] == erwartet.replace('kodierdienst', 'dienst')


def test_herzschlag_aelter_15_min_still_mit_gepatchter_uhr(ku, monkeypatch):
    """M11: hängt die Hauptschleife, altert der Herzschlag; nach 15 min meldet der Sync still."""
    _auftrag_im_state(ku, 'a'*16, 980011)
    _dienststand(ku, herzschlag=0)
    assert kodierung.kodierstand(ku, {980011}).zustand == Zustand.VOLLSTAENDIG
    jetzt = datetime.now(UTC)
    monkeypatch.setattr(kodierung, '_jetzt', lambda: jetzt + timedelta(minutes=14))
    assert kodierung.kodierstand(ku, {980011}).zustand == Zustand.VOLLSTAENDIG
    monkeypatch.setattr(kodierung, '_jetzt', lambda: jetzt + timedelta(minutes=15, seconds=1))
    assert kodierung.kodierstand(ku, {980011}).fehler == Fehler.KODIERDIENST_STILL


def test_keine_offenen_auftraege_vollstaendig_ohne_dienst(ku, netz):
    assert kodierung.kodierstand(ku, {980011}) == Bereich('panda:kodierung', Zustand.VOLLSTAENDIG)
    assert _zeilen(netz, 'kodierung_stand')[0]['vergleich'] == 'dienst_fehlt'


def test_verworfene_meldung_einmal_gemeldet_marke_gesetzt(ku, netz):
    _dienststand(ku, verworfen=[(1, 980011, 5, 'ffmpeg_timeout'), (2, 980013, None, 'ffmpeg_fehler')],
                 wiederholungen=[(3, 980011, 6, 'kodierung_absturz', 2)])
    b = kodierung.kodierstand(ku, {980011, 980013})
    assert b.zustand == Zustand.UNVOLLSTAENDIG and b.fehler == Fehler.FFMPEG_TIMEOUT
    zeilen = _zeilen(netz, 'kodierung_meldung')
    assert [(z['stufe'], z['fehler'], z['ids'], z['vergleich']) for z in zeilen] == [
        ('fehler', 'auftrag_verworfen', [980011, 5], 'ffmpeg_timeout'),
        ('fehler', 'auftrag_verworfen', [980013], 'ffmpeg_fehler'),
        ('warnung', 'auftrag_wiederholung', [980011, 6], 'kodierung_absturz')]
    assert _zeilen(netz, 'kodierung_stand')[0]['anzahl'] == 2
    assert lade(ku.ablage).kodiermeldungen == {'980011':{'epoche':'e'*32,'nr':3}, '980013':{'epoche':'e'*32,'nr':2}}
    # Nächster Lauf ohne neue Meldung: vollständig, Exit 0.
    assert kodierung.kodierstand(ku, {980011, 980013}) == Bereich('panda:kodierung', Zustand.VOLLSTAENDIG)
    assert len(_zeilen(netz, 'kodierung_meldung')) == 3


def test_wiederholung_allein_ist_warnung_exit_0(ku, netz):
    _dienststand(ku, wiederholungen=[(1, 980011, 6, 'ablage_schreibfehler', 1)])
    b = kodierung.kodierstand(ku, {980011})
    assert b.zustand == Zustand.VOLLSTAENDIG and exit_code([b]) == 0
    assert _zeilen(netz, 'kodierung_meldung')[0]['stufe'] == 'warnung'


def test_verwerfung_nach_auswertung_kommt_im_naechsten_lauf(ku, netz):
    _dienststand(ku, verworfen=[(1, 980011, None, 'ffmpeg_fehler')])
    kodierung.kodierstand(ku, {980011})
    # Der Dienst verwirft zwischen Auswertung und Laufende einen weiteren Auftrag (höhere nr).
    _dienststand(ku, verworfen=[(1, 980011, None, 'ffmpeg_fehler'), (2, 980011, None, 'video_zu_gross')])
    b = kodierung.kodierstand(ku, {980011})
    assert b.fehler == Fehler.VIDEO_ZU_GROSS and exit_code([b]) == 1
    assert [z['vergleich'] for z in _zeilen(netz, 'kodierung_meldung')] == ['ffmpeg_fehler', 'video_zu_gross']


def test_pilot_meldet_nur_eigenen_kurs_und_zaehlt_nur_eigene_auftraege(ku, netz):
    _auftrag_im_state(ku, 'a'*16, 980013)  # fremder offener Auftrag, Dienst fehlt
    _dienststand(ku, herzschlag=None, verworfen=[(1, 980013, None, 'ffmpeg_fehler')])
    (ku.ablage.wurzel/'state/kodierdienst.json').unlink()
    assert kodierung.kodierstand(ku, {980011}, pilot=True) == Bereich('panda:kodierung', Zustand.VOLLSTAENDIG)
    assert _zeilen(netz, 'kodierung_stand')[0]['wert'] == 0
    _dienststand(ku, herzschlag=0, verworfen=[(1, 980013, None, 'ffmpeg_fehler')])
    assert kodierung.kodierstand(ku, {980011}, pilot=True).zustand == Zustand.VOLLSTAENDIG
    assert lade(ku.ablage).kodiermeldungen == {}
    # Der nächste Lauf mit Kurs 980013 meldet die Verwerfung.
    assert kodierung.kodierstand(ku, {980011, 980013}).fehler == Fehler.FFMPEG_FEHLER
    # Eine Kopie im Pilotkurs zählt als eigener Auftrag.
    _auftrag_im_state(ku, 'c'*16, 980013, kopien=[{'ziel':'data/k.mp4','kurs':980011,'cmid':None}])
    kodierung.kodierstand(ku, {980011}, pilot=True)
    assert _zeilen(netz, 'kodierung_stand')[-1]['wert'] == 1


def test_neue_epoche_meldet_alle_meldungen_des_kurses_neu(ku, netz):
    _dienststand(ku, verworfen=[(1, 980011, None, 'ffmpeg_fehler')])
    kodierung.kodierstand(ku, {980011})
    _dienststand(ku, epoche='f'*32, verworfen=[(1, 980011, None, 'ffmpeg_fehler')])
    assert kodierung.kodierstand(ku, {980011}).fehler == Fehler.FFMPEG_FEHLER
    assert lade(ku.ablage).kodiermeldungen['980011'] == {'epoche':'f'*32, 'nr':1}


def test_dry_run_meldet_marke_bytegleich(ku, netz):
    _dienststand(ku, verworfen=[(1, 980011, None, 'ffmpeg_fehler')])
    zustand.speichere(ku.ablage, lade(ku.ablage))
    vorher = (ku.ablage.wurzel/'state/state.json').read_bytes()
    ku.dry_run = ku.ablage.dry_run = True
    assert kodierung.kodierstand(ku, {980011}).fehler == Fehler.FFMPEG_FEHLER
    assert (ku.ablage.wurzel/'state/state.json').read_bytes() == vorher
    assert len(_zeilen(netz, 'kodierung_stand')) == 1


def test_panda_lauf_mit_offenem_auftrag_ohne_dienst(panda, netz):
    """M5/M6 durch B: Standzeile genau einmal, Bereich panda:kodierung, Kursbereich bleibt vollständig."""
    u, r = panda
    PandaSzenario(r, vier=False)
    _auftrag_im_state(u, 'a'*16, 980011)
    result = PandaQuelle(jetzt=JETZT).synchronisiere(u)
    kod = next(b for b in result if b.name == 'panda:kodierung')
    assert kod.fehler == Fehler.KODIERDIENST_FEHLT and exit_code(result) == 1
    assert all(b.zustand == Zustand.VOLLSTAENDIG for b in result if b.name != 'panda:kodierung')
    assert len(_zeilen(netz, 'kodierung_stand')) == 1
    _dienststand(u, herzschlag=0)
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(frischer_lauf(u, netz))) == 0
