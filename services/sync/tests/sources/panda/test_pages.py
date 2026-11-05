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
