"""Secret channels end to end (plan step 9; spec.md S3, T-05 part A).

The CLI runs as a subprocess with a fake adapter against the local
server. All secrets are synthetic and generated at runtime. A
scan thread checks file names and contents already during the run.
"""

from helpers.credentials_file import credentials_text
from helpers.paths import TESTS
from helpers.secret_scan import Scanner, _hit, _variants
import base64
import json
import re
import os
import secrets

import pytest
import subprocess
import sys
from urllib.parse import quote

PANDA = "panda.uni-paderborn.de"


def test_no_secret_in_any_channel(testserver, tmp_path):
    user = "nutzer" + secrets.token_hex(4)
    user_password = 'Pw"' + secrets.token_urlsafe(9) + '\\<&>+ %/ä'
    special = 'S"' + secrets.token_urlsafe(8) + '\\/<&>ü'
    cookie = secrets.token_hex(16)
    logintoken = secrets.token_hex(16)
    sesskey = secrets.token_hex(5)
    paul_session = str(secrets.randbelow(9 * 10**14) + 10**14)
    all = [user, user_password, cookie, logintoken, sesskey, paul_session, special]

    root = tmp_path / "panda"
    for name in ("data", "logs", "state", "config"):
        (root / name).mkdir(parents=True)
    credentials = tmp_path / "secret" / "uni_credentials"
    credentials.parent.mkdir()
    credentials.write_text(credentials_text(user, user_password), encoding="utf-8")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    (fake_bin / "ffmpeg").write_text(f"#!/bin/sh\necho {sesskey}\ncat '{credentials}'\ncat '{credentials}' >&2\nexit 0\n")
    (fake_bin / "ffmpeg").chmod(0o755)

    s = testserver
    s.route("GET", PANDA, "/login/index.php",
            header={"Set-Cookie": f"MoodleSessionupblms={cookie}; path=/; secure; HttpOnly"},
            body=f'<input type="hidden" name="logintoken" value="{logintoken}">'.encode())
    s.route("POST", PANDA, "/login/index.php", status=303, header={"Location": f"https://{PANDA}/login/index.php?testsession=5"})
    s.route("GET", PANDA, "/login/index.php?testsession=5", status=303, header={"Location": f"https://{PANDA}/my/"})
    s.route("GET", PANDA, "/my/courses.php", body=f'M.cfg = {{"sesskey":"{sesskey}"}};'.encode())
    s.route("POST", PANDA, "/lib/ajax/service.php", body=b'[{"error":false,"data":{}}]')
    page = "\n".join([
        f"PAUL geheim:{paul_session}",
        f"Link: [Kurs](https://{PANDA}/course/view.php?id=1&sesskey={sesskey})",
        f"Link: <https://videos.uni-paderborn.de/media/embed?key={cookie}>",
        f"Link: [Stundenplan](https://paul.uni-paderborn.de/scripts/mgrqispi.dll?ARGUMENTS=-N{paul_session},-N000441)",
        f"Link: https://example.org/extern?t={logintoken}",
        f"Link: [Base64](https://example.org/b?x={base64.b64encode(sesskey.encode()).decode()})",
        "Link: [Frei](https://example.org/frei)",
        "JSON: " + json.dumps({"geheim": special}),
        "Link: [Klein](https://example.org/k?s="
        + re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quote(special, safe="")) + ")",
    ])
    s.route("GET", PANDA, "/course/view.php", body=page.encode())
    content = b"x" * (64 * 1024 - 10) + paul_session.encode() + b"y" * 1000
    s.route("GET", PANDA, "/pluginfile.php/55/mod_resource/content/0/download.bin", body=content,
            header={"Content-Disposition": f'attachment; filename="{paul_session}.ics"'})

    variants = set().union(*(_variants(g) for g in all))
    env = {**os.environ, "SYNC_ROOT": str(root), "SYNC_CREDENTIALS_FILE": str(credentials),
           "TESTSERVER_PORT": str(s.port), "PATH": f"{fake_bin}:{os.environ['PATH']}"}
    with Scanner(root, variants) as scanner:
        run = subprocess.run(
            [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(TESTS)!r}); "
             "from helpers.channel_adapter import start; sys.exit(start())"],
            capture_output=True, env=env, timeout=120,
        )

    assert run.returncode == 1, run.stderr.decode(errors="replace")[-2000:]
    assert run.stdout == b""
    assert not _hit(run.stderr, variants)
    assert scanner.match == []
    assert any(".tmp-" in p for p in scanner.seen), "Scan während des Laufs hat keine Temp-Datei gesehen"

    course = root / "data" / "WS2026-27" / "Kurs"
    md = (course / "instructions.md").read_text(encoding="utf-8")
    assert f"[Kurs](https://{PANDA}/course/view.php?id=1)" in md
    assert md.count("[Link entfernt]") == 5  # ViMP, PAUL and three external links with a secret
    assert "[Frei](https://example.org/frei)" in md
    for file in ("seite_roh.html", f"{paul_session}.ics", "download.bin", "abbruch.bin", f"{sesskey}.txt",
                  "daten.json", "daten2.json"):
        assert not (course / file).exists()
    assert not any(n.startswith(".tmp-") for n in os.listdir(course))

    (log_file,) = (root / "logs").glob("*.log")
    lines = [json.loads(z) for z in log_file.read_text(encoding="utf-8").splitlines()]
    error = [z.get("error") for z in lines]
    assert error.count("secret_in_output") == 8, lines
    assert "library_log" in error and "python_warning" in error and "internal_error" in error
    assert any(z.get("step") == "ffmpeg" and z.get("value") == 0 for z in lines)
    assert {z.get("rule") for z in lines} >= {"P1", "P2", "P3", "P4", "P7", "P11"}
    state = json.loads((root / "state" / "state.json").read_text(encoding="utf-8"))
    assert state["runs"][-1]["exit_code"] == 1


# Plan moodle-coverage MC29 (S3, Befund MC-R1, MC-R4): new channels of the coverage course.

def _channels(token, scheme='HTTPS://'):
    """Text channels (a)–(f) with a share key `token` in the path of a public university link."""
    u = f'{scheme}www.upb.de'
    return (f'<p><a href="{u}/index.php/s/{token}A">{u}/S/{token}B</a> '  # (a) label with the URL
            f'Text {u}/%53hare/{token}C und ({u}/s/{token}D). '  # (b) running text, brackets
            f'&lt;{u}/download/({token}E)&gt;, [ref]: {u}/s/{token}F '  # (b) autolink, (d) reference
            f'<img src="{u}/s/{token}G.png" alt="Plan {u}/s/{token}H"> '  # (c) alt, (e) src
            f'<a href="https://example.org/x" title="{u}/s/{token}I">Extern</a> '  # (f) title
            f'https://example.org/y({u}/s/{token}J) [a](https://example.org/)[b]({u}/s/{token}K) '  # MCR-R1 brackets
            f'https://example.org/z,{u}/s/{token}L</p>')  # MCR-R1 comma


def _coverage_with_tokens(panda, net, tokens):
    from helpers.panda_routes import FIXTURES, HOST, PandaScenario, coverage_course, page
    from sources.panda.test_run_panda import _news_forum
    u, r = panda
    scenario = PandaScenario(r, four=False)
    coverage_course(scenario)
    _news_forum(r, scenario)
    scenario.updates[9900003] = [{'name': 'attempts', 'itemids': [990001]}]  # one finished attempt: review-1.md
    t = iter(tokens)
    course = r.server.routes[('GET', HOST, '/course/view.php')]
    label, page_text, book_text, news_text, review_text = (_channels(next(t), s) for s in
                                                           ('HTTPS://', 'https://', 'HTTPS://', 'https://', 'HTTPS://'))
    name_token = next(t)

    def course_page(request):
        route = course(request)
        route.body = route.body.replace('Bitte vor Woche 1 lesen.'.encode(), label.encode())
        return route
    r.server.routes[('GET', HOST, '/course/view.php')] = course_page
    activity = r.server.routes[('GET', HOST, '/mod/page/view.php')]
    r.server.routes[('GET', HOST, '/mod/page/view.php')] = lambda request: (
        r.html(page('page', 980013, 9900402, f'<div class="box generalbox">{page_text}</div>'))
        if 'id=9900402' in request.path else activity(request))
    book = (FIXTURES / 'html/book_print.html').read_text().replace('Das Skript beginnt hier.', book_text)
    r.server.routes[('GET', HOST, '/mod/book/tool/print/index.php')] = lambda request: r.html(book)
    scenario.news[950001]['posts'][0]['message'] = news_text
    scenario.news[950001]['posts'][0]['subject'] = f'Raum https://www.upb.de/s/{name_token}N'
    review = (FIXTURES / 'html/quiz_review.html').read_text().replace('Ordnen Sie zu.', review_text)
    r.get('/mod/quiz/review.php', review)
    state = scenario.statuses[980013]
    next(c for c in state['cm'] if c['id'] == '9900403')['name'] = f'Folien (HTTPS://www.upb.de/s/{name_token}O)'
    state['section'][1]['title'] = f'Woche 1 https://www.upb.de/index.php/s/{name_token}P'
    return u, r


def test_share_keys_in_university_links_reach_no_channel_mc29(panda, net, monkeypatch):
    from helpers.secret_scan import Scanner
    from upb_sync.sources.panda import PandaSource
    from upb_sync_core.storage.state import load
    from sources.panda.test_run_panda import NOW, fake_media
    tokens = [f'{n}{secrets.token_hex(6)}' for n in ('', '1', '2', '3', '4', '5')]
    tokens[2] = str(secrets.randbelow(9 * 10**14) + 10**14)  # 15 digits
    u, r = _coverage_with_tokens(panda, net, tokens)
    fake_media(monkeypatch, net)
    root = u.storage.root
    with Scanner(root, set().union(*(_variants(t) for t in tokens))) as scanner:
        result = PandaSource(now=NOW).sync(u)
    assert scanner.match == []
    assert not [b for b in result if b.error and b.name.endswith(('980011', '980013'))], result
    texts = {p.relative_to(root).as_posix(): p.read_text(errors='replace')
             for name in ('data', 'state') for p in (root / name).rglob('*') if p.is_file()}
    texts.update({'paths': '\n'.join(texts), 'log': '\n'.join(net.log_dir.joinpath(p).read_text()
                                                                for p in os_listdir(net.log_dir))})
    for token in tokens:
        assert not any(token in text for text in texts.values()), token
    manifest = load(u.storage).manifest
    assert manifest['activities']['9900403']['name'] == 'Folien (www.upb.de)'
    assert manifest['sections']['9700402']['path'].endswith('Woche 1 www.upb.de')
    course = (root / manifest['courses']['980013']['path'] / 'instructions.md').read_text()
    assert '(www.upb.de)' in course and 'www.upb.de und (www.upb.de).' in course
    assert any('review-1.md' in p for p in texts) and any('/announcements/' in p for p in texts)


def os_listdir(path):
    import os
    return [p for p in os.listdir(path)]


@pytest.mark.parametrize('place', ['availability', 'book', 'note'])
def test_registered_secret_in_new_channels_writes_nothing_mc29(panda, net, monkeypatch, place):
    """A registered secret (the sesskey) in an availability text, a book chapter or the course text of an activity
    with a note fails the course before any output (S3)."""
    from helpers.panda_routes import FIXTURES, HOST, PandaScenario, coverage_course
    from upb_sync.sources.panda import PandaSource
    from upb_sync_core.output.errors import ErrorCode
    from upb_sync_core.storage.state import load
    from sources.panda.test_run_panda import NOW, fake_media
    u, r = panda
    scenario = PandaScenario(r, four=False)
    coverage_course(scenario)
    fake_media(monkeypatch, net)
    course = r.server.routes[('GET', HOST, '/course/view.php')]
    secret = '<SESSKEY>'

    def course_page(request):
        route = course(request)
        if place == 'availability':
            route.body = route.body.replace('abgeschlossen'.encode(), r.replace(f'abgeschlossen {secret}').encode())
        if place == 'note':
            route.body = route.body.replace(b'id="module-9900407" data-for="cmitem" data-id="9900407">',
                                            b'id="module-9900407" data-for="cmitem" data-id="9900407">'
                                            + r.replace(f'<div class="activity-altcontent">{secret}</div>').encode())
        return route
    r.server.routes[('GET', HOST, '/course/view.php')] = course_page
    if place == 'book':
        book = (FIXTURES / 'html/book_print.html').read_text().replace('Das Skript beginnt hier.', secret)
        r.server.routes[('GET', HOST, '/mod/book/tool/print/index.php')] = lambda request: r.html(book)
    result = PandaSource(now=NOW).sync(u)
    assert next(b for b in result if b.name == 'panda:course:980013').error == ErrorCode.SECRET_IN_OUTPUT
    assert '980013' not in load(u.storage).manifest['courses']
    output = '\n'.join(p.read_text(errors='replace') for name in ('data', 'state') for p in
                       (u.storage.root / name).rglob('*') if p.is_file())
    assert r.secrets['SESSKEY'] not in output
