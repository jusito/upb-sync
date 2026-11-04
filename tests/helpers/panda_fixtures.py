import secrets

import pytest

from helpers.panda_routes import PandaRoutes
from upb_sync_core.storage.storage import Storage
from upb_sync_core.secret.credentials import Credentials
from upb_sync.sources.base import Environment


@pytest.fixture
def panda(net, tmp_path):
    for name in ("data", "submissions", "state"):
        (tmp_path / name).mkdir()
    credentials = Credentials(secrets.token_hex(10), secrets.token_hex(12))
    for val in (credentials.user, credentials.user_password):
        net.register.remember(val)
    u = Environment(net.client, net.context, Storage(tmp_path, net.register, net.log),
                 net.log, net.register, False, credentials)
    return u, PandaRoutes(net.server)
