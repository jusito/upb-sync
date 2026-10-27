"""Uni-Web: Semester- und Vorlesungszeiten, Fristen-Seite. Umsetzung in AP D."""

from panda_sync.quellen.basis import LeereQuelle


class UniWebQuelle(LeereQuelle):
    name = "uni-web"
    braucht_zugang = False
