"""Shared test infrastructure, loaded as plugin `-p helpers.plugin` for the tests of every workspace member.

Network block (autouse): tests may only reach 127.0.0.1. Every other
connection, even a DNS lookup of foreign names, fails.
"""

import io
import os
import socket

import pytest

# Fixtures that tests of several members need (plan repo-layout §8).
pytest_plugins = ["helpers.media_fixtures", "helpers.panda_fixtures"]

_ALLOWED = {"127.0.0.1", "localhost"}
_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex
_original_getaddrinfo = socket.getaddrinfo


def _check_address(address):
    if isinstance(address, tuple) and address and address[0] not in _ALLOWED:
        raise RuntimeError("Netzsperre: Verbindung nur zu 127.0.0.1 erlaubt")


def _blocked_connect(self, address):
    _check_address(address)
    return _original_connect(self, address)


def _blocked_connect_ex(self, address):
    _check_address(address)
    return _original_connect_ex(self, address)


def _blocked_getaddrinfo(host, *args, **kwargs):
    if host not in _ALLOWED and host is not None:
        raise RuntimeError("Netzsperre: DNS nur für 127.0.0.1")
    return _original_getaddrinfo(host, *args, **kwargs)


@pytest.fixture(autouse=True)
def no_operator_exports(monkeypatch):
    for name in list(os.environ):
        if name.startswith(('PANDA_', 'IMT_', 'UNI_ZUGANG_', 'SYNC_', 'VIDEO_', 'DAV_')):
            monkeypatch.delenv(name)


@pytest.fixture(autouse=True)
def signal_handlers():
    """`cli.main` leaves SIGTERM/SIGINT ignored after a run (D72); in-process tests get them back."""
    import signal

    before = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGINT)}
    yield
    for number, handler in before.items():
        signal.signal(number, handler)


@pytest.fixture(autouse=True)
def python_channels():
    """Entry points install guards for the whole process (plan operator-config §6.3) and a console mirror (§6.2);
    in-process tests get the channels, the root logger and no mirror back."""
    import logging
    import sys
    import threading
    import warnings

    root = logging.getLogger()
    before = (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning, logging.lastResort,
              list(root.handlers), root.level)
    yield
    (sys.excepthook, threading.excepthook, sys.unraisablehook, warnings.showwarning, logging.lastResort,
     handlers, level) = before
    for handler in list(root.handlers):
        root.removeHandler(handler)
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level)
    from upb_sync_core.output import console
    console.uninstall()


@pytest.fixture(autouse=True)
def net_block(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _blocked_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", _blocked_getaddrinfo)
    yield


@pytest.fixture
def testserver():
    from helpers.testserver import Testserver

    server = Testserver()
    yield server
    server.stop()


class NetEnvironment:
    """Productive PolicyClient with the test transport against the local server."""

    def __init__(self, server, log_dir):
        from helpers.policy_cases import base
        from helpers.testserver import RedirectingTransport
        from upb_sync_core.output.log import Log
        from upb_sync_core.secret.register import SecretRegister
        from upb_sync_core.net.client import PolicyClient
        from upb_sync_core.net.context import Context
        from upb_sync_core.net.transport import Transport

        self.server = server
        self.register = SecretRegister()
        self.context = Context()
        base(self.context)
        self.log_dir = log_dir
        self.log = Log.open_in(log_dir, self.register, strict=True, stderr=io.StringIO())
        self.redirected = RedirectingTransport(server.port)
        self.client = PolicyClient(self.context, self.log, self.register, Transport(self.redirected))

    def state_now(self):
        return (self.redirected.calls, len(self.server.requests))

    def log_lines(self):
        import json

        (file,) = self.log_dir.iterdir()
        return [json.loads(z) for z in file.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def net(testserver, tmp_path):
    environment = NetEnvironment(testserver, tmp_path / "logs")
    yield environment
    environment.log.close()
    environment.client.close()
