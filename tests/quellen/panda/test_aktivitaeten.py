import json

import pytest

from hilfen.panda_routen import FIXTURES, HOST, PANDA, seite
from panda_sync.medien.auftrag import Art
from panda_sync.netz.client import PolicyAbgelehnt
from panda_sync.netz.kontext import YtDlpAbgelehnt
from panda_sync.quellen.panda.aktivitaeten import lese_aktivitaet, medienlinks
from panda_sync.quellen.panda.seiten import PandaFehler
from panda_sync.quellen.panda.sitzung import Sitzung
from panda_sync.quellen.panda.struktur import Aktivitaet


@pytest.mark.parametrize('modul,html,arten', [
    ('resource', '<video><source src="/pluginfile.php/960001/mod_resource/content/0/video.mp4"></video><a class="mediafallbacklink" href="/pluginfile.php/960001/mod_resource/content/0/video.mp4">Video</a>', [Art.VIDEO]),
    ('folder', '<div class="foldertree"><a href="/pluginfile.php/960001/mod_folder/content/0/unter/datei.pdf">Datei</a></div>', [Art.DATEI]),
    ('page', '<div class="box generalbox"><p>Anleitung</p><img src="/pluginfile.php/960001/mod_page/content/0/bild.png"></div>', [Art.DATEI]),
    ('url', '<div class="urlworkaround"><a href="https://example.org/ziel">Ziel</a></div>', []),
    ('vimp', '<iframe src="https://videos.uni-paderborn.de/media/embed?key=<VIMP_KEY>&amp;token=<VIMP_TOKEN>"></iframe>', [Art.VIMP]),
])
def test_seiten_und_medienherkunft(panda, netz, modul, html, arten):
    u, r = panda
    s = Sitzung(u)
    s.login()
    u.kontext.ordne_cm_zu(9900001, 980011, modul)
    u.kontext.setze_rolle(980011, 'studierend')
    r.get(f'/mod/{modul}/view.php', seite(modul, 980011, 9900001, html))
    result = lese_aktivitaet(s, Aktivitaet(9900001, 'Aktivität', modul, 970001, 1), 980011, u.ablage.wurzel/'data/aktivitaet')
    assert [l.art for l in result.links] == arten
    assert all(l.kurs == 980011 and l.cmid == 9900001 for l in result.links)
    for link in result.links:
        assert u.kontext.herkuenfte(link.url)
        if link.art == Art.VIMP:
            assert u.register.enthaelt(r.secrets['VIMP_KEY'])
            assert u.register.enthaelt(r.secrets['VIMP_TOKEN'])
            netz.server.route('GET', 'videos.uni-paderborn.de', '/media/embed')
        with u.client.senden('GET', link.url, kurs=980011):
            pass
    vorher = netz.stand()
    with pytest.raises(PolicyAbgelehnt) as e:
        u.client.senden('GET', PANDA+'/pluginfile.php/960001/mod_resource/content/0/fremd.pdf', kurs=980011)
    assert e.value.fehler.value == 'herkunft_fehlt'
    assert netz.stand() == vorher
    if modul=='vimp':
        with pytest.raises(PolicyAbgelehnt) as e:
            u.client.senden('GET','https://videos.uni-paderborn.de/media/embed?key=fremde_herkunft',kurs=980011)
        assert e.value.fehler.value=='herkunft_fehlt'
        assert netz.stand()==vorher


@pytest.mark.parametrize('modul,ziel,arten', [('resource', '/pluginfile.php/960001/mod_resource/content/0/datei.pdf', [Art.DATEI]),
                                          ('url', 'https://example.org/ausserhalb', [])])
def test_redirects_keine_zielabrufe(panda, netz, modul, ziel, arten):
    u, r = panda
    s = Sitzung(u)
    s.login()
    u.kontext.ordne_cm_zu(9900001, 980011, modul)
    u.kontext.setze_rolle(980011, 'studierend')
    redirect = json.loads((FIXTURES/'http/resource_redirect.json').read_text()) if modul=='resource' else {'status':303,'location':ziel}
    assert redirect['location']==ziel
    netz.server.route('GET', HOST, f'/mod/{modul}/view.php', status=redirect['status'], header={'Location':redirect['location']})
    vorher = len(netz.server.anfragen)
    result = lese_aktivitaet(s, Aktivitaet(9900001, 'Aktivität', modul, 970001, 1), 980011, u.ablage.wurzel/'data/aktivitaet')
    assert [l.art for l in result.links] == arten
    assert len(netz.server.anfragen) == vorher+1


def test_youtube_im_label_und_keine_lang_links(panda, netz):
    u, r = panda
    u.kontext.setze_rolle(980011, 'studierend')
    html = '<iframe src="https://www.youtube.com/embed/abcdefghijk"></iframe><a href="https://panda.uni-paderborn.de/pluginfile.php/960001/mod_label/content/0/datei.pdf?lang=en">Ignorieren</a>'
    links = medienlinks(html, u, regel='P4', kurs=980011, ordner=u.ablage.wurzel/'data/abschnitt')
    assert len(links) == 1 and links[0].art == Art.YOUTUBE
    aufruf = u.kontext.starte_ytdlp(links[0].url, 980011)
    assert aufruf.start_url == 'https://www.youtube.com/watch?v=abcdefghijk'
    u.kontext.beende_ytdlp(aufruf)
    vorher = netz.stand()
    with pytest.raises(YtDlpAbgelehnt):
        u.kontext.starte_ytdlp('https://www.youtube.com/watch?v=lmnopqrstuv', 980011)
    assert netz.stand() == vorher


@pytest.mark.parametrize('datei,typ,kurs,cmid', [('assign','assign',980011,9900023),
    ('folder','folder',980013,9900051),('vimp','vimp',980011,9900031),('resource_video','resource',980013,9900045)])
def test_redigierte_aktivitaetsfixtures_produktiv_parsen(panda, netz, datei, typ, kurs, cmid):
    u,r=panda
    s=Sitzung(u)
    s.login()
    u.kontext.ordne_cm_zu(cmid,kurs,typ)
    u.kontext.setze_rolle(kurs,'studierend')
    if typ=='assign':
        u.kontext.setze_a1(cmid)
    r.get(f'/mod/{typ}/view.php',(FIXTURES/'html'/(datei+'.html')).read_text())
    result=lese_aktivitaet(s,Aktivitaet(cmid,'Aktivität',typ,970001,1),kurs,u.ablage.wurzel/'data/aktivitaet')
    assert result.html is not None
    assert result.aufgabenseite == (typ=='assign')
    assert result.links or typ=='assign'
    for link in result.links:
        assert u.kontext.herkuenfte(link.url)


def test_unregistrierbarer_vimp_token_wird_seitenfehler(panda):
    u,_=panda
    with pytest.raises(PandaFehler):
        medienlinks('<iframe src="https://videos.uni-paderborn.de/media/embed?key=x"></iframe>',u,
                    regel='P5',kurs=980011,ordner=u.ablage.wurzel/'data/aktivitaet')
