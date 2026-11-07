"""Quiz reviews P12 (plan quiz-submissions §4.1, §4.2; QS3, QS5, QS6, QS14): one GET per attempt, no redirect is
followed, only recognized reviews are read, media stay links."""

import secrets

import pytest
from bs4 import BeautifulSoup

from helpers.panda_routes import FIXTURES, HOST, PANDA, page
from helpers.testserver import Route
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.context import Role
from upb_sync.sources.panda.pages import PandaError
from upb_sync.sources.panda.reviews import fetch_review, read_review, render_review
from upb_sync.sources.panda.session import Session

COURSE, CMID, ATTEMPT = 980011, 9900003, 990001
REVIEW = (FIXTURES / "html/quiz_review.html").read_text(encoding="utf-8")
POPUP_CLOSE = ('<body id="page-mod-quiz-review" class="course-980011 cmid-9900003"><div id="region-main">'
               '<div class="box"><p>Bitte schließen Sie dieses Fenster.</p></div></div>'
               '<script>M.util.js_pending("x"); M.mod_quiz.secure_window.close(Y, '
               '"https:\\/\\/panda.uni-paderborn.de\\/mod\\/quiz\\/view.php?id=9900003", 0);</script></body>')


def _session(panda):
    u, r = panda
    s = Session(u)
    s.login()
    u.context.set_role(COURSE, Role.STUDENT)
    u.context.assign_cm(CMID, COURSE, "quiz")
    u.context.remember_attempts(COURSE, CMID, (ATTEMPT,))
    return s, u, r


def _review_requests(net):
    return [q for q in net.server.requests if q.path.split("?")[0].startswith("/mod/quiz/")]


def _review_route(r, route):
    r.server.routes[("GET", HOST, "/mod/quiz/review.php")] = route


@pytest.mark.parametrize("location,comparison", [
    ("/mod/quiz/attempt.php?attempt=990001&cmid=9900003", "attempt_open"),
    ("/mod/quiz/view.php?id=9900003", "review_not_allowed"),
    ("/course/view.php?id=980011", "redirect"),
    ("https://example.org/elsewhere", "redirect"),
])
def test_redirect_is_the_end_one_request_info_without_location(panda, net, location, comparison):
    """QS3: a 303 ends the fetch; exactly one request reaches the mock, the reason is `info`, `Location` is never
    logged."""
    s, u, r = _session(panda)
    _review_route(r, Route(status=303, header={"Location": location if "://" in location else PANDA + location}))
    before = len(net.server.requests)
    assert fetch_review(s, COURSE, CMID, ATTEMPT) is None
    assert len(net.server.requests) == before + 1
    (sent,) = _review_requests(net)
    assert sent.method == "GET" and sent.path == f"/mod/quiz/review.php?attempt={ATTEMPT}&cmid={CMID}&showall=1"
    lines = net.log_lines()
    assert {"level": "info", "step": "quiz_review", "comparison": comparison, "ids": [CMID, ATTEMPT]}.items() <= \
        next(line for line in lines if line.get("step") == "quiz_review").items()
    assert not any(line.get("level") == "error" or line.get("error") for line in lines)
    assert not any(location.split("?")[0] in str(line) for line in lines)
    assert u.context.aborted is None


def test_redirect_to_login_is_session_lost_without_follow_up(panda, net):
    """QS3: a 303 to the login page is `session_lost` as for every page; no follow-up request."""
    s, u, r = _session(panda)
    _review_route(r, Route(status=303, header={"Location": PANDA + "/login/index.php"}))
    before = len(net.server.requests)
    with pytest.raises(PandaError) as error:
        fetch_review(s, COURSE, CMID, ATTEMPT)
    assert error.value.error == ErrorCode.SESSION_LOST
    assert u.context.aborted == ErrorCode.SESSION_LOST
    assert len(net.server.requests) == before + 1


def test_popup_close_page_is_review_not_allowed(panda, net):
    """QS3: 200 with the close page of the popup mode → `review_not_allowed`, no error, nothing is run or fetched."""
    s, u, r = _session(panda)
    r.get("/mod/quiz/review.php", POPUP_CLOSE)
    before = len(net.server.requests)
    assert fetch_review(s, COURSE, CMID, ATTEMPT) is None
    assert len(net.server.requests) == before + 1
    line = next(line for line in net.log_lines() if line.get("step") == "quiz_review")
    assert line["level"] == "info" and line["comparison"] == "review_not_allowed"
    assert not any(line.get("error") for line in net.log_lines())


@pytest.mark.parametrize("variant", ["no_features", "meta_refresh", "status_403", "status_500", "foreign_course",
                                     "no_question", "no_summary_no_close_script"])
def test_unknown_reply_is_review_unknown(panda, net, variant):
    """QS6: everything that is neither a review, a redirect nor the close page is `review_unknown`."""
    s, u, r = _session(panda)
    if variant == "no_features":
        r.get("/mod/quiz/review.php", page("quiz", COURSE, CMID, "<p>Etwas anderes</p>"))
    elif variant == "meta_refresh":
        r.get("/mod/quiz/review.php", '<html><head><meta http-equiv="refresh" content="0; url=https://panda.'
              'uni-paderborn.de/mod/quiz/attempt.php?attempt=990001"></head><body id="page-mod-quiz-review" '
              'class="course-980011 cmid-9900003"><div id="region-main"></div></body></html>')
    elif variant.startswith("status_"):
        _review_route(r, Route(status=int(variant[-3:]), body=REVIEW.encode()))
    elif variant == "foreign_course":
        r.get("/mod/quiz/review.php", REVIEW.replace("course-980011", "course-980013"))
    elif variant == "no_question":
        soup = BeautifulSoup(REVIEW, "html.parser")
        for node in soup.select("div.que"):
            node.decompose()
        r.get("/mod/quiz/review.php", str(soup))
    else:
        r.get("/mod/quiz/review.php", POPUP_CLOSE.replace("secure_window.close", "secure_window.other"))
    before = len(net.server.requests)
    with pytest.raises(PandaError) as error:
        fetch_review(s, COURSE, CMID, ATTEMPT)
    assert error.value.error == ErrorCode.REVIEW_UNKNOWN
    assert len(net.server.requests) == before + 1
    assert u.context.aborted is None


def test_login_page_is_session_lost(panda, net):
    """QS6: the login page as a 200 reply is `session_lost`."""
    s, u, r = _session(panda)
    r.get("/mod/quiz/review.php", page("login", content="<form id='login'></form>"))
    with pytest.raises(PandaError) as error:
        fetch_review(s, COURSE, CMID, ATTEMPT)
    assert error.value.error == ErrorCode.SESSION_LOST


def test_attempt_not_from_p11_is_not_sent(panda, net):
    """QS2 at the source: an attempt the P11 reply did not name is rejected before sending."""
    from upb_sync_core.net.client import PolicyRejected

    s, u, r = _session(panda)
    r.get("/mod/quiz/review.php", REVIEW)
    before = len(net.server.requests)
    with pytest.raises(PolicyRejected):
        fetch_review(s, COURSE, CMID, ATTEMPT + 1)
    assert len(net.server.requests) == before


def test_review_content_from_fixture(panda, net):
    """QS5: summary, questions in order, ☑/☐, text answer, select, feedback, right answer, description as
    „Information“, fallback; no sesskey, no form field; YouTube and images stay links, no P7 and no Y request."""
    s, u, r = _session(panda)
    r.get("/mod/quiz/review.php", REVIEW)
    before = len(net.server.requests)
    review = fetch_review(s, COURSE, CMID, ATTEMPT)
    text = render_review(review, "Beispieltest", CMID, 2, u.register)
    assert len(net.server.requests) == before + 1
    assert text.startswith("# Beispieltest – Versuch 2\n\nTest · [In PANDA öffnen]"
                           f"(https://panda.uni-paderborn.de/mod/quiz/view.php?id={CMID})\n")
    assert "## Zusammenfassung\n\n- Status: Beendet\n- Begonnen: Montag, 19. Oktober 2026, 10:00\n" in text
    assert "- Bewertung: **8,00** von 10,00 (**80**%)\n" in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == ["## Zusammenfassung", "## Information",
                        "## Frage 1 · Teilweise richtig · Erreichte Punkte 2,00 von 4,00",
                        "## Frage 2 · Richtig · Erreichte Punkte 4,00 von 4,00",
                        "## Frage 3 · Falsch · Erreichte Punkte 0,00 von 1,00",
                        "## Frage 4 · Bewertung notwendig · Erreichbare Punkte 1,00"]
    assert "**Antwort:**\n\n- ☐ Eigenschaft A\n- ☑ Eigenschaft B\n- ☑ Eigenschaft C\n\n" in text  # F7: a list
    assert "`beispielwert42`" in text
    assert "Eine kurze Beispielbegründung." in text  # fallback of an unknown form
    # review round 1, F1: the manual comment of the teacher, without the comment link for teachers
    assert text.endswith("**Kommentar:**\n\nGut begründet, siehe "
                         "[Seite](https://panda.uni-paderborn.de/mod/page/view.php?id=9900001).\n")
    assert "Kommentieren" not in text and "comment.php" not in text
    assert "**Feedback:**\n\nBeispielfeedback zu C." in text
    assert "[Seite](https://panda.uni-paderborn.de/mod/page/view.php?id=9900001)" in text
    assert "**Richtige Antwort:**\n\nDie richtige Antwort ist: Eigenschaft B" in text
    assert "[Video](https://www.youtube.com/embed/QrStUvWxYz1)" in text
    assert "](https://panda.uni-paderborn.de/pluginfile.php/9600009/question/questiontext/990100/1/990301/skizze.png)" \
        in text
    assert "Teil 1: Beispielthema" in text
    for absent in ("sesskey", "questionflag", "Frage markieren", "sequencecheck", "flagged", "review.php",
                   "Informationstext", "Fragetext\n", "Überprüfung beenden", "Wählen Sie"):
        assert absent not in text, absent
    assert not u.register.contains(text)
    assert not any(q.path.startswith("/pluginfile.php") or q.host.endswith("youtube.com") for q in net.server.requests)
    assert not any(o.rule == "P12" for url in ("https://www.youtube.com/embed/QrStUvWxYz1",)
                   for o in u.context.origins(url))
    match = text.split("## Frage 3")[1].split("## Frage 4")[0]
    assert "**Antwort:**\n\nBegriff X: Paar 2" in match


def test_answer_forms_radio_textarea_select_and_cloze():
    """§4.2: radio as ☑/☐, textarea as code block, text inputs inside the question text (cloze) as code spans."""
    html = (
        '<body id="page-mod-quiz-review"><div class="que truefalse"><div class="info"><span class="qno">1</span>'
        '<div class="state">Richtig</div><div class="grade">1,00</div></div><div class="formulation"><div class="qtext">'
        '<p>Stimmt das?</p></div><div class="answer"><div><input type="radio" id="a" checked="checked" disabled>'
        '<label for="a">Wahr</label></div><div><input type="radio" id="b" disabled><label for="b">Falsch</label></div>'
        '</div></div></div><div class="que unknown"><div class="info"><span class="qno">2</span></div>'
        '<div class="formulation"><div class="qtext"><p>Code:</p></div><textarea readonly>print(1)\nprint(`2`)'
        '</textarea></div></div><div class="que multianswer"><div class="info"><span class="qno">3</span></div>'
        '<div class="formulation"><div class="qtext"><p>Ein <input type="text" readonly value="a`b"> und '
        '<input type="text" readonly value="c"></p><div class="mediaplugin mediaplugin_videojs"><div class="video-js">'
        '<select><option selected>Weiß</option></select></div></div></div></div></div>'
        '<div class="que description"><div class="formulation"><div class="qtext"><div class="vjs-text-track-settings">'
        '<select><option selected>Schwarz</option></select></div><p>Info</p></div></div></div></body>')
    review = read_review(BeautifulSoup(html, "html.parser"))
    assert [q.number for q in review.questions] == ["1", "2", "3", ""]
    assert review.questions[0].answer == ("☑ Wahr", "☐ Falsch")
    assert review.questions[1].answer == ("```\nprint(1)\nprint(`2`)\n```",)
    assert review.questions[2].answer == ("`` a`b ``", "`c`")  # player settings are no answer
    assert review.questions[3].number == "" and review.questions[3].answer == () and not review.questions[3].fallback


@pytest.mark.parametrize("place", ["form_field", "link_query", "flag_data"])
def test_secret_in_review_page_appears_nowhere(panda, net, place):
    """QS14: a synthetic secret in a form field, a link query or the flag data is in no output (text, log)."""
    s, u, r = _session(panda)
    secret = secrets.token_hex(16)
    u.register.remember(secret)
    html = REVIEW
    if place == "form_field":
        html = html.replace('name="sesskey" type="hidden" value="<SESSKEY>"', f'name="token" type="hidden" value="{secret}"')
    elif place == "link_query":
        html = html.replace("skizze.png", f"skizze.png?token={secret}").replace(
            "view.php?id=9900001", f"view.php?id=9900001&amp;k={secret}")
    else:
        html = html.replace("checksum=0f0f0f", f"checksum={secret}")
    assert secret in html
    r.get("/mod/quiz/review.php", html)
    text = render_review(fetch_review(s, COURSE, CMID, ATTEMPT), "Beispieltest", CMID, 1, u.register)
    assert secret not in text and not u.register.contains(text)
    assert "skizze.png)" in text
    assert not any(secret in str(line) for line in net.log_lines())


def test_answer_lines_render_as_separate_lines_in_markdown():
    """Code review round 1, F7: several answer lines are list items (code blocks stand alone), one line stays plain."""
    from upb_sync_core.secret.register import SecretRegister

    html = (
        '<body id="page-mod-quiz-review"><div class="que a"><div class="info"><span class="qno">1</span></div>'
        '<div class="formulation"><div class="qtext"><p>F</p></div><input type="checkbox" id="x" checked>'
        '<label for="x">A</label><input type="checkbox" id="y"><label for="y">B</label><textarea>z = 1</textarea>'
        '<input type="text" value="w"></div></div><div class="que b"><div class="info"><span class="qno">2</span></div>'
        '<div class="formulation"><input type="text" value="nur"></div></div></body>')
    text = render_review(read_review(BeautifulSoup(html, "html.parser")), "T", 1, 1, SecretRegister())
    first = text.split("## Frage 1")[1].split("## Frage 2")[0]
    assert "**Antwort:**\n\n- ☑ A\n- ☐ B\n\n```\nz = 1\n```\n\n- `w`\n" in first
    assert text.split("## Frage 2")[1] == "\n\n**Antwort:**\n\n`nur`\n"


def test_code_comment_in_the_question_text_is_not_the_teacher_comment():
    """Code review round 2, F9: a highlighted code comment (`span.token.comment`) in the question text comes before
    `div.comment`; only `.content > .comment` is the teacher's comment."""
    from upb_sync_core.secret.register import SecretRegister

    html = (
        '<body id="page-mod-quiz-review"><div class="que essay"><div class="info"><span class="qno">1</span></div>'
        '<div class="content"><div class="formulation"><div class="qtext"><pre><code>x = 1 '
        '<span class="token comment"># Hinweis im Code</span></code></pre></div>'
        '<div class="qtype_essay_response readonly"><p>Antwort</p></div></div>'
        '<div class="comment clearfix">Kommentar: <p>Lehrendenkommentar</p></div></div></div></body>')
    review = read_review(BeautifulSoup(html, "html.parser"))
    assert "Lehrendenkommentar" in review.questions[0].comment and "Hinweis" not in review.questions[0].comment
    text = render_review(review, "T", 1, 1, SecretRegister())
    assert text.endswith("**Kommentar:**\n\nLehrendenkommentar\n")
    assert "# Hinweis im Code" in text.split("**Kommentar:**")[0]


# Files of a review (plan user-decisions §5.1, §5.2, D156; UD6)

MEDIA = (FIXTURES / "html/quiz_review_media.html").read_text(encoding="utf-8")
PF = "https://panda.uni-paderborn.de/pluginfile.php/9600009"


def test_page_files_only_of_the_usage_and_shown_slots():
    from upb_sync.sources.panda.reviews import page_files

    usage, slots, files = page_files(BeautifulSoup(MEDIA, "html.parser"), PANDA + "/mod/quiz/review.php?attempt=1")
    assert usage == 990100 and slots == {1, 2, 3, 4, 5}
    assert files == (f"{PF}/mod_quiz/feedback/77/Gesamtfeedback.pdf",
                     f"{PF}/question/questiontext/990100/1/990301/skizze.png",
                     f"{PF}/question/answerfeedback/990100/2/990402/Loesung%20Teil%201.pdf?forcedownload=1",
                     f"{PF}/question/questiontext/990100/3/990303/skizze.png")


def test_page_files_with_two_usages_keeps_only_the_overall_feedback():
    from upb_sync.sources.panda.reviews import page_files

    html = MEDIA.replace('id="question-990100-5"', 'id="question-990101-5"')
    usage, slots, files = page_files(BeautifulSoup(html, "html.parser"), PANDA)
    assert usage is None and slots == frozenset()
    assert files == (f"{PF}/mod_quiz/feedback/77/Gesamtfeedback.pdf",)


def test_fetch_remembers_files_bound_to_the_attempt(panda, net):
    s, u, r = _session(panda)
    r.get("/mod/quiz/review.php", MEDIA)
    review = fetch_review(s, COURSE, CMID, ATTEMPT)
    assert len(review.files) == 4
    assert u.context.review_usage(COURSE, CMID, ATTEMPT) == (990100, frozenset({1, 2, 3, 4, 5}))
    assert all(u.context.review_link_known(f, COURSE, CMID, ATTEMPT) for f in review.files)
    assert not u.context.review_link_known(review.files[0], COURSE, CMID, ATTEMPT + 1)
    assert all(u.context.origins(f) == () for f in review.files)  # no general origin (D143)
    assert not any(q.path.startswith("/pluginfile.php") for q in net.server.requests)


@pytest.mark.parametrize("broken", ["https://[kaputt", "http://[::1"])
def test_unresolvable_link_in_a_review_is_a_removed_link_mcr_r6(broken):
    """Review round 2 (MCR-R6 follow-up): an unresolvable URL in a review is no file and renders as a removed link;
    the files beside it and the review stay."""
    from upb_sync.sources.panda.reviews import page_files
    from upb_sync_core.secret.register import SecretRegister

    html = MEDIA.replace('<div class="qtext">', f'<div class="qtext"><a href="{broken}">Kaputt</a> ', 1)
    usage, slots, files = page_files(BeautifulSoup(html, "html.parser"), PANDA + "/mod/quiz/review.php?attempt=1")
    assert len(files) == 4 and usage == 990100
    text = render_review(read_review(BeautifulSoup(html, "html.parser")), "T", 1, 1, SecretRegister())
    assert "Kaputt" in text and "[kaputt" not in text and "[::1" not in text


def test_unresolvable_review_redirect_is_the_end_mcr_r6(panda, net):
    s, u, r = _session(panda)
    _review_route(r, Route(status=303, header={"Location": "https://[kaputt/x"}))
    assert fetch_review(s, COURSE, CMID, ATTEMPT) is None
    assert u.context.aborted is None
