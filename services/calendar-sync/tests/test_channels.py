"""CS10 (plan calendar-sync §3, §5, §11; D102, D114): the synthetic DAV secret and the Basic value appear in
no output channel (log, calendar-sync.json, stderr, stdout), neither raw nor Base64, hex or URL-encoded; error
texts of httpx are never logged."""

import base64
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time

from calendar_fixtures import World, event_json
from helpers.paths import TESTS
from helpers.secret_scan import Scanner, _hit, _variants

CODE = (f"import os, sys; sys.path.insert(0, {str(TESTS)!r}); from helpers.testserver import RedirectingTransport; "
        "from upb_sync_calendar_sync import service; "
        "sys.exit(service.main([], transport=RedirectingTransport(int(os.environ['MOCK_PORT']))))")


def run_service(root, env, port, until, timeout=20):
    """Scans logs/ during the run (the test input in state/events/ contains the secret on purpose)."""
    with Scanner(root / "logs", VARIANTS) as scanner:
        process = subprocess.Popen([sys.executable, "-c", CODE], env={**os.environ, "SYNC_ROOT": str(root),
                                   "MOCK_PORT": str(port), **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        end = time.monotonic() + timeout
        while time.monotonic() < end and not until():
            time.sleep(0.05)
        process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=20)
    return process.returncode, out, err, scanner


TOKEN = secrets.token_hex(4)
PASSWORD = f'Syn"thetic:dav pass+/=ü{TOKEN}'
BASIC = base64.b64encode(f"upb-sync:{PASSWORD}".encode()).decode()
VARIANTS = set().union(*(_variants(v) for v in (PASSWORD, BASIC, f"Basic {BASIC}", f"dav-{TOKEN}.example.org",
                                                  f"synthetic-path-{TOKEN}")))


def test_no_secret_in_any_channel_and_a_secret_title_is_never_sent(tmp_path):
    world = World(tmp_path)
    world.close()
    for path in (tmp_path / "logs").glob("*.log"):
        path.unlink()
    world.mock.secret = PASSWORD
    world.set_inventory("course-72243", [event_json("panda:event:1", "frei", day=3),
                                         event_json("panda:event:2", f"enthält {PASSWORD}", day=4)])
    server = world.mock.serve()
    env = {"DAV_SERVER": f"https://dav-{TOKEN}.example.org:8443/synthetic-path-{TOKEN}/", "DAV_USER": "upb-sync",
           "DAV_PASSWORD": PASSWORD}
    try:
        code, out, err, scanner = run_service(tmp_path, env, server.port, lambda: any(
            "reconcile_end" in p.read_text() for p in (tmp_path / "logs").glob("*.log")))
    finally:
        server.stop()
    assert code == 0 and out == b""
    assert not _hit(err, VARIANTS) and scanner.match == []
    assert {r.method for r in world.mock.requests} >= {"PROPFIND", "MKCALENDAR", "PUT"}
    assert len([r for r in world.mock.requests if r.method == "PUT"]) == 1
    assert not any(PASSWORD.encode() in r.body for r in world.mock.requests)
    (log,) = (tmp_path / "logs").glob("*.log")
    errors = [json.loads(z).get("error") for z in log.read_text().splitlines()]
    assert "secret_in_output" in errors
    assert not _hit((tmp_path / "state" / "calendar-sync.json").read_bytes(), VARIANTS)


def test_network_error_logged_only_as_code(tmp_path):
    world = World(tmp_path)
    world.close()
    for path in (tmp_path / "logs").glob("*.log"):
        path.unlink()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # closed again: connection refused
    env = {"DAV_SERVER": f"https://dav-{TOKEN}.example.org:8443/", "DAV_USER": "upb-sync", "DAV_PASSWORD": PASSWORD}
    code, out, err, scanner = run_service(tmp_path, env, port, lambda: any(
        "net_error" in p.read_text() for p in (tmp_path / "logs").glob("*.log")))
    assert code == 0 and scanner.match == [] and not _hit(err, VARIANTS)
    (log,) = (tmp_path / "logs").glob("*.log")
    text = log.read_text() + err.decode()
    assert "net_error" in text
    for word in ("Errno", "refused", "127.0.0.1", "ConnectError", "Traceback"):
        assert word not in text
