import io
import secrets
import pytest
from panda_sync.ablage.ablage import Ablage
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister
from panda_sync.geheim.zugang import Zugang
from panda_sync.netz.client import PolicyClient
from panda_sync.netz.kontext import Kontext
from panda_sync.netz.transport import Transport
from panda_sync.quellen.basis import Umgebung
from hilfen.testserver import UmbiegenderTransport
from hilfen.paul_mock import PaulMock

@pytest.fixture
def d_umgebung(testserver,tmp_path):
    register=SecretRegister();log=Log.oeffne(tmp_path/'logs',register,streng=True,stderr=io.StringIO())
    kontext=Kontext();client=PolicyClient(kontext,log,register,Transport(UmbiegenderTransport(testserver.port)))
    zugang=Zugang(secrets.token_urlsafe(16),secrets.token_urlsafe(24))
    register.merke(zugang.benutzer);register.merke(zugang.passwort)
    u=Umgebung(client,kontext,Ablage(tmp_path,register,log),log,register,False,zugang)
    yield u
    client.schliessen();log.schliessen()

@pytest.fixture
def paul_mock(testserver):
    return PaulMock(testserver)
