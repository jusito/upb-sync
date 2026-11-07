"""Context: conditions from plan §2.2, P6 lock condition (T-04), abort."""

import pytest

from helpers.policy_cases import P, VIDEO_A, VIDEO_B, YT, YT_EMBED_TEACHING, YT_LINK, base
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.context import Origin, Context, Role, YtDlpRejected, video_id


@pytest.mark.parametrize(
    "ux, dm, ok",
    [
        (None, None, True),
        ("0", "1", True),
        (None, "1", True),
        ("0", None, True),
        (0, 1, True),
        ("1", "1", False),
        ("1", None, False),
        (1, 3, False),
        ("0", "4", False),
        (None, "4", False),
        (0, 4, False),
        ("true", "1", False),
        ("x", "1", False),
    ],
)
def test_preference_check_t04(ux, dm, ok):
    k = Context()
    assert k.preference_ok is False
    k.set_preferences(useexperimentalui=ux, displaymode=dm)
    assert k.preference_ok is ok


def test_abort_is_final():
    k = Context()
    assert k.aborted is None
    k.abort(ErrorCode.LOGIN_FAILED)
    k.abort(ErrorCode.PASSWORD_EXPIRED)
    assert k.aborted == ErrorCode.LOGIN_FAILED


def test_role_and_cm_attribution():
    k = Context()
    assert k.role(1) is None
    k.set_role(1, Role.STUDENT)
    k.assign_cm(10, 1, "quiz")
    k.assign_cm(12, 1)
    assert k.role(1) is Role.STUDENT
    assert k.course_of_cm(10) == 1
    assert k.type_of_cm(10) == "quiz"
    assert k.type_of_cm(12) is None
    assert k.course_of_cm(11) is None


def test_origin_multiple_courses_and_normalization():
    k = Context()
    url = f"{P}/pluginfile.php/1/course/section/0/a.pdf"
    k.remember_link(url, Origin(rule="P4", course=1))
    k.remember_link(url, Origin(rule="P4", course=2))
    assert {h.course for h in k.origins(url)} == {1, 2}
    assert k.origins(url + "?x=1") == ()


def test_record_counts():
    k = Context()
    assert k.count_sent("P2") == 0
    k.record("P2", None)
    k.record("P13", 4)
    assert k.count_sent("P2") == 1
    assert k.count_sent("P13", 4) == 1
    assert k.count_sent("P13", 5) == 0


def test_start_ytdlp_with_panda_link():
    k = Context()
    base(k)
    call = k.start_ytdlp(YT_LINK, course=1)
    assert call.video == VIDEO_A
    assert call.start_url == f"{YT}/watch?v={VIDEO_A}"
    assert k.current_call == call
    k.stop_ytdlp(call)
    assert k.current_call is None


def test_start_ytdlp_embed_is_watch():
    k = Context()
    base(k)
    k.set_role(2, Role.STUDENT)
    call = k.start_ytdlp(YT_EMBED_TEACHING, course=2)
    assert call.video == VIDEO_B
    assert call.start_url == f"{YT}/watch?v={VIDEO_B}"


@pytest.mark.parametrize(
    "url, course",
    [
        (YT_EMBED_TEACHING, 2),  # course without the student role
        (YT_LINK, 2),  # link remembered only under course 1
        (f"{YT}/watch?v={VIDEO_B}", 1),  # never remembered
        (f"{YT}/playlist?list=PL123", 1),  # no single video
    ],
)
def test_start_ytdlp_rejected(url, course):
    k = Context()
    base(k)
    k.remember_link(f"{YT}/playlist?list=PL123", Origin(rule="P5", course=1))
    with pytest.raises(YtDlpRejected):
        k.start_ytdlp(url, course=course)
    assert k.current_call is None


def test_start_ytdlp_only_one_open_call():
    k = Context()
    base(k)
    k.start_ytdlp(YT_LINK, course=1)
    with pytest.raises(YtDlpRejected):
        k.start_ytdlp(YT_LINK, course=1)


def test_stop_ytdlp_makes_origin_invalid():
    k = Context()
    base(k)
    call = k.start_ytdlp(YT_LINK, course=1)
    medium = "https://rr2---sn-x.googlevideo.com/videoplayback?id=1"
    k.remember_link(medium, Origin(rule="Y2", call=call.id, video=VIDEO_A))
    k.stop_ytdlp(call)
    assert k.origins(medium) == ()


def test_attempts_bound_per_course_and_quiz():
    """§3.4 Q: an attempt ID counts only for the quiz and course of the P11 reply that named it."""
    k = Context()
    k.remember_attempts(1, 10, (5, 6))
    assert k.attempt_known(1, 10, 5) and k.attempt_known(1, 10, 6)
    assert not k.attempt_known(1, 10, 7)
    assert not k.attempt_known(2, 10, 5)
    assert not k.attempt_known(1, 11, 5)
    k.remember_attempts(1, 10, ())
    assert not k.attempt_known(1, 10, 5)  # a later reply of the same run replaces the IDs


def test_p12_is_no_origin_for_ytdlp():
    """QS2, D143: a YouTube link whose only origin is a P12 reply starts no yt-dlp call."""
    from helpers.policy_cases import YT_FROM_P12

    k = Context()
    base(k)
    k.remember_link(YT_FROM_P12, Origin(rule="P12", course=1))
    with pytest.raises(YtDlpRejected):
        k.start_ytdlp(YT_FROM_P12, 1)
    assert k.current_call is None
    k.remember_link(YT_FROM_P12, Origin(rule="P5", course=1))
    assert k.start_ytdlp(YT_FROM_P12, 1).video == "QrStUvWxYz1"


def test_review_link_is_no_origin_for_ytdlp_or_general_links():
    """UD2, D156: a link remembered as a file of a quiz review starts no yt-dlp call and is no origin of the general
    rules (V1, general P7); it is known only for exactly its course, cmid and attempt."""
    from helpers.policy_cases import RQ_TEXT, YT_FROM_P12

    k = Context()
    base(k)
    k.remember_review(1, 109, 5, 5485013, (1, 2))
    k.remember_review_link(YT_FROM_P12, 1, 109, 5)
    k.remember_review_link(RQ_TEXT, 1, 109, 5)
    with pytest.raises(YtDlpRejected):
        k.start_ytdlp(YT_FROM_P12, 1)
    assert k.current_call is None
    assert k.origins(YT_FROM_P12) == () and k.origins(RQ_TEXT) == ()
    assert k.review_link_known(RQ_TEXT, 1, 109, 5)
    assert not k.review_link_known(RQ_TEXT, 1, 109, 6) and not k.review_link_known(RQ_TEXT, 2, 109, 5)
    assert k.review_usage(1, 109, 5) == (5485013, frozenset({1, 2}))
    assert k.review_usage(1, 109, 6) is None
    assert Context().review_usage(1, 109, 5) is None and not Context().review_link_known(RQ_TEXT, 1, 109, 5)


@pytest.mark.parametrize("url, video", [
    (f"https://www.youtube-nocookie.com/embed/{VIDEO_A}", VIDEO_A),
    (f"https://youtube-nocookie.com/embed/{VIDEO_A}?rel=0", VIDEO_A),
    (f"https://youtube.com/shorts/{VIDEO_A}", VIDEO_A),
    (f"https://www.youtube.com/shorts/{VIDEO_A}", VIDEO_A),
    (f"https://m.youtube.com/shorts/{VIDEO_A}?feature=share", VIDEO_A),
    (f"https://www.youtube-nocookie.com/watch?v={VIDEO_A}", None),
    (f"https://www.youtube.com/live/{VIDEO_A}", None),
    (f"https://www.youtube.com/shorts/{VIDEO_A}/x", None),
    (f"http://www.youtube-nocookie.com/embed/{VIDEO_A}", None),
    ("https://player.vimeo.com/video/123456789", None),
    ("https://vimeo.com/123456789", None),
    (f"https://evil-youtube-nocookie.com/embed/{VIDEO_A}", None),
])
def test_youtube_variants_mc24(url, video):
    """Plan moodle-coverage §6.2 (D231): nocookie embeds and shorts are single videos; live, Vimeo stay links."""
    assert video_id(url) == video


@pytest.mark.parametrize("url", [f"https://www.youtube-nocookie.com/embed/{VIDEO_A}",
                                 f"https://m.youtube.com/shorts/{VIDEO_A}"])
def test_ytdlp_starts_only_with_watch_mc24(url):
    from upb_sync_core.net.context import watch_url
    k = Context()
    base(k)
    k.remember_link(url, Origin(rule="P4", course=1))
    call = k.start_ytdlp(url, course=1)
    assert call.start_url == watch_url(VIDEO_A) == f"{YT}/watch?v={VIDEO_A}"
    k.stop_ytdlp(call)


def test_nocookie_host_is_never_requested_mc24():
    import httpx
    from upb_sync_core.net import policy
    from upb_sync_core.output.errors import ErrorCode
    k = Context()
    base(k)
    call = k.start_ytdlp(YT_LINK, course=1)
    result = policy.check(httpx.Request("GET", f"https://www.youtube-nocookie.com/embed/{VIDEO_A}"), k)
    assert isinstance(result, policy.Rejected) and result.error == ErrorCode.POLICY_HOST
    k.stop_ytdlp(call)


# H4 (plan deletion §4.3, D285; DEL13): failed requests per source

import pytest as _pytest

from upb_sync_core.net.context import request_failure_rate_exceeded


@_pytest.mark.parametrize("failed, sent, hit", [(2, 10, False), (3, 20, True), (3, 40, False), (3, 30, False),
                                                (4, 30, True), (0, 0, False), (3, 3, True)])
def test_request_failure_rate_bounds_del13(failed, sent, hit):
    assert request_failure_rate_exceeded(failed, sent) is hit


def test_requests_and_failures_counted_per_source_del13():
    from upb_sync_core.net.context import Context

    c = Context()
    for failed in (False, True, False):
        c.record_request("panda", failed=failed)
    c.record_request("paul", failed=True)
    assert c.request_failures("panda") == (1, 3)
    assert c.request_failures("paul") == (1, 1)
    assert c.request_failures("uni-web") == (0, 0)
