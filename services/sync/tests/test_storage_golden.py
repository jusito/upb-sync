"""EC15: storage layout, event values and state keys stay as on dbfee4f (plan english-contracts §7, D76).

Fixture runs for PANDA (test server), PAUL and Uni-Web into empty roots. The snapshot holds the sorted
paths under data/ and under the submissions root (root name normalized), the keys and fixed values of
every events.json and the key paths of state.json and encoding-service.json. Timestamps, hashes and other
values are left out. `GOLDEN_WRITE=1` rewrites the snapshot; that is only allowed before the renaming.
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
SUBMISSION_ROOTS = ("submissions",)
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
    submissions = next((root / n for n in SUBMISSION_ROOTS if (root / n).is_dir()), None)
    state_files = {name: (sorted(_key_paths(json.loads((root / "state" / name).read_text(encoding="utf-8"))))
                          if (root / "state" / name).exists() else None)
                   for name in ("state.json", "encoding-service.json")}
    return {
        "data": sorted(p.relative_to(root / "data").as_posix() for p in (root / "data").rglob("*")),
        "submissions": sorted(p.relative_to(submissions).as_posix() for p in submissions.rglob("*"))
        if submissions else [],
        "events": {p.relative_to(root / "data").as_posix(): _events(p)
                   for p in sorted((root / "data").rglob("events.json"))},
        "state": state_files,
    }


def _root_for_panda(net, root):
    for name in ("data", "submissions", "state"):
        (root / name).mkdir(parents=True)
    credentials = Credentials(secrets.token_hex(10), secrets.token_hex(12))
    for val in (credentials.user, credentials.user_password):
        net.register.remember(val)
    u = Environment(net.client, net.context, Storage(root, net.register, net.log), net.log, net.register,
                    False, credentials)
    routes = PandaRoutes(net.server)
    scenario = PandaScenario(routes, four=False)
    _add_news_forum(scenario, routes)
    _add_quiz_review(scenario, routes)
    PandaSource(now=NOW).sync(u)
    return root


def _add_quiz_review(scenario, routes):
    """One finished attempt of the quiz 9900003, so that review-1.md is written (plan quiz-submissions QS12)."""
    from helpers.panda_routes import FIXTURES

    scenario.updates[9900003] = [{"name": "attempts", "itemids": [990001]}]
    routes.get("/mod/quiz/review.php", (FIXTURES / "html/quiz_review.html").read_text(encoding="utf-8"))
    # and a submitted assignment: my-submission/ with online-text.md and its copies below submissions/ (D145)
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
    for root in (tmp_path / "panda", tmp_path / "d" / "ablage"):
        for base in (root / "data", root / "submissions"):
            assert tree_problems(base) == []
        names = {p.name for p in root.rglob("*")}
        assert not names & OLD_NAMES
    assert any(e["time.kind"] == "unknown" for f in paul_uniweb["events"].values() for e in f["events"]) or \
        any(e["time.kind"] == "unknown" for f in panda["events"].values() for e in f["events"])
