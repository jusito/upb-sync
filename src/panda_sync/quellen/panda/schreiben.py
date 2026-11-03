"""Kursausgabe erst nach vollständigem Lesen; Identitäten bewegen, unveränderte Bytes bewahren."""

import json
from dataclasses import dataclass
from html import escape
from pathlib import Path

from panda_sync.ablage import pfade
from panda_sync.ablage.ablage import SecretInAusgabe
from panda_sync.ausgabe.links import ersetze_links
from panda_sync.ausgabe.markdown import markdown
from panda_sync.quellen.panda.aktivitaeten import medienlinks
from panda_sync.quellen.panda.sitzung import PANDA


@dataclass(frozen=True)
class KursPfade:
    kurs: Path
    abschnitte: dict[int, Path]
    aktivitaeten: dict[int, Path]
    bewegungen: tuple


def pfade_fuer(ablage, kurs, semester, struktur):
    ziel = ablage.wurzel/'data'/pfade.bereinige(semester)/pfade.segment(kurs.shortname, '', kurs.id)
    bewegungen = [(ziel, pfade.id_suffix('', kurs.id))]
    abschnitte, aktivitaeten = {}, {}
    for a in struktur.abschnitte:
        parent = abschnitte[a.eltern] if a.eltern is not None else ziel
        ordner = parent/pfade.segment(a.title, 's', a.id, nn=a.position)
        abschnitte[a.id] = ordner
        bewegungen.append((ordner, pfade.id_suffix('s', a.id)))
    for a in struktur.aktivitaeten:
        if a.module == 'label':
            continue
        ordner = abschnitte[a.abschnitt]/pfade.segment(a.name, 'm', a.id, nn=a.position)
        aktivitaeten[a.id] = ordner
        bewegungen.append((ordner, pfade.id_suffix('m', a.id)))
    return KursPfade(ziel, abschnitte, aktivitaeten, tuple(bewegungen))


def _json(daten):
    return json.dumps(daten, ensure_ascii=False, indent=1, sort_keys=True).encode()


def _verschiebe(ablage, ziel, suffix, state):
    alt = ablage.finde(suffix, ablage.wurzel/'data')
    ablage.platziere(ziel, suffix)
    if alt is None or alt == ziel or ablage.dry_run:
        return
    for datei in state.dateien:
        pfad = ablage.wurzel/datei.lokaler_pfad
        if pfad.is_relative_to(alt):
            datei.lokaler_pfad = str((ziel/pfad.relative_to(alt)).relative_to(ablage.wurzel))
    for teil in state.teile.values():
        if teil.get('ziel'):
            pfad = ablage.wurzel/teil['ziel']
            if pfad.is_relative_to(alt):
                teil['ziel'] = str((ziel/pfad.relative_to(alt)).relative_to(ablage.wurzel))
    # Hauptziele offener Kodieraufträge folgen über `teile`; Kopien stehen nur im Auftrag.
    for auftrag in state.kodierung.values():
        for kopie in auftrag.get('kopien', []):
            pfad = ablage.wurzel/kopie['ziel']
            if pfad.is_relative_to(alt):
                kopie['ziel'] = str((ziel/pfad.relative_to(alt)).relative_to(ablage.wurzel))


def schreibe_kurs(u, kurs, semester, struktur, ziele, kursseite, seiten, bewertungen, ankuendigungen, state):
    entwürfe = []
    links = []

    def text(pfad, html):
        entwürfe.append((pfad, markdown(html, u.register).encode()))

    entwürfe.append((ziele.kurs/'kurs.json', _json({
        'id': kurs.id, 'shortname': ersetze_links(kurs.shortname, u.register), 'fullname': ersetze_links(kurs.fullname, u.register),
        'semester': semester, 'rolle': 'studierend', 'url': PANDA+f'/course/view.php?id={kurs.id}'})))
    text(ziele.kurs/'anweisungen.md', '<h1>'+escape(kurs.fullname)+'</h1>')
    for a in struktur.abschnitte:
        element = kursseite.select_one(f'li.section[data-id="{a.id}"], li.section[data-sectionid="{a.id}"]')
        zusammenfassung = element.select_one('.summarytext, .summary') if element else None
        html = '<h1>'+escape(a.title)+'</h1>'+str(zusammenfassung or '')
        links.extend(medienlinks(str(zusammenfassung or ''), u, regel='P4', kurs=kurs.id,
                                ordner=ziele.abschnitte[a.id]))
        for cm in struktur.aktivitaeten:
            if cm.abschnitt == a.id:
                node = kursseite.select_one(f'#module-{cm.id} .activity-altcontent')
                if node:
                    if cm.module != 'label':
                        html += '<h2>'+escape(cm.name)+'</h2>'
                    html += str(node)
                    ordner = ziele.abschnitte[a.id] if cm.module == 'label' else ziele.aktivitaeten[cm.id]
                    links.extend(medienlinks(str(node), u, regel='P4', kurs=kurs.id, ordner=ordner, cmid=cm.id))
        text(ziele.abschnitte[a.id]/'anweisungen.md', html)
    for a in struktur.aktivitaeten:
        if a.module == 'label':
            continue
        ordner = ziele.aktivitaeten[a.id]
        seite = seiten.get(a.id)
        daten = {'id':a.id, 'name':ersetze_links(a.name,u.register), 'module':a.module,
                 'url':PANDA+f'/mod/{a.module}/view.php?id={a.id}'}
        if seite is not None and seite.status is not None:
            daten['status'] = {ersetze_links(k,u.register):ersetze_links(v,u.register) for k,v in seite.status.items()}
        entwürfe.append((ordner/'aktivitaet.json', _json(daten)))
        if seite is not None:
            if seite.html is not None:
                text(ordner/'anweisung.md', seite.html)
            links.extend(seite.links)
        bewertung = bewertungen.get(a.id)
        if bewertung:
            if bewertung.werte.get('grade') not in (None, '', '-'):
                entwürfe.append((ordner/'bewertung.json', _json({
                    'cmid':a.id, **{k:ersetze_links(v,u.register) for k,v in bewertung.werte.items()}})))
            if markdown(bewertung.feedback,u.register).strip():
                text(ordner/'feedback.md', bewertung.feedback)
    for a in ankuendigungen:
        text(ziele.kurs/'ankuendigungen'/(a.stamm+'.md'), a.html)
        links.extend(a.links)
    # Alle Textausgaben vor der ersten Ordnerbewegung prüfen, auch im dry-run.
    for pfad, inhalt in entwürfe:
        u.ablage._teile(pfad, ('data',))
        if u.register.enthaelt(str(pfad)) or u.register.enthaelt(inhalt):
            raise SecretInAusgabe
    for ziel, suffix in ziele.bewegungen:
        _verschiebe(u.ablage, ziel, suffix, state)
    for pfad, inhalt in entwürfe:
        u.ablage._teile(pfad, ('data',))
        if not pfad.exists() or pfad.read_bytes() != inhalt:
            u.ablage.schreibe(pfad, inhalt)
    for a in struktur.aktivitaeten:
        if a.module == 'assign':
            u.ablage.abgabeordner(semester, kurs.shortname, kurs.id, a.name, a.id)
    return tuple(links)
