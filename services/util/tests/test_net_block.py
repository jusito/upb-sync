"""The network block of `helpers.plugin` also holds in the tests of this member (plan repo-layout RL3)."""

import socket

import pytest


def test_network_block_holds_in_member_tests():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="Netzsperre"):
            s.connect(("192.0.2.1", 443))
    finally:
        s.close()
