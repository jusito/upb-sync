"""Unabhängige Reviewfälle APB-R1–R5 und ihre normalen Gegenkontrollen."""

from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from hilfen.medien_routen import range_route
from hilfen.panda_routen import HOST, PANDA, PandaSzenario, seite
from medien.conftest import clips
from panda_sync.ablage.ablage import PfadUngueltig
from panda_sync.ablage.state import State, lade
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.lauf import exit_code
from panda_sync.medien.auftrag import Art
from panda_sync.netz.antwort import Antwort
from panda_sync.netz.kontext import YtDlpAbgelehnt
from panda_sync.netz.unterprozess import FfmpegFehler
from panda_sync.quellen.panda import PandaQuelle
from panda_sync.quellen.panda.aktivitaeten import AktivitaetsSeite
from panda_sync.quellen.panda.kursliste import KursEintrag
from panda_sync.quellen.panda.schreiben import pfade_fuer, schreibe_kurs
from tests.quellen.panda.test_lauf_panda import JETZT, fake_medien, frischer_lauf
from tests.quellen.panda.test_schreiben import struktur


@pytest.mark.parametrize('symlink', [True, False])
def test_r1_verschobene_ausgabe_vor_noop_erneut_pruefen(panda, monkeypatch, symlink):
    u,_=panda
    kurs=KursEintrag(980011,'Alt.WS2627','Kurs',0,True)
    s=struktur()
    state=State()
    soup=BeautifulSoup('', 'html.parser')
    seiten={9900001:AktivitaetsSeite('<p>Aufgabentext</p>')}
    vorher=pfade_fuer(u.ablage,kurs,'WS2026-27',s)
    schreibe_kurs(u,kurs,'WS2026-27',s,vorher,soup,seiten,{},(),state)
    alt=vorher.aktivitaeten[9900001]/'anweisung.md'
    inhalt,mtime=alt.read_bytes(),alt.stat().st_mtime_ns
    extern=u.ablage.wurzel.parent/(u.ablage.wurzel.name+'-extern.md')
    extern.write_bytes(inhalt)
    if symlink:
        alt.unlink()
        alt.symlink_to(extern)
    neu=replace(kurs,shortname='Neu.WS2627')
    ziele=pfade_fuer(u.ablage,neu,'WS2026-27',s)
    reads=[]
    original=Path.read_bytes

    def gelesen(p):
        if p.is_symlink():
            reads.append(p)
        return original(p)

    monkeypatch.setattr(Path,'read_bytes',gelesen)
    if symlink:
        with pytest.raises(PfadUngueltig):
            schreibe_kurs(u,neu,'WS2026-27',s,ziele,soup,seiten,{},(),state)
        assert not reads
        assert extern.read_bytes()==inhalt
    else:
        schreibe_kurs(u,neu,'WS2026-27',s,ziele,soup,seiten,{},(),state)
        ziel=ziele.aktivitaeten[9900001]/'anweisung.md'
        assert ziel.read_bytes()==inhalt and ziel.stat().st_mtime_ns==mtime
        assert not vorher.kurs.exists()


def _forum(scenario):
    state=scenario.zustaende[980011]
    state['section'][0]['cmlist'].append('9900090')
    state['cm'].append({'id':'9900090','name':'News','module':'forum',
                        'sectionid':state['section'][0]['id'],'uservisible':True})


@pytest.mark.parametrize('ux,mode,ok', [(None,None,True),('0',None,True),(None,'1',True),
                                     ('0','1',True),(None,'4',False),('1',None,False)])
def test_r2_fehlende_praeferenzen_im_vollpfad(panda, netz, monkeypatch, ux, mode, ok):
    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    _forum(scenario)
    r.funktionen['core_user_get_user_preferences']=lambda a: {'preferences':[{
        'name':a['name'],'value':ux if a['name']=='forum_useexperimentalui' else mode}], 'warnings':[]}
    fake_medien(monkeypatch,netz)
    result=PandaQuelle(jetzt=JETZT).synchronisiere(u)
    assert exit_code(result)==(0 if ok else 1)
    assert bool(list((u.ablage.wurzel/'data').rglob('*__980011/kurs.json')))==ok
    assert any(a.pfad.startswith('/mod/forum/view.php') for a in netz.server.anfragen)==ok
    assert not any(b'core_user_set_' in a.body or b'core_user_update_' in a.body for a in netz.server.anfragen)


def test_r3_p4_beschreibungen_aller_aktivitaeten_ohne_detailverlust(panda, netz, monkeypatch):
    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    original=scenario.course
    datei=PANDA+'/pluginfile.php/960001/mod_quiz/intro/0/hinweise.pdf'

    def course(request):
        route=original(request)
        for cmid,text in [(9900003,'Quizhinweis'),(9900001,'Seitenhinweis'),(9900023,'Aufgabenhinweis')]:
            node=f'<div class="activity-altcontent activity-description"><p>{text}</p>'
            if cmid==9900003:
                node+=f'<a href="{datei}">Anhang</a>'
            node+='</div>'
            route.body=route.body.replace(f'id="module-{cmid}">'.encode(),f'id="module-{cmid}">{node}'.encode())
        return route

    r.server.routen[('GET',HOST,'/course/view.php')]=course
    calls=fake_medien(monkeypatch,netz)
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(u))==0
    markdown='\n'.join(p.read_text() for p in (u.ablage.wurzel/'data').rglob('*.md'))
    assert 'Quizhinweis' in markdown and 'Seitenhinweis' in markdown
    detail=next((u.ablage.wurzel/'data').rglob('*__m9900001/anweisung.md'))
    assert 'Seitentext' in detail.read_text()
    assert not any(a.pfad.startswith(('/mod/quiz/view.php','/mod/quiz/review.php')) for a in netz.server.anfragen)
    links=[l for _,_,ls in calls for l in ls if l.url==datei]
    assert len(links)==1 and links[0].ordner.name.endswith('__m9900003')
    assert u.kontext.herkuenfte(datei)[0].regel=='P4'
    with u.client.senden('GET',datei,kurs=980011):
        pass
    aufgabe=next((u.ablage.wurzel/'data').rglob('*__m9900023/anweisung.md'))
    alt=(aufgabe.read_bytes(),aufgabe.stat().st_mtime_ns)
    scenario.bewertet.add(9900023)
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(frischer_lauf(u,netz)))==0
    assert (aufgabe.read_bytes(),aufgabe.stat().st_mtime_ns)==alt
    assert not any(a.pfad.startswith(('/mod/quiz/view.php','/mod/quiz/review.php')) for a in netz.server.anfragen)


@pytest.mark.parametrize('ziel,video', [
    ('https://www.youtube.com/watch?v=abcdefghijk',True),
    ('https://youtu.be/abcdefghijk',True),
    ('https://example.org/watch?v=abcdefghijk',False),
    ('https://www.youtube.com/playlist?list=PLsynthetisch',False),
    # E canonicalisiert eine explizite Video-ID und setzt noplaylist=True.
    ('https://www.youtube.com/watch?v=abcdefghijk&list=PLsynthetisch',True),
    ('https://www.youtube.com/channel/synthetisch',False),
])
def test_r4_url_redirect_videoauftrag_oder_nur_linkdaten(panda, netz, monkeypatch, ziel, video):
    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    scenario.zustaende[980013]['cm'][0]['module']='url'
    netz.server.route('GET',HOST,'/mod/url/view.php',status=303,header={'Location':ziel})
    calls=fake_medien(monkeypatch,netz)
    assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(u))==0
    links=[l for _,_,ls in calls for l in ls if l.art==Art.YOUTUBE]
    assert bool(links)==video
    assert all(a.host==HOST for a in netz.server.anfragen)
    if video:
        assert links[0].url==ziel and u.kontext.herkuenfte(ziel)[0].regel=='P5'
        aufruf=u.kontext.starte_ytdlp(ziel,980013)
        assert aufruf.start_url=='https://www.youtube.com/watch?v=abcdefghijk'
        u.kontext.beende_ytdlp(aufruf)
    else:
        with pytest.raises(YtDlpAbgelehnt):
            u.kontext.starte_ytdlp(ziel,980013)


def _aktiver_dienst(u):
    """Laufender Kodierdienst mit frischem Herzschlag (Plan Medien-zweistufig §7.3)."""
    from datetime import UTC, datetime
    from panda_sync.ablage import state as zustand
    stand=zustand.lade_dienststand(u.ablage) or zustand.neuer_dienststand()
    stand['herzschlag']=zustand.zeitstempel(datetime.now(UTC))
    zustand.speichere_dienststand(u.ablage,stand)


def _dienst(u, monkeypatch, *, encodes, scheitert):
    """Dienst arbeitet die Warteschlange ab; zählt Kodierungen, optional mit Kodierfehler (D63)."""
    from contextlib import contextmanager
    from hilfen.kodierdienst import kodiere_auftraege
    from panda_sync.medien import kodierdienst
    original=kodierdienst.kodiere_strom

    @contextmanager
    def zaehle(*args,**kwargs):
        encodes.append(args[0])
        if scheitert:
            raise FfmpegFehler(Fehler.FFMPEG_FEHLER)
        with original(*args,**kwargs) as strom:
            yield strom

    with monkeypatch.context() as m:
        m.setattr(kodierdienst,'kodiere_strom',zaehle)
        return kodiere_auftraege(u.ablage)


def test_r4_youtube_redirect_mit_produktivem_e_exportiert_video(panda, netz, clips, monkeypatch):
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK

    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    scenario.zustaende[980013]['cm'][0]['module']='url'
    netz.server.route('GET',HOST,'/mod/url/view.php',status=303,header={'Location':YT_LINK})
    youtube_replay(netz,clips)
    _aktiver_dienst(u)
    quelle=PandaQuelle(jetzt=JETZT)
    assert exit_code(quelle.synchronisiere(u))==0
    (ziel,)=quelle.ausstehende_dateien[980013]
    assert not ziel.exists() and any(a.host.endswith('googlevideo.com') for a in netz.server.anfragen)
    assert _dienst(u,monkeypatch,encodes=[],scheitert=False).dateien=={ziel}
    (video,)=list((u.ablage.wurzel/'data').rglob('*.mp4'))
    assert video==ziel and video.stat().st_size>0


@pytest.mark.parametrize('erstes_encoding_fehlt', [False,True])
def test_r5_zweiter_kurs_bewegt_nach_erstem_e_aufruf_keine_neuladung(panda, netz, clips, monkeypatch, erstes_encoding_fehlt):
    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    scenario.zustaende[980013]['cm'][0]['module']='resource'
    second='/pluginfile.php/960001/mod_resource/content/0/datei9900045.pdf'
    first='/pluginfile.php/960001/mod_page/content/0/erstes.mp4'
    for path in (first,second):
        netz.server.routen[('GET',HOST,path)]=range_route(clips['aac'].read_bytes(),**{'Content-Type':'video/mp4'})
    original_activity=scenario.activity
    phase=[0]

    def activity(request):
        route=original_activity(request)
        if phase[0] and 'id=9900001' in request.pfad:
            route.body=route.body.replace(b'Seitentext',f'Seitentext <video src="{PANDA+first}"></video>'.encode())
        return route

    r.server.routen[('GET',HOST,'/mod/page/view.php')]=activity
    encodes,bodies,queues=[],[],[]
    original_strom=Antwort.strom

    def strom(antwort,*args,**kwargs):
        if antwort.regel=='P7':
            bodies.append(antwort.url)
        yield from original_strom(antwort,*args,**kwargs)

    monkeypatch.setattr(Antwort,'strom',strom)
    _aktiver_dienst(u)
    counts=[]
    previous=None
    unveraendert=None
    requests=[]
    for n in range(3):
        phase[0]=n
        if n==1:
            scenario.kurse[980013]['shortname']='Langzeitkurs umbenannt'
        lauf=u if n==0 else frischer_lauf(u,netz)
        result=PandaQuelle(jetzt=JETZT).synchronisiere(lauf)
        # Ein verworfener Auftrag erscheint im folgenden PANDA-Lauf als Meldung (D63).
        assert exit_code(result)==(1 if n==1 and erstes_encoding_fehlt else 0)
        state=lade(lauf.ablage)
        assert all(teil.is_file() for a in state.kodierung.values()
                   for teil in (lauf.ablage.wurzel/'state/teile'/f'{e}.teil' for e in a['eingaben']))
        queues.append(sorted(a['kurs'] for a in state.kodierung.values()))
        if n>=1:
            current=next((lauf.ablage.wurzel/'data').rglob('*__980013'))
            assert current!=previous and not previous.exists()
            assert all(not (lauf.ablage.wurzel/e.lokaler_pfad).is_relative_to(previous) for e in state.dateien)
            assert all(not (lauf.ablage.wurzel/t['ziel']).is_relative_to(previous) for t in state.teile.values())
            assert all(not p.is_relative_to(previous) for p in lauf._medien_lauf.belegt)
        _dienst(lauf,monkeypatch,encodes=encodes,scheitert=erstes_encoding_fehlt and n==0)
        state=lade(lauf.ablage)
        assert not state.kodierung and not state.teile and not list((lauf.ablage.wurzel/'state/teile').glob('*.teil'))
        assert all((lauf.ablage.wurzel/e.lokaler_pfad).exists() for e in state.dateien)
        if n==0:
            previous=next((lauf.ablage.wurzel/'data').rglob('*__980013'))
            if not erstes_encoding_fehlt:
                (video,)=list(previous.rglob('*.mp4'))
                unveraendert=(video.read_bytes(),video.stat().st_mtime_ns)
        elif unveraendert is not None:
            current=next((lauf.ablage.wurzel/'data').rglob('*__980013'))
            (video,)=list(current.rglob('*.mp4'))
            assert (video.read_bytes(),video.stat().st_mtime_ns)==unveraendert
        counts.append((len(bodies),len(encodes)))
        requests.append(sum(a.pfad.split('?')[0] in (first,second) for a in netz.server.anfragen))
    # Nach einem Kodierfehler lädt der nächste Sync das Original neu (D63); sonst keine Neuladung.
    assert counts==([(1,1),(3,3),(3,3)] if erstes_encoding_fehlt else [(1,1),(2,2),(2,2)])
    assert queues==([[980013],[980011,980013],[]] if erstes_encoding_fehlt else [[980013],[980011],[]])
    assert requests==[1,3,5]


def test_r5_youtube_spuren_nach_kodierfehler_und_kursbewegung(panda, netz, clips, monkeypatch):
    from hilfen.medien_routen import youtube_replay
    from hilfen.policy_faelle import YT_LINK

    u,r=panda
    scenario=PandaSzenario(r,vier=False)
    scenario.zustaende[980013]['cm'][0]['module']='url'
    netz.server.route('GET',HOST,'/mod/url/view.php',status=303,header={'Location':YT_LINK})
    youtube_replay(netz,clips)
    original_strom=Antwort.strom
    encodes,bodies=[],[]

    def strom(antwort,*args,**kwargs):
        if antwort.regel=='Y3':
            bodies.append(antwort.url)
        yield from original_strom(antwort,*args,**kwargs)

    monkeypatch.setattr(Antwort,'strom',strom)
    _aktiver_dienst(u)
    counts=[]
    alt=None
    requests=[]
    unveraendert=None
    for n in range(3):
        if n==1:
            scenario.kurse[980013]['shortname']='YouTube-Kurs umbenannt'
        lauf=u if n==0 else frischer_lauf(u,netz)
        assert exit_code(PandaQuelle(jetzt=JETZT).synchronisiere(lauf))==(1 if n==1 else 0)
        state=lade(lauf.ablage)
        if n==0:
            alt=next((lauf.ablage.wurzel/'data').rglob('*__980013'))
            assert len(state.teile)==2 and len(state.kodierung)==1
            assert all(t['vollstaendig'] for t in state.teile.values())
        else:
            assert not alt.exists()
            assert all(not (lauf.ablage.wurzel/t['ziel']).is_relative_to(alt) for t in state.teile.values())
        _dienst(lauf,monkeypatch,encodes=encodes,scheitert=n==0)
        state=lade(lauf.ablage)
        assert not state.teile and not list((lauf.ablage.wurzel/'state/teile').glob('*.teil'))
        if n>=1:
            assert all(not (lauf.ablage.wurzel/e.lokaler_pfad).is_relative_to(alt) for e in state.dateien)
            (eintrag,)=state.dateien
            assert eintrag.kodiert and len(eintrag.spuren)==2
            video=lauf.ablage.wurzel/eintrag.lokaler_pfad
            assert video.is_file()
            if n==1:
                unveraendert=(video.read_bytes(),video.stat().st_mtime_ns)
            else:
                assert (video.read_bytes(),video.stat().st_mtime_ns)==unveraendert
        counts.append((len(bodies),len(encodes)))
        requests.append(sum(a.host.endswith('googlevideo.com') for a in netz.server.anfragen))
    # Kodierfehler → verworfen → der nächste Sync lädt neu (D63); danach unverändert, nur die Kopfrunde.
    # Je Spur ein Kopf `bytes=0-0` und ein Stück (Plan Medien-zweistufig §10).
    assert counts==[(4,1),(8,2),(10,2)]
    assert requests==[4,8,10]
