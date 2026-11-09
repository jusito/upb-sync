"""Login notes of a run to `upb-sync-scheduler` over the pipe in `SYNC_LOGIN_FD` (D470, plan login-backoff).

The child writes one line `<event> <source>` per event: `attempt` right before the request with the credentials,
`accepted` once the source accepted them, `refused` on `login_refused` or `password_expired` (D194). Fixed words,
never values. Without the variable (live check, a direct call) it writes nothing. The lines stay readable after a
crash of the child; the scheduler notes the login block from them (`schedule_plan.note_login`).
"""

import os
import re
import stat

VARIABLE = "SYNC_LOGIN_FD"
_EVENTS = ("attempt", "accepted", "refused")
_SOURCES = ("panda", "paul")


def report(event: str, source: str) -> None:
    """Child side: one line, only into a pipe above the standard descriptors; every error is silent."""
    value = os.environ.get(VARIABLE, "")
    if re.fullmatch(r"[0-9]{1,4}", value) is None or int(value) <= 2:
        return
    try:
        if stat.S_ISFIFO(os.fstat(int(value)).st_mode):
            os.write(int(value), f"{event} {source}\n".encode("ascii"))
    except OSError:
        pass


class Logins:
    """Scheduler side: the login state the lines of one child give so far."""

    def __init__(self):
        self.open, self.accepted, self.refused, self._rest = set(), set(), False, b""

    def feed(self, data: bytes) -> None:
        *lines, self._rest = (self._rest + data).split(b"\n")
        for line in lines:
            event, _, source = line.decode("ascii", "replace").partition(" ")
            if event not in _EVENTS or source not in _SOURCES:
                continue
            if event == "attempt":
                self.open.add(source)
            elif event == "accepted":
                self.open.discard(source)
                self.accepted.add(source)
            else:
                self.refused = True

    @property
    def status(self) -> str | None:
        """`refused` once a source refused; `logged_in` when at least one source accepted and no attempt is open;
        else None (before the login or during it)."""
        if self.refused:
            return "refused"
        return "logged_in" if self.accepted and not self.open else None
