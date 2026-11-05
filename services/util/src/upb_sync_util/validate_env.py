#!/opt/venv/bin/python
"""`validate-env`: check every variable of the `.env` before any service starts (plan calendar-sync §3b, D116).

Runs every check of `env_checks.CHECKS`, also after the first error. One line per check on stderr, then every
error again as a summary; the lines name the variable and the rule, never the value (D114). Exit 0 or 4.
"""

import os
import sys

from upb_sync_core import env_checks

PREFIX = "[validate-env]"


def main(argv=None, environ=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    environ = os.environ if environ is None else environ
    if argv:
        print(f"{PREFIX} ERROR call: validate-env takes no arguments", file=sys.stderr)
        return 4
    errors = []
    disabled = env_checks.calendar_disabled(environ)
    for name, check in env_checks.CHECKS.items():
        if disabled and name in env_checks.DAV:
            continue
        rule = check(environ)
        if rule is None:
            print(f"{PREFIX} OK {name}", file=sys.stderr)
        else:
            errors.append(f"{PREFIX} ERROR {name}: {rule}")
            print(errors[-1], file=sys.stderr)
    if disabled:
        print(f"{PREFIX} OK DAV_*: calendar disabled", file=sys.stderr)
    if errors:
        print(f"{PREFIX} {len(errors)} error(s):", file=sys.stderr)
        for line in errors:
            print(line, file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
