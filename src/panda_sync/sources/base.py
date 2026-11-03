"""Protokoll `Quelle` und die Umgebung, die jeder Adapter bekommt (Plan §2.2)."""

from dataclasses import dataclass
from typing import Protocol

from panda_sync.storage.storage import Storage
from panda_sync.output.errors import ErrorCode
from panda_sync.output.log import Log
from panda_sync.secret.register import SecretRegister
from panda_sync.secret.credentials import Credentials
from panda_sync.run import Area, AreaStatus
from panda_sync.net.client import PolicyClient
from panda_sync.net.context import Context


@dataclass
class Environment:
    client: PolicyClient
    context: Context
    storage: Storage
    log: Log
    register: SecretRegister  # Adapter registrieren sesskey, Tokens, PAUL-Session beim Empfang
    dry_run: bool
    credentials: Credentials | None = None


class Source(Protocol):
    name: str
    needs_credentials: bool

    def sync(self, environment: Environment) -> list[Area]: ...


class EmptySource:
    """Adapter ohne Umsetzung: meldet seinen Bereich als unvollständig (Plan A-5)."""

    name = ""
    needs_credentials = False

    def sync(self, environment: Environment) -> list[Area]:
        environment.log.event(stufe="warnung", quelle=self.name, fehler=ErrorCode.NOT_IMPLEMENTED)
        return [Area(self.name, AreaStatus.INCOMPLETE, ErrorCode.NOT_IMPLEMENTED)]
