"""News-Foren nach einmaliger Präferenzprüfung; Beiträge ausschließlich über P11."""

from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from urllib.parse import parse_qs, urljoin, urlsplit
from zoneinfo import ZoneInfo

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.quellen.panda.aktivitaeten import medienlinks
from panda_sync.quellen.panda.seiten import PandaFehler
from panda_sync.quellen.panda.sitzung import PANDA


@dataclass(frozen=True)
class Ankuendigung:
    id: int
    stamm: str
    html: str
    links: tuple


def _praeferenzen(sitzung):
    if not hasattr(sitzung, '_forum_praeferenzen_ok'):
        sitzung._forum_praeferenzen_ok = False
        namen = ('forum_useexperimentalui', 'forum_displaymode')
        daten = sitzung.ajax([('core_user_get_user_preferences', {'name': n}) for n in namen])
        werte = {}
        for name, item in zip(namen, daten):
            if not isinstance(item, dict) or item.get('warnings') or not isinstance(item.get('preferences'), list):
                raise PandaFehler(Fehler.FORUM_PRAEFERENZ)
            prefs = item['preferences']
            if len(prefs) > 1 or any(not isinstance(p,dict) or p.get('name') != name or
                                     'value' not in p or type(p['value']) not in (str,int,bool,type(None)) for p in prefs):
                raise PandaFehler(Fehler.FORUM_PRAEFERENZ)
            werte[name] = prefs[0]['value'] if prefs else None
        # None bleibt fehlend: Experimental-UI aus, Displaymodus nach Site-Default (Policy §3.2).
        sitzung.u.kontext.setze_praeferenzen(werte[namen[0]], werte[namen[1]])
        sitzung._forum_praeferenzen_ok = sitzung.u.kontext.praeferenz_ok
    if not sitzung._forum_praeferenzen_ok:
        raise PandaFehler(Fehler.FORUM_PRAEFERENZ)


def lese_forum(sitzung, kurs, cmid, ordner):
    _praeferenzen(sitzung)
    diskussionen = set()
    p = 0
    while True:
        soup = sitzung.seite(f'/mod/forum/view.php?id={cmid}&p={p}', 'forum', kurs=kurs, cmid=cmid)
        if 'forumtype-news' not in soup.body.get('class', []):
            return ()
        liste = soup.select_one('.discussion-list, .forum-no-discussions')
        if liste is None:
            raise PandaFehler(Fehler.ANKUENDIGUNGEN_UNBEKANNT)
        for link in liste.select('a[href]'):
            url = urlsplit(urljoin(PANDA, link['href']))
            d = parse_qs(url.query).get('d', [])
            if url.hostname == 'panda.uni-paderborn.de' and url.path == '/mod/forum/discuss.php' and len(d) == 1 and d[0].isdigit():
                diskussionen.add(int(d[0]))
        seiten = set()
        for link in soup.select('.pagination a[href]'):
            url = urlsplit(urljoin(PANDA, link['href']))
            args = parse_qs(url.query)
            if url.hostname == 'panda.uni-paderborn.de' and url.path == '/mod/forum/view.php' and args.get('id') == [str(cmid)]:
                nummer = args.get('p', ['0'])
                if len(nummer) != 1 or not nummer[0].isdigit():
                    raise PandaFehler(Fehler.ANKUENDIGUNGEN_UNBEKANNT)
                seiten.add(int(nummer[0]))
        if not any(n > p for n in seiten):
            break
        if p+1 not in seiten:
            raise PandaFehler(Fehler.ANKUENDIGUNGEN_UNBEKANNT)
        p += 1
    result = []
    try:
        ids = sorted(diskussionen)
        for start in range(0, len(ids), 50):
            batch = ids[start:start+50]
            daten = sitzung.ajax([('mod_forum_get_discussion_posts', {
                'discussionid': d, 'sortby': 'created', 'sortdirection': 'ASC', 'includeinlineattachments': True})
                for d in batch], kurs=kurs)
            for did, data in zip(batch, daten):
                if data['courseid'] != kurs or data.get('warnings') or not isinstance(data['posts'], list) or not data['posts']:
                    raise ValueError
                roots = [post for post in data['posts'] if post['parentid'] is None]
                if len(roots) != 1 or type(roots[0]['timecreated']) is not int:
                    raise ValueError
                datum = datetime.fromtimestamp(roots[0]['timecreated'], UTC).astimezone(ZoneInfo('Europe/Berlin')).date()
                stamm = f'{datum.isoformat()}__d{did}'
                html = []
                gesehen = set()
                for post in data['posts']:
                    if post['discussionid'] != did or post['id'] in gesehen or not isinstance(post['message'], str):
                        raise ValueError
                    gesehen.add(post['id'])
                    html.append('<h2>'+escape(post['subject'])+'</h2><p>'+escape(post['author']['fullname'])+'</p>'+post['message'])
                    for attachment in post.get('attachments', []):
                        html.append('<p><a href="'+escape(attachment['url'], quote=True)+'">'+escape(attachment['filename'])+'</a></p>')
                text = '\n'.join(html)
                links = medienlinks(text, sitzung.u, regel='P11', kurs=kurs,
                                   ordner=ordner/'ankuendigungen'/stamm, cmid=cmid)
                result.append(Ankuendigung(did, stamm, text, links))
        return tuple(result)
    except (ValueError, KeyError, TypeError, OverflowError, OSError):
        raise PandaFehler(Fehler.ANKUENDIGUNGEN_UNBEKANNT) from None
