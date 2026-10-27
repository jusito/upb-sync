"""PANDA (Moodle): Login, Kurse, Termine. Umsetzung in AP B, C, F."""

from panda_sync.quellen.basis import LeereQuelle


class PandaQuelle(LeereQuelle):
    name = "panda"
    braucht_zugang = True
