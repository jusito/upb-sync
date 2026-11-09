#!/opt/venv/bin/python
"""`validate-env`: check every variable of the `.env` before any service starts (plan calendar-sync §3b, D116).

Runs every check of `env_checks.CHECKS`, also after the first error. One line per check on stderr, then every
error again as a summary; the lines name the variable and the rule, never the value (D114). Exit 0 or 4.
Every line goes through `emit` (plan operator-config §6.2).
"""

import os
import sys

from upb_sync_core import env_checks
from upb_sync_core.output import console
from upb_sync_core.output.log import install_guards
from upb_sync_core.secret.register import SecretRegister

PREFIX = "[validate-env]"
SECRETS = ("IMT_USER", "IMT_PASS", "DAV_PASSWORD", "VPN_CERTIFICATE", "VPN_CERTIFICATE_PASSWORD")
_REGISTER = SecretRegister()


def _remember(environ) -> None:
    """The values that pass their own check: a line that would contain one is replaced (plan operator-config §6.2)."""
    global _REGISTER
    _REGISTER = SecretRegister()
    for name in SECRETS:
        if env_checks.CHECKS[name](environ) is None and environ.get(name):
            _REGISTER.remember(environ[name])


def emit(line: str) -> None:
    """The one writer of validate-env: the checked line on stderr, then into the console file (plan §6.2)."""
    if _REGISTER.contains(line):
        line = f"{PREFIX} ERROR secret_filtered"
    sys.stderr.write(line + "\n")
    sys.stderr.flush()
    console.mirror(line)


def main(argv=None, environ=None) -> int:
    install_guards()  # plan operator-config §6.3 (D176)
    console.install("validate-env", owner_required=True)
    argv = sys.argv[1:] if argv is None else list(argv)
    environ = os.environ if environ is None else environ
    _remember(environ)
    if argv:
        emit(f"{PREFIX} ERROR call: validate-env takes no arguments")
        return 4
    errors = []
    disabled = env_checks.calendar_disabled(environ)
    for name, check in env_checks.CHECKS.items():
        if disabled and name in env_checks.DAV:
            continue
        rule = check(environ)
        if rule is None:
            emit(f"{PREFIX} OK {name}")
        else:
            errors.append(f"{PREFIX} ERROR {name}: {rule}")
            emit(errors[-1])
    if disabled:
        emit(f"{PREFIX} OK DAV_*: calendar disabled")
    if errors:
        emit(f"{PREFIX} {len(errors)} error(s):")
        for line in errors:
            emit(line)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
