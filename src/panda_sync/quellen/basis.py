"""Protokoll `Quelle` und die Umgebung, die jeder Adapter bekommt (Plan §2.2)."""

from dataclasses import dataclass
from typing import Protocol

from panda_sync.ablage.ablage import Ablage
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister
from panda_sync.geheim.zugang import Zugang
from panda_sync.lauf import Bereich, Zustand
from panda_sync.netz.client import PolicyClient
from panda_sync.netz.kontext import Kontext


@dataclass
class Umgebung:
    client: PolicyClient
    kontext: Kontext
    ablage: Ablage
    log: Log
    register: SecretRegister  # Adapter registrieren sesskey, Tokens, PAUL-Session beim Empfang
    dry_run: bool
    zugang: Zugang | None = None


class Quelle(Protocol):
    name: str
    braucht_zugang: bool

    def synchronisiere(self, umgebung: Umgebung) -> list[Bereich]: ...


class LeereQuelle:
    """Adapter ohne Umsetzung: meldet seinen Bereich als unvollständig (Plan A-5)."""

    name = ""
    braucht_zugang = False

    def synchronisiere(self, umgebung: Umgebung) -> list[Bereich]:
        umgebung.log.ereignis(stufe="warnung", quelle=self.name, fehler=Fehler.NICHT_UMGESETZT)
        return [Bereich(self.name, Zustand.UNVOLLSTAENDIG, Fehler.NICHT_UMGESETZT)]
