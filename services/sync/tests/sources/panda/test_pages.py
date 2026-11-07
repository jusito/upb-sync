import pytest

from helpers.panda_routes import FIXTURES, page
from upb_sync_core.output.errors import ErrorCode
from upb_sync.sources.panda.pages import PandaError, read


def test_redacted_pages_are_detected():
    for file, type, course, cm in [("kurs", "course", 980013, None), ("assign", "assign", 980011, 9900023),
                                ("folder", "folder", 980013, 9900051), ("vimp", "vimp", 980011, 9900031)]:
        assert read((FIXTURES / "html" / (file+".html")).read_bytes(), type, course=course, cmid=cm).select_one("#region-main")


@pytest.mark.parametrize("html", [page("login"), page("course", 980002), page("folder", 980001), "<html>Fehler</html>"])
def test_foreign_page_rejected(html):
    with pytest.raises(PandaError):
        read(html.encode(), "course", course=980001)


def test_foreign_cmid_rejected():
    with pytest.raises(PandaError) as e:
        read(page("assign", 980001, 9900002).encode(), "assign", course=980001, cmid=9900001)
    assert e.value.error == ErrorCode.PAGE_UNRECOGNIZED


@pytest.mark.parametrize("body,type,ok", [
    ("page-course-view-tiles", "course", True),
    ("page-course-view-grid", "course", True),
    ("page-course-view-weeks", "course", True),
    ("page-course-view-section", "course", True),
    ("page-course-view-section-topics", "course", False),
    ("page-course-view-Topics", "course", False),
    ("page-course-view-", "course", False),
    ("page-site-index", "course", False),
    ("page-course-view-section-topics", "section", True),
    ("page-course-view-section-weeks", "section", False),
    ("page-course-view-topics", "section", False),
])
def test_course_formats_mc9(body, type, ok):
    """Plan moodle-coverage §4.1 (D240): every format on the course page; a section page only in the format of the
    course page (here `topics`)."""
    html = f'<body id="{body}" class="course-980013"><main id="region-main"></main></body>'.encode()
    if ok:
        assert read(html, type, course=980013, format="topics").select_one("#region-main")
    else:
        with pytest.raises(PandaError) as e:
            read(html, type, course=980013, format="topics")
        assert e.value.error == ErrorCode.PAGE_UNRECOGNIZED


def test_synthetic_course_pages_mc9():
    from upb_sync.sources.panda.pages import course_format
    for name, type in (("kurs_tiles", "course"), ("kurs_abdeckung", "course"), ("abschnitt_2", "section")):
        soup = read((FIXTURES / "html" / f"{name}.html").read_bytes(), type, course=980013, format="topics")
        assert soup.select('[id^="module-"]')
    assert course_format(read((FIXTURES / "html/kurs_tiles.html").read_bytes(), "course", course=980013)) == "tiles"
    with pytest.raises(PandaError):
        read((FIXTURES / "html/kurs_abdeckung.html").read_bytes(), "course", course=980012)


def test_section_page_needs_the_format_mcr_r5():
    """Review round 1, MCR-R5: without the format of the course page no section page is recognized."""
    html = b'<body id="page-course-view-section-None" class="course-980013"><main id="region-main"></main></body>'
    with pytest.raises(PandaError):
        read(html, "section", course=980013)
