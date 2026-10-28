"""Gemeinsame Test-Infrastruktur.

Netzsperre (autouse): Tests dürfen nur 127.0.0.1 erreichen. Jede andere
Verbindung, auch eine DNS-Auflösung fremder Namen, schlägt fehl.
"""

import io
import os
import socket

import pytest

_ERLAUBT = {"127.0.0.1", "localhost"}
_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex
_original_getaddrinfo = socket.getaddrinfo


def _pruefe_adresse(adresse):
    if isinstance(adresse, tuple) and adresse and adresse[0] not in _ERLAUBT:
        raise RuntimeError("Netzsperre: Verbindung nur zu 127.0.0.1 erlaubt")


def _gesperrt_connect(self, adresse):
    _pruefe_adresse(adresse)
    return _original_connect(self, adresse)


def _gesperrt_connect_ex(self, adresse):
    _pruefe_adresse(adresse)
    return _original_connect_ex(self, adresse)


def _gesperrt_getaddrinfo(host, *args, **kwargs):
    if host not in _ERLAUBT and host is not None:
        raise RuntimeError("Netzsperre: DNS nur für 127.0.0.1")
    return _original_getaddrinfo(host, *args, **kwargs)


@pytest.fixture(autouse=True)
def keine_operator_exports(monkeypatch):
    for name in list(os.environ):
        if name.startswith(('PANDA_', 'IMT_', 'UNI_ZUGANG_', 'SYNC_')):
            monkeypatch.delenv(name)


@pytest.fixture(autouse=True)
def netzsperre(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _gesperrt_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _gesperrt_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", _gesperrt_getaddrinfo)
    yield


@pytest.fixture
def testserver():
    from hilfen.testserver import Testserver

    server = Testserver()
    yield server
    server.stoppen()


class NetzUmgebung:
    """Produktiver PolicyClient mit Test-Transport gegen den lokalen Server."""

    def __init__(self, server, logverzeichnis):
        from hilfen.policy_faelle import basis
        from hilfen.testserver import UmbiegenderTransport
        from panda_sync.ausgabe.log import Log
        from panda_sync.geheim.register import SecretRegister
        from panda_sync.netz.client import PolicyClient
        from panda_sync.netz.kontext import Kontext
        from panda_sync.netz.transport import Transport

        self.server = server
        self.register = SecretRegister()
        self.kontext = Kontext()
        basis(self.kontext)
        self.logverzeichnis = logverzeichnis
        self.log = Log.oeffne(logverzeichnis, self.register, streng=True, stderr=io.StringIO())
        self.umgebogen = UmbiegenderTransport(server.port)
        self.client = PolicyClient(self.kontext, self.log, self.register, Transport(self.umgebogen))

    def stand(self):
        return (self.umgebogen.aufrufe, len(self.server.anfragen))

    def logzeilen(self):
        import json

        (datei,) = self.logverzeichnis.iterdir()
        return [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def netz(testserver, tmp_path):
    umgebung = NetzUmgebung(testserver, tmp_path / "logs")
    yield umgebung
    umgebung.log.schliessen()
    umgebung.client.schliessen()
