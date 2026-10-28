import secrets

import pytest

from hilfen.panda_routen import PandaRouten
from panda_sync.ablage.ablage import Ablage
from panda_sync.geheim.zugang import Zugang
from panda_sync.quellen.basis import Umgebung


@pytest.fixture
def panda(netz, tmp_path):
    for name in ("data", "abgaben", "state"):
        (tmp_path / name).mkdir()
    zugang = Zugang(secrets.token_hex(10), secrets.token_hex(12))
    for wert in (zugang.benutzer, zugang.passwort):
        netz.register.merke(wert)
    u = Umgebung(netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log),
                 netz.log, netz.register, False, zugang)
    return u, PandaRouten(netz.server)
