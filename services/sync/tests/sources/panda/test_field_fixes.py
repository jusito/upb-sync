"""Field run 2026-11-08 (plan field-fixes): an internal error names its location, and one file with an internal
error skips only itself (D370)."""

from helpers.media_course import COURSE, MediaCourse, source
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.run import AreaStatus
from upb_sync_core.storage import state as status


def _course_area(result):
    return next(a for a in result if a.name == f'panda:course:{COURSE}')


def _two_files(panda, net):
    course = MediaCourse(panda, net)
    for cmid, name in ((9900301, 'a.pdf'), (9900302, 'b.pdf')):
        course.serve(source(name, cmid), name.encode() * 100)
        course.redirects[cmid] = source(name, cmid)
        course.texts[cmid] = '<p>Text</p>'
    course.set([(9700301, 'General', []), (9700302, 'Teil', [(9900301, 'Folie', 'resource'),
                                                              (9900302, 'Blatt', 'resource')])])
    return course


def _state_check_fails():
    status._check(False, 'probe')  # a real ValueError of the state schema check


def test_internal_error_of_a_course_names_its_location(panda, net, monkeypatch):
    course = _two_files(panda, net)
    monkeypatch.setattr('upb_sync.sources.panda.drop_not_own_files', lambda *a, **k: _state_check_fails())
    result = course.run()
    assert _course_area(result).error == ErrorCode.INTERNAL_ERROR
    (line,) = [z for z in net.log_lines() if z.get('error') == 'internal_error']
    assert line['ids'] == [COURSE] and line['location'] == 'upb_sync_core.storage.state:_check'


def test_internal_error_in_one_file_skips_only_that_file_d370(panda, net, monkeypatch):
    from upb_sync_core.media import download
    course = _two_files(panda, net)
    head = download.head

    def failing(reply, **kw):
        if reply.url.endswith('/a.pdf'):
            _state_check_fails()
        return head(reply, **kw)

    monkeypatch.setattr(download, 'head', failing)
    result = course.run()
    assert _course_area(result).status is AreaStatus.INCOMPLETE
    assert _course_area(result).error == ErrorCode.INTERNAL_ERROR
    files = [f.local_path for f in status.load(course.u.storage).files]
    assert len(files) == 1 and files[0].endswith('b.pdf')
    (line,) = [z for z in net.log_lines() if z.get('error') == 'internal_error']
    assert line['step'] == 'media_download' and line['ids'] == [COURSE, 9900301]
    assert line['location'] == 'upb_sync_core.storage.state:_check'
    assert all(a.status is AreaStatus.COMPLETE for a in result
               if a.name in (f'panda:grades:{COURSE}', f'panda:announcements:{COURSE}'))
