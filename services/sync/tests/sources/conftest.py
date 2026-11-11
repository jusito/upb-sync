import io
import secrets
import pytest
from upb_sync_core.storage.storage import Storage
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.secret.credentials import Credentials
from upb_sync_core.net.client import PolicyClient
from upb_sync_core.net.context import Context
from upb_sync_core.net.transport import Transport
from upb_sync.sources.base import Environment
from helpers.testserver import RedirectingTransport
from helpers.paul_mock import PaulMock

@pytest.fixture
def d_environment(testserver,tmp_path):
    register=SecretRegister();log=Log.open_in(tmp_path/'logs',register,strict=True,stderr=io.StringIO())
    context=Context();client=PolicyClient(context,log,register,Transport(RedirectingTransport(testserver.port)))
    credentials=Credentials(secrets.token_urlsafe(16),secrets.token_urlsafe(24))
    register.remember(credentials.user);register.remember(credentials.user_password)
    u=Environment(client,context,Storage(tmp_path,register,log),log,register,credentials)
    yield u
    client.close();log.close()

@pytest.fixture
def paul_mock(testserver,monkeypatch):
    from upb_sync.sources import paul_login
    mock=PaulMock(testserver)
    monkeypatch.setattr(paul_login,'SLEEP',mock.sleep);monkeypatch.setattr(paul_login,'CLOCK',mock.clock)
    return mock
