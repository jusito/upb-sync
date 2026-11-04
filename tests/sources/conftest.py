import io
import secrets
import pytest
from panda_sync.storage.storage import Storage
from panda_sync.output.log import Log
from panda_sync.secret.register import SecretRegister
from panda_sync.secret.credentials import Credentials
from panda_sync.net.client import PolicyClient
from panda_sync.net.context import Context
from panda_sync.net.transport import Transport
from panda_sync.sources.base import Environment
from helpers.testserver import RedirectingTransport
from helpers.paul_mock import PaulMock

@pytest.fixture
def d_environment(testserver,tmp_path):
    register=SecretRegister();log=Log.open_in(tmp_path/'logs',register,strict=True,stderr=io.StringIO())
    context=Context();client=PolicyClient(context,log,register,Transport(RedirectingTransport(testserver.port)))
    credentials=Credentials(secrets.token_urlsafe(16),secrets.token_urlsafe(24))
    register.remember(credentials.user);register.remember(credentials.user_password)
    u=Environment(client,context,Storage(tmp_path,register,log),log,register,False,credentials)
    yield u
    client.close();log.close()

@pytest.fixture
def paul_mock(testserver):
    return PaulMock(testserver)
