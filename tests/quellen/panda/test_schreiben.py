import json
import hashlib

from bs4 import BeautifulSoup

from panda_sync.ablage.state import DateiEintrag, State
from panda_sync.quellen.panda.aktivitaeten import AktivitaetsSeite
from panda_sync.quellen.panda.kursliste import KursEintrag
from panda_sync.quellen.panda.schreiben import pfade_fuer, schreibe_kurs
from panda_sync.quellen.panda.struktur import struktur_von


def struktur(titel='Abschnitt', umsortiert=False):
    return struktur_von({'course':{'id':'980011','sectionlist':['970001'],'editmode':False},
        'section':[{'id':'970001','title':titel,'visible':True,'cmlist':['9900002','9900001'] if umsortiert else ['9900001','9900002']}],
        'cm':[{'id':'9900001','name':'Aufgabe','module':'assign','sectionid':'970001','uservisible':True},
              {'id':'9900002','name':'Label','module':'label','sectionid':'970001','uservisible':True}]},980011)


def test_schreiben_stabile_ids_labels_und_idempotenz(panda):
    u, _ = panda
    kurs = KursEintrag(980011,'L.999.00001.WS2627','Kurs',0,True)
    state = State()
    soup = BeautifulSoup('<li class="section" data-id="970001"><div class="summary">Abschnittstext</div><li id="module-9900002"><div class="activity-altcontent"><p>Labeltext</p></div></li></li>', 'html.parser')
    seiten = {9900001:AktivitaetsSeite('<p>Aufgabentext</p>',aufgabenseite=True)}
    s = struktur()
    p = pfade_fuer(u.ablage, kurs, 'WS2026-27', s)
    assert not (u.ablage.wurzel/'data/WS2026-27').exists()
    schreibe_kurs(u,kurs,'WS2026-27',s,p,soup,seiten,{},(),state)
    aufgabe = p.aktivitaeten[9900001]
    assert (p.kurs/'kurs.json').exists()
    assert json.loads((aufgabe/'aktivitaet.json').read_text())['module'] == 'assign'
    assert 'Labeltext' in (p.abschnitte[970001]/'anweisungen.md').read_text()
    assert not list(p.kurs.rglob('*__m9900002'))
    erste = {f:f.stat().st_mtime_ns for f in (u.ablage.wurzel/'data').rglob('*') if f.is_file()}
    abgabe = next((u.ablage.wurzel/'abgaben').rglob('*__m9900001'))
    zeit = abgabe.stat().st_mtime_ns
    schreibe_kurs(u,kurs,'WS2026-27',s,p,soup,seiten,{},(),state)
    assert erste == {f:f.stat().st_mtime_ns for f in erste}
    assert abgabe.stat().st_mtime_ns == zeit
    # Ein selbst hinzugefügter Alt-Export bleibt bei Umbenennung und Umsortierung erhalten.
    alt = aufgabe/'bewertung.json'
    alt.write_text('{"grade":"10"}')
    datei=aufgabe/'geladen.pdf'
    datei.write_bytes(b'Geladen')
    state.dateien.append(DateiEintrag('/pluginfile.php/960001/mod_assign/intro/0/geladen.pdf',None,7,None,
                                    hashlib.sha256(b'Geladen').hexdigest(),str(datei.relative_to(u.ablage.wurzel))))
    state.teile['probe']={'ziel':str(datei.relative_to(u.ablage.wurzel)),'quellpfad':'/pluginfile.php/960001/mod_assign/intro/0/geladen.pdf'}
    s = struktur('Umbenannt', umsortiert=True)
    p2 = pfade_fuer(u.ablage,kurs,'WS2026-27',s)
    schreibe_kurs(u,kurs,'WS2026-27',s,p2,soup,seiten,{},(),state)
    assert not p.abschnitte[970001].exists()
    assert (p2.aktivitaeten[9900001]/'bewertung.json').read_text() == '{"grade":"10"}'
    assert p2.aktivitaeten[9900001].name.startswith('02_')
    assert state.dateien[0].lokaler_pfad==str((p2.aktivitaeten[9900001]/'geladen.pdf').relative_to(u.ablage.wurzel))
    assert state.teile['probe']['ziel']==state.dateien[0].lokaler_pfad
    assert next((u.ablage.wurzel/'abgaben').rglob('*__m9900001')) == abgabe


def test_dry_run_schreibt_nichts(panda):
    u, _ = panda
    u.dry_run = u.ablage.dry_run = True
    k = KursEintrag(980011,'L.999.00001.WS2627','Kurs',0,True)
    s = struktur()
    p = pfade_fuer(u.ablage,k,'WS2026-27',s)
    schreibe_kurs(u,k,'WS2026-27',s,p,BeautifulSoup('', 'html.parser'),{}, {},(),State())
    assert not list((u.ablage.wurzel/'data').iterdir())
    assert not list((u.ablage.wurzel/'abgaben').iterdir())
    assert u.ablage.geplant


def test_bewegung_fuehrt_kopien_offener_auftraege_mit(panda):
    """Plan Medien-zweistufig §7.2, M9: B aktualisiert auch `kodierung[*].kopien[*].ziel`."""
    u, _ = panda
    kurs = KursEintrag(980011,'L.999.00001.WS2627','Kurs',0,True)
    soup = BeautifulSoup('<li class="section" data-id="970001"><div class="summary">x</div></li>', 'html.parser')
    seiten = {9900001:AktivitaetsSeite('<p>Aufgabentext</p>',aufgabenseite=True)}
    state = State()
    s = struktur()
    p = pfade_fuer(u.ablage, kurs, 'WS2026-27', s)
    schreibe_kurs(u,kurs,'WS2026-27',s,p,soup,seiten,{},(),state)
    kopie = str((p.aktivitaeten[9900001]/'youtube__AbCdEfGhIj0.mp4').relative_to(u.ablage.wurzel))
    fremd = 'data/anderer__1/youtube__AbCdEfGhIj0.mp4'
    state.kodierung['a'*16] = {'kopien':[{'ziel':kopie,'kurs':980011,'cmid':9900001},
                                         {'ziel':fremd,'kurs':1,'cmid':None}]}
    s = struktur('Umbenannt', umsortiert=True)
    p2 = pfade_fuer(u.ablage,kurs,'WS2026-27',s)
    schreibe_kurs(u,kurs,'WS2026-27',s,p2,soup,seiten,{},(),state)
    ziele = [k['ziel'] for k in state.kodierung['a'*16]['kopien']]
    assert ziele == [str((p2.aktivitaeten[9900001]/'youtube__AbCdEfGhIj0.mp4').relative_to(u.ablage.wurzel)), fremd]
