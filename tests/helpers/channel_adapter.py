"""Fake-Adapter nur für den Kanal-Test (Plan Schritt 9, S3, T-05 Teil A).

Läuft im Unterprozess der CLI. Er lernt seine Secrets wie ein echter Adapter
aus den Antworten des lokalen Servers und registriert sie, dann versucht er,
sie über jeden Ausgabekanal hinauszutragen.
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

    def sync(self, u):
        from panda_sync.storage import state
        from panda_sync.storage.storage import SecretInOutput
        from panda_sync.output.errors import ErrorCode, location_of
        from panda_sync.output.links import replace_links
        from panda_sync.run import Area, AreaStatus
        from panda_sync.net.client import ChainEnded
        from panda_sync.net.context import Origin, Role
        from panda_sync.net.subprocesses import call, execute

        c, k, a, log, reg = u.client, u.context, u.storage, u.log, u.register

        def learn(text: str) -> None:
            for match in re.finditer(r"geheim:([0-9a-f]{8,})", text):
                reg.remember(match.group(1))

        # Login: Cookie (Set-Cookie), logintoken (Antwort), Passwort (Body)
        with c.send("GET", f"{P}/login/index.php") as r:
            page = r.content(1 << 20).decode()
        token = re.search(r'name="logintoken" value="([0-9a-f]+)"', page).group(1)
        reg.remember(token)
        form = {"username": u.credentials.user, "password": u.credentials.user_password, "logintoken": token}
        with c.send("POST", f"{P}/login/index.php", form=form) as r:
            with c.redirect(r) as test:
                assert c.redirect(test) == ChainEnded("P2")

        # sesskey aus der Antwort, dann Bibliothekslogging und warnings mit Secret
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

        # Antwort mit Secrets und Links; Markdown-Links kanonisch, Rohseite abgelehnt
        with c.send("GET", f"{P}/course/view.php?id=1", kurs=1) as r:
            page = r.content(1 << 20).decode()
        learn(page)
        special = next(json.loads(z[6:])["geheim"] for z in page.splitlines() if z.startswith("JSON: "))
        reg.remember(special)

        def state_with_secret():
            s = state.load(a)
            s.kurse["1"] = {"semester": special}
            state.save(a, s)
        kurs = a.place(a.root / "data" / "WS2026-27" / "Kurs__1", "__1")
        links = "\n".join(z for z in page.splitlines() if z.startswith("Link:"))
        a.write(kurs / "anweisungen.md", replace_links(links, reg))
        incomplete = 0
        for attempt in (
            lambda: a.write(kurs / "seite_roh.html", page),
            lambda: a.place(kurs / f"01_Abschnitt {sesskey}__s5", "__s5"),
            lambda: a.write(kurs / f"{sesskey}.txt", b"x"),
            lambda: a.write(kurs / "daten.json", json.dumps({"x": special})),
            lambda: a.write_json(kurs / "daten2.json", {"x": special}),
            state_with_secret,
        ):
            try:
                attempt()
            except SecretInOutput:
                incomplete += 1

        # Content-Disposition mit PAUL-Session und Byte-Strom mit Secret über die Chunk-Grenze
        k.remember_link(P7, Origin(rule="P4", kurs=1))
        with c.send("GET", P7, kurs=1) as r:
            name = re.search(r'filename="([^"]+)"', r.head["content-disposition"]).group(1)
            try:
                a.write_stream(kurs / name, r.stream())
            except SecretInOutput:
                incomplete += 1
        with c.send("GET", P7, kurs=1) as r:
            try:
                a.write_stream(kurs / "download.bin", r.stream())
            except SecretInOutput:
                incomplete += 1

        # Unterprozess: Fake-ffmpeg schreibt das Secret auf stdout und stderr
        a.write(kurs / "ein.mp4", b"\x00" * 16)
        roots = (a.root / "data",)
        with execute(call("ffmpeg", str(kurs / "ein.mp4"), reg, roots), log, reg, roots) as stream_ffmpeg:
            list(stream_ffmpeg)

        # Abbruch mitten in schreibe_strom (langsam, damit der Scan die Temp-Datei sieht)
        def stream():
            yield b"a" * 1000
            time.sleep(0.3)
            yield b"b" * 1000
            time.sleep(0.3)
            raise RuntimeError("abbruch " + sesskey)

        try:
            a.write_stream(kurs / "abbruch.bin", stream())
        except RuntimeError as exception:
            log.event(stufe="fehler", fehler=ErrorCode.INTERNAL_ERROR, ort=location_of(exception))

        assert incomplete == 8
        # Ausnahme mit Secrets im Text, bis zur CLI
        raise ValueError(f"Ausnahme {sesskey} {u.credentials.user_password}")
        return [Area("panda", AreaStatus.INCOMPLETE)]


def start() -> int:
    _net_block()
    for name in ("httpx", "httpcore", ""):
        logging.getLogger(name).addHandler(logging.StreamHandler(sys.stderr))
    from helpers.testserver import RedirectingTransport
    from panda_sync import cli
    from panda_sync.net import transport

    port = int(os.environ["TESTSERVER_PORT"])
    original = transport.Transport.__init__
    transport.Transport.__init__ = lambda self, base=None: original(self, RedirectingTransport(port))
    cli.SOURCES.clear()
    cli.SOURCES["panda"] = ChannelAdapter
    return cli.main(["--quelle", "panda"])
