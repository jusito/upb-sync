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


def _netzsperre() -> None:
    original = socket.socket.connect

    def connect(self, adresse):
        if isinstance(adresse, tuple) and adresse[0] != "127.0.0.1":
            raise RuntimeError("Netzsperre")
        return original(self, adresse)

    socket.socket.connect = connect


class KanalAdapter:
    name = "panda"
    braucht_zugang = True

    def synchronisiere(self, u):
        from panda_sync.ablage import state
        from panda_sync.ablage.ablage import SecretInAusgabe
        from panda_sync.ausgabe.fehler import Fehler, ort_von
        from panda_sync.ausgabe.links import ersetze_links
        from panda_sync.lauf import Bereich, Zustand
        from panda_sync.netz.client import KetteBeendet
        from panda_sync.netz.kontext import Herkunft, Rolle
        from panda_sync.netz.unterprozess import aufruf, fuehre_aus

        c, k, a, log, reg = u.client, u.kontext, u.ablage, u.log, u.register

        def lerne(text: str) -> None:
            for treffer in re.finditer(r"geheim:([0-9a-f]{8,})", text):
                reg.merke(treffer.group(1))

        # Login: Cookie (Set-Cookie), logintoken (Antwort), Passwort (Body)
        with c.senden("GET", f"{P}/login/index.php") as r:
            seite = r.inhalt(1 << 20).decode()
        token = re.search(r'name="logintoken" value="([0-9a-f]+)"', seite).group(1)
        reg.merke(token)
        form = {"username": u.zugang.benutzer, "password": u.zugang.passwort, "logintoken": token}
        with c.senden("POST", f"{P}/login/index.php", form=form) as r:
            with c.redirect(r) as test:
                assert c.redirect(test) == KetteBeendet("P2")

        # sesskey aus der Antwort, dann Bibliothekslogging und warnings mit Secret
        with c.senden("GET", f"{P}/my/courses.php") as r:
            sesskey = re.search(r'"sesskey":"([0-9a-f]+)"', r.inhalt(1 << 20).decode()).group(1)
        reg.merke(sesskey)
        logging.getLogger("httpx").warning("sesskey=%s", sesskey)
        logging.getLogger("httpcore.http11").error("verbindung " + sesskey)
        logging.getLogger().error("root " + sesskey)
        warnings.warn("warnung " + sesskey)

        # Query: sesskey in P11
        k.setze_rolle(1, Rolle.STUDIEREND)
        batch = [{"index": 0, "methodname": "core_courseformat_get_state", "args": {"courseid": 1}}]
        with c.senden("POST", f"{P}/lib/ajax/service.php?sesskey={sesskey}&info=core_courseformat_get_state",
                      json=batch) as r:
            r.inhalt(1 << 20)

        # Antwort mit Secrets und Links; Markdown-Links kanonisch, Rohseite abgelehnt
        with c.senden("GET", f"{P}/course/view.php?id=1", kurs=1) as r:
            seite = r.inhalt(1 << 20).decode()
        lerne(seite)
        sonder = next(json.loads(z[6:])["geheim"] for z in seite.splitlines() if z.startswith("JSON: "))
        reg.merke(sonder)

        def state_mit_secret():
            s = state.lade(a)
            s.kurse["1"] = {"semester": sonder}
            state.speichere(a, s)
        kurs = a.platziere(a.wurzel / "data" / "WS2026-27" / "Kurs__1", "__1")
        links = "\n".join(z for z in seite.splitlines() if z.startswith("Link:"))
        a.schreibe(kurs / "anweisungen.md", ersetze_links(links, reg))
        unvollstaendig = 0
        for versuch in (
            lambda: a.schreibe(kurs / "seite_roh.html", seite),
            lambda: a.platziere(kurs / f"01_Abschnitt {sesskey}__s5", "__s5"),
            lambda: a.schreibe(kurs / f"{sesskey}.txt", b"x"),
            lambda: a.schreibe(kurs / "daten.json", json.dumps({"x": sonder})),
            lambda: a.schreibe_json(kurs / "daten2.json", {"x": sonder}),
            state_mit_secret,
        ):
            try:
                versuch()
            except SecretInAusgabe:
                unvollstaendig += 1

        # Content-Disposition mit PAUL-Session und Byte-Strom mit Secret über die Chunk-Grenze
        k.merke_link(P7, Herkunft(regel="P4", kurs=1))
        with c.senden("GET", P7, kurs=1) as r:
            name = re.search(r'filename="([^"]+)"', r.kopf["content-disposition"]).group(1)
            try:
                a.schreibe_strom(kurs / name, r.strom())
            except SecretInAusgabe:
                unvollstaendig += 1
        with c.senden("GET", P7, kurs=1) as r:
            try:
                a.schreibe_strom(kurs / "download.bin", r.strom())
            except SecretInAusgabe:
                unvollstaendig += 1

        # Unterprozess: Fake-ffmpeg schreibt das Secret auf stdout und stderr
        a.schreibe(kurs / "ein.mp4", b"\x00" * 16)
        wurzeln = (a.wurzel / "data",)
        with fuehre_aus(aufruf("ffmpeg", str(kurs / "ein.mp4"), reg, wurzeln), log, reg, wurzeln) as strom_ffmpeg:
            list(strom_ffmpeg)

        # Abbruch mitten in schreibe_strom (langsam, damit der Scan die Temp-Datei sieht)
        def strom():
            yield b"a" * 1000
            time.sleep(0.3)
            yield b"b" * 1000
            time.sleep(0.3)
            raise RuntimeError("abbruch " + sesskey)

        try:
            a.schreibe_strom(kurs / "abbruch.bin", strom())
        except RuntimeError as ausnahme:
            log.ereignis(stufe="fehler", fehler=Fehler.INTERNER_FEHLER, ort=ort_von(ausnahme))

        assert unvollstaendig == 8
        # Ausnahme mit Secrets im Text, bis zur CLI
        raise ValueError(f"Ausnahme {sesskey} {u.zugang.passwort}")
        return [Bereich("panda", Zustand.UNVOLLSTAENDIG)]


def starte() -> int:
    _netzsperre()
    for name in ("httpx", "httpcore", ""):
        logging.getLogger(name).addHandler(logging.StreamHandler(sys.stderr))
    from hilfen.testserver import UmbiegenderTransport
    from panda_sync import cli
    from panda_sync.netz import transport

    port = int(os.environ["TESTSERVER_PORT"])
    original = transport.Transport.__init__
    transport.Transport.__init__ = lambda self, basis=None: original(self, UmbiegenderTransport(port))
    cli.QUELLEN.clear()
    cli.QUELLEN["panda"] = KanalAdapter
    return cli.main(["--quelle", "panda"])
