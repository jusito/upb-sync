"""Course output only after complete reading; move identities, preserve unchanged bytes."""

import json
from dataclasses import dataclass
from html import escape
from pathlib import Path

from upb_sync_core.storage import paths
from upb_sync_core.storage.storage import SecretInOutput
from upb_sync_core.output.links import replace_links
from upb_sync_core.output.markdown import markdown
from upb_sync.sources.panda.activities import media_links
from upb_sync.sources.panda.session import PANDA


@dataclass(frozen=True)
class CoursePaths:
    course: Path
    topics: dict[int, Path]
    activities: dict[int, Path]
    moves: tuple


def paths_for(storage, course, semester, structure):
    destination = storage.root/'data'/paths.clean(semester)/paths.segment(course.shortname, '', course.id)
    moves = [(destination, paths.id_suffix('', course.id))]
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
    for file in state.files:
        path = storage.root/file.local_path
        if path.is_relative_to(old):
            file.local_path = str((destination/path.relative_to(old)).relative_to(storage.root))
    for part in state.parts.values():
        if part.get('target'):
            path = storage.root/part['target']
            if path.is_relative_to(old):
                part['target'] = str((destination/path.relative_to(old)).relative_to(storage.root))
    # Main targets of open encoding jobs follow via `parts`; copies exist only in the job.
    for job in state.encoding_jobs.values():
        for copy_item in job.get('copies', []):
            path = storage.root/copy_item['target']
            if path.is_relative_to(old):
                copy_item['target'] = str((destination/path.relative_to(old)).relative_to(storage.root))


def write_course(u, course, semester, structure, destinations, course_page, pages, grades, announcements, state):
    drafts = []
    links = []

    def text(path, html):
        drafts.append((path, markdown(html, u.register).encode()))

    drafts.append((destinations.course/'kurs.json', _json({
        'id': course.id, 'shortname': replace_links(course.shortname, u.register), 'fullname': replace_links(course.fullname, u.register),
        'semester': semester, 'role': 'student', 'url': PANDA+f'/course/view.php?id={course.id}'})))
    text(destinations.course/'anweisungen.md', '<h1>'+escape(course.fullname)+'</h1>')
    for a in structure.topics:
        element = course_page.select_one(f'li.section[data-id="{a.id}"], li.section[data-sectionid="{a.id}"]')
        summary = element.select_one('.summarytext, .summary') if element else None
        html = '<h1>'+escape(a.title)+'</h1>'+str(summary or '')
        links.extend(media_links(str(summary or ''), u, rule='P4', course=course.id,
                                dir=destinations.topics[a.id]))
        for cm in structure.activities:
            if cm.topic == a.id:
                node = course_page.select_one(f'#module-{cm.id} .activity-altcontent')
                if node:
                    if cm.module != 'label':
                        html += '<h2>'+escape(cm.name)+'</h2>'
                    html += str(node)
                    dir = destinations.topics[a.id] if cm.module == 'label' else destinations.activities[cm.id]
                    links.extend(media_links(str(node), u, rule='P4', course=course.id, dir=dir, cmid=cm.id))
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
        text(destinations.course/'ankuendigungen'/(a.stem+'.md'), a.html)
        links.extend(a.links)
    # Check all text outputs before the first folder move, also in dry-run.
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
            u.storage.submission_dir(semester, course.shortname, course.id, a.name, a.id)
    return tuple(links)
