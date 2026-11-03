"""Kursausgabe erst nach vollständigem Lesen; Identitäten bewegen, unveränderte Bytes bewahren."""

import json
from dataclasses import dataclass
from html import escape
from pathlib import Path

from panda_sync.storage import paths
from panda_sync.storage.storage import SecretInOutput
from panda_sync.output.links import replace_links
from panda_sync.output.markdown import markdown
from panda_sync.sources.panda.activities import media_links
from panda_sync.sources.panda.session import PANDA


@dataclass(frozen=True)
class CoursePaths:
    kurs: Path
    topics: dict[int, Path]
    activities: dict[int, Path]
    moves: tuple


def paths_for(storage, kurs, semester, structure):
    destination = storage.root/'data'/paths.clean(semester)/paths.segment(kurs.shortname, '', kurs.id)
    moves = [(destination, paths.id_suffix('', kurs.id))]
    topics, activities = {}, {}
    for a in structure.topics:
        parent = topics[a.parents] if a.parents is not None else destination
        dir = parent/paths.segment(a.title, 's', a.id, nn=a.position)
        topics[a.id] = dir
        moves.append((dir, paths.id_suffix('s', a.id)))
    for a in structure.activities:
        if a.module == 'label':
            continue
        dir = topics[a.topic]/paths.segment(a.name, 'm', a.id, nn=a.position)
        activities[a.id] = dir
        moves.append((dir, paths.id_suffix('m', a.id)))
    return CoursePaths(destination, topics, activities, tuple(moves))


def _json(payload):
    return json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True).encode()


def _move(storage, destination, suffix, state):
    old = storage.find(suffix, storage.root/'data')
    storage.place(destination, suffix)
    if old is None or old == destination or storage.dry_run:
        return
    for file in state.dateien:
        path = storage.root/file.lokaler_pfad
        if path.is_relative_to(old):
            file.lokaler_pfad = str((destination/path.relative_to(old)).relative_to(storage.root))
    for part in state.teile.values():
        if part.get('ziel'):
            path = storage.root/part['ziel']
            if path.is_relative_to(old):
                part['ziel'] = str((destination/path.relative_to(old)).relative_to(storage.root))
    # Hauptziele offener Kodieraufträge folgen über `teile`; Kopien stehen nur im Auftrag.
    for job in state.kodierung.values():
        for copy_item in job.get('kopien', []):
            path = storage.root/copy_item['ziel']
            if path.is_relative_to(old):
                copy_item['ziel'] = str((destination/path.relative_to(old)).relative_to(storage.root))


def write_course(u, kurs, semester, structure, destinations, course_page, pages, grades, announcements, state):
    drafts = []
    links = []

    def text(path, html):
        drafts.append((path, markdown(html, u.register).encode()))

    drafts.append((destinations.kurs/'kurs.json', _json({
        'id': kurs.id, 'shortname': replace_links(kurs.shortname, u.register), 'fullname': replace_links(kurs.fullname, u.register),
        'semester': semester, 'rolle': 'studierend', 'url': PANDA+f'/course/view.php?id={kurs.id}'})))
    text(destinations.kurs/'anweisungen.md', '<h1>'+escape(kurs.fullname)+'</h1>')
    for a in structure.topics:
        element = course_page.select_one(f'li.section[data-id="{a.id}"], li.section[data-sectionid="{a.id}"]')
        summary = element.select_one('.summarytext, .summary') if element else None
        html = '<h1>'+escape(a.title)+'</h1>'+str(summary or '')
        links.extend(media_links(str(summary or ''), u, rule='P4', kurs=kurs.id,
                                dir=destinations.topics[a.id]))
        for cm in structure.activities:
            if cm.topic == a.id:
                node = course_page.select_one(f'#module-{cm.id} .activity-altcontent')
                if node:
                    if cm.module != 'label':
                        html += '<h2>'+escape(cm.name)+'</h2>'
                    html += str(node)
                    dir = destinations.topics[a.id] if cm.module == 'label' else destinations.activities[cm.id]
                    links.extend(media_links(str(node), u, rule='P4', kurs=kurs.id, dir=dir, cmid=cm.id))
        text(destinations.topics[a.id]/'anweisungen.md', html)
    for a in structure.activities:
        if a.module == 'label':
            continue
        dir = destinations.activities[a.id]
        page = pages.get(a.id)
        payload = {'id':a.id, 'name':replace_links(a.name,u.register), 'module':a.module,
                 'url':PANDA+f'/mod/{a.module}/view.php?id={a.id}'}
        if page is not None and page.status is not None:
            payload['status'] = {replace_links(k,u.register):replace_links(v,u.register) for k,v in page.status.items()}
        drafts.append((dir/'aktivitaet.json', _json(payload)))
        if page is not None:
            if page.html is not None:
                text(dir/'anweisung.md', page.html)
            links.extend(page.links)
        grade = grades.get(a.id)
        if grade:
            if grade.values.get('grade') not in (None, '', '-'):
                drafts.append((dir/'bewertung.json', _json({
                    'cmid':a.id, **{k:replace_links(v,u.register) for k,v in grade.values.items()}})))
            if markdown(grade.feedback,u.register).strip():
                text(dir/'feedback.md', grade.feedback)
    for a in announcements:
        text(destinations.kurs/'ankuendigungen'/(a.stem+'.md'), a.html)
        links.extend(a.links)
    # Alle Textausgaben vor der ersten Ordnerbewegung prüfen, auch im dry-run.
    for path, content in drafts:
        u.storage._parts(path, ('data',))
        if u.register.contains(str(path)) or u.register.contains(content):
            raise SecretInOutput
    for destination, suffix in destinations.moves:
        _move(u.storage, destination, suffix, state)
    for path, content in drafts:
        u.storage._parts(path, ('data',))
        if not path.exists() or path.read_bytes() != content:
            u.storage.write(path, content)
    for a in structure.activities:
        if a.module == 'assign':
            u.storage.submission_dir(semester, kurs.shortname, kurs.id, a.name, a.id)
    return tuple(links)
