"""Smoke-Test: Paket importierbar, Netzsperre aktiv."""

import socket

import pytest


def test_paket_importierbar_und_netz_gesperrt():
    import panda_sync

    assert panda_sync.__name__ == "panda_sync"
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="Netzsperre"):
            s.connect(("192.0.2.1", 443))
    finally:
        s.close()
