"""Field run 2026-11-08 on 4a68280 (plan field-fixes-2 §1): a PDF whose P7 reply names a non-ASCII file name in
`Content-Disposition` (Moodle sends the raw UTF-8 name, `lib/filelib.php` send_file) ended as `internal_error` with
`location=httpx:exception`; the reply headers were rebuilt from decoded text and encoded as ASCII again."""

from helpers.media_course import COURSE, MediaCourse, source
from helpers.media_routes import range_route
from helpers.panda_routes import HOST
from upb_sync_core.run import AreaStatus
from upb_sync_core.storage import state as status


def _raw(text):
    """The UTF-8 bytes of `text` as the test server's latin-1 header value: the wire carries raw UTF-8."""
    return text.encode().decode('latin-1')


def test_pdf_with_non_ascii_file_name_in_content_disposition_loads(panda, net):
    course = MediaCourse(panda, net)
    for cmid, name in ((9900301, 'a.pdf'), (9900302, 'b.pdf')):
        course.serve(source(name, cmid), name.encode() * 100)
        course.redirects[cmid] = source(name, cmid)
        course.texts[cmid] = '<p>Text</p>'
    path = source('a.pdf', 9900301)
    net.server.routes[('GET', HOST, path)] = range_route(
        course.files[path], **{'Content-Type': 'application/pdf',
                               'Content-Disposition': _raw('inline; filename="Übung – Lösung.pdf"')})
    course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900301, 'Folie', 'resource'),
                                                              (9900302, 'Blatt', 'resource')])])
    result = course.run()
    assert [(z.get('step'), z.get('location')) for z in net.log_lines() if z.get('error') == 'internal_error'] == []
    assert next(a for a in result if a.name == f'panda:course:{COURSE}').status is AreaStatus.COMPLETE
    files = sorted(f.local_path.rsplit('/', 1)[1] for f in status.load(course.u.storage).files)
    assert files == ['a.pdf', 'b.pdf']
