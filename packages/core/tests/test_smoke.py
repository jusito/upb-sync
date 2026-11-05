"""Smoke test: package importable, network block active."""

import socket

import pytest


def test_package_importable_and_net_blocked():
    import upb_sync_core

    assert upb_sync_core.__name__ == "upb_sync_core"
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="Netzsperre"):
            s.connect(("192.0.2.1", 443))
    finally:
        s.close()
