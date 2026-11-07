"""EC15: storage layout, event values and state keys stay as on dbfee4f (plan english-contracts §7, D76).

Fixture runs for PANDA (test server), PAUL and Uni-Web into empty roots. The snapshot holds the sorted
paths under data/, the keys and fixed values of every events.json and the key paths of state.json and
encoding-service.json. Timestamps, hashes and other values are left out. `GOLDEN_WRITE=1` rewrites the snapshot;
that is only allowed with a planned layout change (plan user-decisions UD16: no submissions/, `review-<k>/`, the
review fields of D155).
"""

import json
import os
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path

from helpers.panda_routes import PANDA, PandaRoutes, PandaScenario, page
from upb_sync_core.secret.credentials import Credentials
from upb_sync.sources.base import Environment
from upb_sync.sources.panda import PandaSource
from upb_sync_core.storage.storage import Storage
from helpers.portable import tree_problems
from sources.conftest import paul_mock  # noqa: F401 (fixture)
from sources.test_end_to_end_d import cli_run

SNAPSHOT = Path(__file__).parent / "fixtures/golden/storage-readability.json"
NOW = datetime(2026, 10, 28, 10, tzinfo=UTC)
OLD_NAMES = {"kurs.json", "aktivitaet.json", "bewertung.json", "anweisung.md", "anweisungen.md", "termine.json",
             "stundenplan.json", "ankuendigungen", "eigene_abgabe", "allgemein", "unzugeordnet", "video.mp4"}
FIXED_EVENT_VALUES = ("attribution", "type", "source", "subsources")
_VARIABLE_KEY = re.compile(r"[0-9a-f]{16,}|.*\.(teil|part)$")


def _key_paths(node, prefix=""):
    """Key paths of a JSON value; list items share `[]`, hash-like keys become `<hash>`."""
    paths = set()
    if isinstance(node, dict):
        for key, val in node.items():
            name = "<hash>" if _VARIABLE_KEY.fullmatch(key) else key
            paths.add(f"{prefix}.{name}" if prefix else name)
            paths |= _key_paths(val, f"{prefix}.{name}" if prefix else name)
    elif isinstance(node, list):
        for item in node:
            paths |= _key_paths(item, f"{prefix}[]")
    return paths


def _events(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    events = []
    for event in data.get("events", []):
        fixed = {k: (sorted(event[k]) if isinstance(event[k], list) else event[k])
                 for k in FIXED_EVENT_VALUES if k in event}
        events.append({"keys": sorted(event), "time.kind": event["time"]["kind"], **fixed})
    return {"keys": sorted(data), "events": sorted(events, key=json.dumps)}


def _layout(root):
    state_files = {name: (sorted(_key_paths(json.loads((root / "state" / name).read_text(encoding="utf-8"))))
                          if (root / "state" / name).exists() else None)
                   for name in ("state.json", "encoding-service.json")}
    return {
        "data": sorted(p.relative_to(root / "data").as_posix() for p in (root / "data").rglob("*")),
        "events": {p.relative_to(root / "data").as_posix(): _events(p)
                   for p in sorted((root / "data").rglob("events.json"))},
        "state": state_files,
    }


def _root_for_panda(net, root):
    for name in ("data", "state"):
        (root / name).mkdir(parents=True)
    credentials = Credentials(secrets.token_hex(10), secrets.token_hex(12))
    for val in (credentials.user, credentials.user_password):
        net.register.remember(val)
    u = Environment(net.client, net.context, Storage(root, net.register, net.log), net.log, net.register, credentials)
    routes = PandaRoutes(net.server)
    scenario = PandaScenario(routes, four=False)
    _add_news_forum(scenario, routes)
    _add_quiz_review(scenario, routes)
    _add_coverage_course(scenario, routes)
    PandaSource(now=NOW).sync(u)
    return root


def _add_coverage_course(scenario, routes):
    """Plan moodle-coverage MC31: course 980013 as `kurs_abdeckung` (restricted, notes, book, audio, folder on the
    course page) with its files served; the ViMP video of the label is not served and stays missing."""
    from helpers.media_routes import range_route
    from helpers.panda_routes import HOST, coverage_course

    coverage_course(scenario)
    for path, body in (("/pluginfile.php/9600401/mod_label/intro/plan.png", b"PNG Plan"),
                       ("/pluginfile.php/9600401/mod_label/intro/hinweis.mp3", b"ID3 Hinweis"),
                       ("/pluginfile.php/9600404/mod_folder/content/0/blatt1.pdf", b"%PDF Blatt"),
                       ("/pluginfile.php/9600404/mod_folder/content/0/unter/daten.csv", b"a;b"),
                       ("/pluginfile.php/9600406/mod_book/chapter/9800002/schema.png", b"PNG Schema"),
                       ("/pluginfile.php/9600406/mod_book/chapter/9800003/daten.csv", b"x;y"),
                       ("/pluginfile.php/960001/mod_resource/content/0/datei9900403.pdf", b"%PDF Folien")):
        routes.server.routes[("GET", HOST, path)] = range_route(body)


def _add_quiz_review(scenario, routes):
    """One finished attempt of the quiz 9900003, so that review-1.md is written (plan quiz-submissions QS12)."""
    from helpers.panda_routes import FIXTURES

    scenario.updates[9900003] = [{"name": "attempts", "itemids": [990001]}]
    routes.get("/mod/quiz/review.php", (FIXTURES / "html/quiz_review.html").read_text(encoding="utf-8"))
    # and a submitted assignment: my-submission/ with online-text.md (no copies anywhere, D154)
    submitted = (FIXTURES / "html/assign_submitted.html").read_text(encoding="utf-8")
    dates = ("<div><strong>Geöffnet:</strong> Montag, 19. Oktober 2026, 11:00</div>\n"
             "<div><strong>Fällig:</strong> Sonntag, 8. November 2026, 23:59</div>")
    assert dates in submitted  # the dates of the scenario's assignment page keep the events of the snapshot
    routes.get("/mod/assign/view.php", submitted.replace(dates, (
        "<div><strong>Öffnet:</strong> Montag, 12. Oktober 2026, 11:00</div>"
        "<div><strong>Letzte Abgabemöglichkeit:</strong> Montag, 26. Oktober 2026, 11:00</div>")))


def _add_news_forum(scenario, routes):
    """One news forum with one discussion in course 980011, so that announcements/ is written."""
    status = scenario.statuses[980011]
    status["section"][0]["cmlist"].append("9900071")
    status["cm"].append({"id": "9900071", "name": "Ankündigungen", "module": "forum",
                         "sectionid": status["section"][0]["id"], "uservisible": True})
    html = (f'<table class="discussion-list"><tr><td><a href="{PANDA}/mod/forum/discuss.php?d=950001">Thema</a>'
            '</td></tr></table>')
    routes.get("/mod/forum/view.php?id=9900071&p=0",
               page("forum", 980011, 9900071, html).replace('class="course-', 'class="forumtype-news course-'))
    routes.functions["mod_forum_get_discussion_posts"] = lambda a: {
        "courseid": 980011, "forumid": 940001, "warnings": [], "posts": [
            {"id": 930001, "discussionid": a["discussionid"], "parentid": None, "subject": "Beispielthema",
             "message": "<p>Nachricht</p>", "timecreated": 1792576800, "author": {"fullname": "Person 01"},
             "attachments": []}]}


def test_readable_storage_layout_platform_safe_and_stable(net, testserver, paul_mock, tmp_path):  # noqa: F811
    panda = _layout(_root_for_panda(net, tmp_path / "panda"))
    (tmp_path / "d").mkdir()
    cli_run(tmp_path / "d", testserver, "paul")
    cli_run(tmp_path / "d", testserver, "uni-web")
    paul_uniweb = _layout(tmp_path / "d" / "ablage")
    snapshot = {"panda": panda, "paul+uni-web": paul_uniweb}
    if os.environ.get("GOLDEN_WRITE") == "1":
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(json.dumps(snapshot, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
                            encoding="utf-8")
    assert snapshot == json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert any("/announcements/" in p for p in panda["data"])
    coverage = [p for p in panda["data"] if p.startswith("unassigned/Zweiter Kurs/")]  # MC31
    for part in ("02 Woche 1/05 Skript/instructions.md", "02 Woche 1/05 Skript/schema.png", "01 Allgemein/hinweis.mp3",
                 "02 Woche 1/02 Material/blatt1.pdf", "03 Woche 2/01 Begriffe/instructions.md",
                 "03 Woche 2/04 Fremdes Modul/instructions.md"):
        assert f"unassigned/Zweiter Kurs/{part}" in coverage, part
    assert not any("Abschlusstest" in p or "Abgabe 3" in p for p in coverage)
    for root in (tmp_path / "panda", tmp_path / "d" / "ablage"):
        assert tree_problems(root / "data") == [] and not (root / "submissions").exists()
        names = {p.name for p in root.rglob("*")}
        assert not names & OLD_NAMES
    assert any(e["time.kind"] == "unknown" for f in paul_uniweb["events"].values() for e in f["events"]) or \
        any(e["time.kind"] == "unknown" for f in panda["events"].values() for e in f["events"])


def _course_980013(scenario, sections):
    """`sections`: (section ID, title, [(cmid, name, module)]) of course 980013 in order."""
    scenario.statuses[980013] = {
        "course": {"id": "980013", "editmode": False, "sectionlist": [str(s) for s, _, _ in sections]},
        "section": [{"id": str(s), "title": t, "visible": True, "cmlist": [str(c) for c, _, _ in items]}
                    for s, t, items in sections],
        "cm": [{"id": str(c), "name": n, "module": m, "sectionid": str(s), "uservisible": True}
               for s, _, items in sections for c, n, m in items]}


def _course_layout(net, root, sections):
    for name in ("data", "state"):
        (root / name).mkdir(parents=True)
    credentials = Credentials(secrets.token_hex(10), secrets.token_hex(12))
    for val in (credentials.user, credentials.user_password):
        net.register.remember(val)
    u = Environment(net.client, net.context, Storage(root, net.register, net.log), net.log, net.register, credentials)
    scenario = PandaScenario(PandaRoutes(net.server), four=False)
    _course_980013(scenario, sections)
    PandaSource(course=980013, now=NOW).sync(u)
    course = root / "data" / "unassigned" / "Zweiter Kurs"
    assert tree_problems(root / "data") == []
    return sorted(p.relative_to(course).as_posix() for p in course.rglob("*"))


def test_own_numbering_layout_oc12(net, testserver, tmp_path):
    """OC12 (plan operator-config §5, D174, D210): the sections of „Real World Crypto Engineering“ (B6)."""
    sections = [(9700101, "General", [(9900101, "Kursinfo", "page")]),
                (9700102, "03 TLS", [(9900102, "03 TLS", "page"), (9900103, "Exercise 04", "page"),
                                     (9900104, "03-TLS", "page")]),
                (9700103, "02 Certificates", [(9900105, "01_Certificates2", "page"), (9900106, "01_Certificates2", "page")]),
                (9700104, "01 Certificates", []),
                (9700105, "00 Intro & Intro Crypto", [(9900107, "L1 Intro", "page"), (9900108, "L2 Basics", "page")])]
    assert _course_layout(net, tmp_path / "golden", sections) == [
        "00 Intro & Intro Crypto", "00 Intro & Intro Crypto/L1 Intro", "00 Intro & Intro Crypto/L1 Intro/instructions.md",
        "00 Intro & Intro Crypto/L2 Basics", "00 Intro & Intro Crypto/L2 Basics/instructions.md",
        "01 Certificates",
        "02 Certificates", "02 Certificates/01_Certificates2", "02 Certificates/01_Certificates2 (2)",
        "02 Certificates/01_Certificates2 (2)/instructions.md", "02 Certificates/01_Certificates2/instructions.md",
        "03 TLS", "03 TLS/01 03 TLS", "03 TLS/01 03 TLS/instructions.md", "03 TLS/02 Exercise 04",
        "03 TLS/02 Exercise 04/instructions.md", "03 TLS/03 03-TLS", "03 TLS/03 03-TLS/instructions.md",
        "General", "General/01 Kursinfo", "General/01 Kursinfo/instructions.md",
        "events.json", "events.md", "instructions.md"]


def test_single_file_layout_oc22(panda, net, clips):
    """OC22 (plan operator-config §5a, D217): flat PDF, flat video (content detected, encoded) and a group without
    `NN `; the old layout of a folder with a course text stays."""
    from helpers.encoding_service import encode_jobs
    from helpers.media_course import MediaCourse, source
    course = MediaCourse(panda, net)
    course.serve(source("Lecture%2001%20-%20Introduction.pdf", 1), b"%PDF eins")
    course.serve(source("aufzeichnung.bin", 2), clips["aac"].read_bytes(), content_type="video/mp4")
    course.serve(source("slides.pdf", 3), b"%PDF L1")
    course.serve(source("slides.pdf", 4), b"%PDF L2")
    course.serve(source("blatt.pdf", 5), b"%PDF Blatt")
    for cmid, n in ((9900401, 1), (9900402, 2), (9900403, 3), (9900404, 4), (9900405, 5)):
        course.redirects[cmid] = next(p for p in course.files if f"/content/{n}/" in p)
    course.texts[9900405] = "<p>Bis Freitag bearbeiten.</p>"
    course.set([(9700401, "General", []),
                (9700402, "Vorlesung", [(9900401, "Lecture 1 - Introduction", "resource"),
                                        (9900402, "Aufzeichnung", "resource"), (9900405, "Blatt", "resource")]),
                (9700403, "Folien", [(9900403, "L1 Intro", "resource"), (9900404, "L2 Basics", "resource")])])
    course.run()
    encode_jobs(course.u.storage)
    root = course.u.storage.root
    folder = root / "data" / "unassigned" / "Zweiter Kurs"
    assert tree_problems(root / "data") == []
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")) == [
        "01 General", "02 Vorlesung", "02 Vorlesung/01 Lecture 1 - Introduction.pdf",
        "02 Vorlesung/02 Aufzeichnung.mp4", "02 Vorlesung/03 Blatt", "02 Vorlesung/03 Blatt/blatt.pdf",
        "02 Vorlesung/03 Blatt/instructions.md", "03 Folien", "03 Folien/L1 Intro.pdf", "03 Folien/L2 Basics.pdf",
        "events.json", "events.md", "instructions.md"]


DELETION_SNAPSHOT = Path(__file__).parent / "fixtures/golden/storage-deletion.json"


def test_layout_after_deletions_with_retired_stores_del25(tmp_path):
    """DEL25 (plan deletion §9): tree and state key paths after a run that deleted a course, a semester part and a
    vanished file, with `retired_stores`, `health` and a deferred area."""
    import test_deletion_kills as k

    root = tmp_path / "golden"
    b = k.Builder(root)
    k._k6_build(b)
    k.run_once(root, k.SCENARIOS["K6"])
    k1 = tmp_path / "k1"
    k._k1_build(k.Builder(k1))
    k.run_once(k1, k.Scenario(k._k1_build, k._k1_readings, k._course_areas(k.C, k.D)))
    k8 = tmp_path / "k8"
    k._k8_build(k.Builder(k8))
    layout = {name: {"data": sorted(p.relative_to(r / "data").as_posix() for p in (r / "data").rglob("*")),
                     "state": sorted(_key_paths(json.loads((r / "state/state.json").read_text(encoding="utf-8"))))}
              for name, r in (("course", root), ("files", k1), ("deferred", k8))}
    if os.environ.get("GOLDEN_WRITE") == "1":
        DELETION_SNAPSHOT.write_text(json.dumps(layout, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
                                     encoding="utf-8")
    assert layout == json.loads(DELETION_SNAPSHOT.read_text(encoding="utf-8"))
    assert "retired_stores" in layout["course"]["state"] and "deferred.<hash>" not in layout["deferred"]["state"]
