"""Protocol `Source` and the environment every adapter receives (plan §2.2)."""

from dataclasses import dataclass, field
from typing import Protocol

from upb_sync_core import env_checks
from upb_sync_core.storage.storage import Storage
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.output.log import Log
from upb_sync_core.secret.register import SecretRegister
from upb_sync_core.secret.credentials import Credentials
from upb_sync_core.run import Area, AreaStatus
from upb_sync_core.net.client import PolicyClient
from upb_sync_core.net.context import Context


@dataclass
class Environment:
    client: PolicyClient
    context: Context
    storage: Storage
    log: Log
    register: SecretRegister  # Adapters register sesskey, tokens and the PAUL session on receipt
    credentials: Credentials | None = None
    # SYNC_FACULTIES (plan calendar-tweaks §5.1): the faculties whose deadline rules PAUL and Uni-Web write
    faculties: frozenset[str] = field(default_factory=lambda: env_checks.faculties({}))
    # SYNC_VIDEOS (plan env-options §F): off loads no video; what was loaded before stays and counts as seen
    videos: bool = True


class Source(Protocol):
    name: str
    needs_credentials: bool

    def sync(self, environment: Environment) -> list[Area]: ...


class EmptySource:
    """Adapter without implementation: reports its area as incomplete (plan A-5)."""

    name = ""
    needs_credentials = False

    def sync(self, environment: Environment) -> list[Area]:
        environment.log.event(level="warning", source=self.name, error=ErrorCode.NOT_IMPLEMENTED)
        return [Area(self.name, AreaStatus.INCOMPLETE, ErrorCode.NOT_IMPLEMENTED)]
