"""Fake adapter only for the channel test (plan step 9, S3, T-05 part A).

Runs in the CLI subprocess. Like a real adapter it learns its secrets
from the responses of the local server and registers them, then tries
to carry them out through every output channel.
"""

import json
import logging
import os
import re
import socket
import sys
import time
import warnings

P = "https://panda.uni-paderborn.de"
P7 = f"{P}/pluginfile.php/55/mod_resource/content/0/download.bin"


def _net_block() -> None:
    original = socket.socket.connect

    def connect(self, address):
        if isinstance(address, tuple) and address[0] != "127.0.0.1":
            raise RuntimeError("Netzsperre")
        return original(self, address)

    socket.socket.connect = connect


class ChannelAdapter:
    name = "panda"
    needs_credentials = True

    def __init__(self, *, semesters=1, extra=frozenset()):
        pass

    def sync(self, u):
        from upb_sync_core.storage import state
        from upb_sync_core.storage.storage import SecretInOutput
        from upb_sync_core.output.errors import ErrorCode, location_of
        from upb_sync_core.output.links import replace_links
        from upb_sync_core.run import Area, AreaStatus
        from upb_sync_core.net.client import ChainEnded
        from upb_sync_core.net.context import Origin, Role
        from upb_sync_core.net.subprocesses import call, execute

        c, k, a, log, reg = u.client, u.context, u.storage, u.log, u.register

        def learn(text: str) -> None:
            for match in re.finditer(r"geheim:([0-9a-f]{8,})", text):
                reg.remember(match.group(1))

        # Login: cookie (Set-Cookie), logintoken (response), password (body)
        with c.send("GET", f"{P}/login/index.php") as r:
            page = r.content(1 << 20).decode()
        token = re.search(r'name="logintoken" value="([0-9a-f]+)"', page).group(1)
        reg.remember(token)
        form = {"username": u.credentials.user, "password": u.credentials.user_password, "logintoken": token}
        with c.send("POST", f"{P}/login/index.php", form=form) as r:
            with c.redirect(r) as test:
                assert c.redirect(test) == ChainEnded("P2")

        # sesskey from the response, then library logging and warnings with a secret
        with c.send("GET", f"{P}/my/courses.php") as r:
            sesskey = re.search(r'"sesskey":"([0-9a-f]+)"', r.content(1 << 20).decode()).group(1)
        reg.remember(sesskey)
        logging.getLogger("httpx").warning("sesskey=%s", sesskey)
        logging.getLogger("httpcore.http11").error("verbindung " + sesskey)
        logging.getLogger().error("root " + sesskey)
        warnings.warn("warnung " + sesskey)

        # Query: sesskey in P11
        k.set_role(1, Role.STUDENT)
        batch = [{"index": 0, "methodname": "core_courseformat_get_state", "args": {"courseid": 1}}]
        with c.send("POST", f"{P}/lib/ajax/service.php?sesskey={sesskey}&info=core_courseformat_get_state",
                      json=batch) as r:
            r.content(1 << 20)

        # Response with secrets and links; Markdown links canonical, raw page rejected
        with c.send("GET", f"{P}/course/view.php?id=1", course=1) as r:
            page = r.content(1 << 20).decode()
        learn(page)
        special = next(json.loads(z[6:])["geheim"] for z in page.splitlines() if z.startswith("JSON: "))
        reg.remember(special)

        def state_with_secret():
            s = state.load(a)
            s.courses["1"] = {"semester": special}
            state.save(a, s)
        course = a.create_folder(a.root / "data" / "WS2026-27" / "Kurs")
        links = "\n".join(z for z in page.splitlines() if z.startswith("Link:"))
        a.write(course / "instructions.md", replace_links(links, reg))
        incomplete = 0
        for attempt in (
            lambda: a.write(course / "seite_roh.html", page),
            lambda: a.create_folder(course / f"01 Abschnitt {sesskey}"),
            lambda: a.write(course / f"{sesskey}.txt", b"x"),
            lambda: a.write(course / "daten.json", json.dumps({"x": special})),
            lambda: a.write_json(course / "daten2.json", {"x": special}),
            state_with_secret,
        ):
            try:
                attempt()
            except SecretInOutput:
                incomplete += 1

        # Content-Disposition with PAUL session and byte stream with a secret across the chunk boundary
        k.remember_link(P7, Origin(rule="P4", course=1))
        with c.send("GET", P7, course=1) as r:
            name = re.search(r'filename="([^"]+)"', r.head["content-disposition"]).group(1)
            try:
                a.write_stream(course / name, r.stream())
            except SecretInOutput:
                incomplete += 1
        with c.send("GET", P7, course=1) as r:
            try:
                a.write_stream(course / "download.bin", r.stream())
            except SecretInOutput:
                incomplete += 1

        # Subprocess: fake ffmpeg writes the secret to stdout and stderr
        a.write(course / "ein.mp4", b"\x00" * 16)
        roots = (a.root / "data",)
        work, fd = a.open_work_file()  # the work file below state/encoding-work/ (D159)
        try:
            with execute(call("ffmpeg", str(course / "ein.mp4"), reg, roots), log, reg, roots,
                         work_fd=fd) as stream_ffmpeg:
                list(stream_ffmpeg)
        finally:
            os.close(fd)
            a.remove_work_file(work)

        # Abort in the middle of write_stream (slow, so that the scan sees the temp file)
        def stream():
            yield b"a" * 1000
            time.sleep(0.3)
            yield b"b" * 1000
            time.sleep(0.3)
            raise RuntimeError("abbruch " + sesskey)

        try:
            a.write_stream(course / "abbruch.bin", stream())
        except RuntimeError as exception:
            log.event(level="error", error=ErrorCode.INTERNAL_ERROR, location=location_of(exception))

        assert incomplete == 8
        # Exception with secrets in the text, up to the CLI
        raise ValueError(f"Ausnahme {sesskey} {u.credentials.user_password}")
        return [Area("panda", AreaStatus.INCOMPLETE)]


def start() -> int:
    _net_block()
    for name in ("httpx", "httpcore", ""):
        logging.getLogger(name).addHandler(logging.StreamHandler(sys.stderr))
    from helpers.testserver import RedirectingTransport
    from upb_sync import cli
    from upb_sync_core.net import transport

    port = int(os.environ["TESTSERVER_PORT"])
    original = transport.Transport.__init__
    transport.Transport.__init__ = lambda self, base=None: original(self, RedirectingTransport(port))
    cli.SOURCES.clear()
    cli.SOURCES["panda"] = ChannelAdapter
    return cli.main(["--source", "panda"])
