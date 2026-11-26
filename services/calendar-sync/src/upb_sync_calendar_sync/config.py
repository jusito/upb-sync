"""DAV_SERVER, DAV_USER and DAV_PASSWORD (plan calendar-sync §3; D96, D102, D114, D115) and the CALENDAR_* options
(plan env-options §G).

The same checks as `validate-env` (`env_checks`), as the service's second line. The password is read once,
registered together with the Basic header value and removed from the environment, also when it is invalid.
No error carries a value.
"""

import base64
from dataclasses import dataclass, field

from upb_sync_core import env_checks
from upb_sync_core.env_checks import DavServer
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.secret.register import SecretRegister, SecretTooShort


class ConfigInvalid(Exception):
    """Carries only the error code and the variable name, never a value."""

    def __init__(self, error: ErrorCode, variable: str):
        super().__init__(error.value, variable)
        self.error = error
        self.variable = variable


@dataclass(frozen=True, repr=False)
class Config:
    server: DavServer
    user: str
    authorization: str
    options: env_checks.CalendarOptions = field(default_factory=env_checks.CalendarOptions)

    def __repr__(self) -> str:
        return "Config(server=***, user=***, authorization=***)"

    __str__ = __repr__


def load(environ, register: SecretRegister) -> Config | None:
    """None: the calendar is disabled (all three DAV_* without a value, D115)."""
    secret_value = environ.pop("DAV_PASSWORD", env_checks.DEFAULTS["DAV_PASSWORD"])
    view = {"DAV_SERVER": environ.get("DAV_SERVER", env_checks.DEFAULTS["DAV_SERVER"]),
            "DAV_USER": environ.get("DAV_USER", env_checks.DEFAULTS["DAV_USER"]), "DAV_PASSWORD": secret_value}
    if env_checks.calendar_disabled(view):
        return None
    for name, rule in env_checks.failures(view, env_checks.DAV):
        if name != "DAV_PASSWORD":
            raise ConfigInvalid(ErrorCode.DAV_CONFIG_INVALID, name)
        too_short = secret_value and not env_checks.has_control(secret_value)
        raise ConfigInvalid(ErrorCode.SECRET_TOO_SHORT if too_short else ErrorCode.CREDENTIALS_MISSING, name)
    for name, _ in env_checks.failures(environ, env_checks.CALENDAR):  # plan env-options §G: the same checks
        raise ConfigInvalid(ErrorCode.DAV_CONFIG_INVALID, name)
    user = view["DAV_USER"]
    token = base64.b64encode(f"{user}:{secret_value}".encode("utf-8")).decode("ascii")
    try:
        for secret in (secret_value, token, f"Basic {token}"):
            register.remember(secret)
    except SecretTooShort:
        raise ConfigInvalid(ErrorCode.SECRET_TOO_SHORT, "DAV_PASSWORD") from None
    return Config(env_checks.parse_dav_server(view["DAV_SERVER"]), user, f"Basic {token}",
                  env_checks.calendar_options(environ))
