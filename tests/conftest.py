"""Gemeinsame Test-Infrastruktur.

Netzsperre (autouse): Tests dürfen nur 127.0.0.1 erreichen. Jede andere
Verbindung, auch eine DNS-Auflösung fremder Namen, schlägt fehl.
"""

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
def netzsperre(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _gesperrt_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _gesperrt_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", _gesperrt_getaddrinfo)
    yield
