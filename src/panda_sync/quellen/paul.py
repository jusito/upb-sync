"""PAUL (CampusNet): Login, Stundenplan, Prüfungen. Umsetzung in AP D, F."""

from panda_sync.quellen.basis import LeereQuelle


class PaulQuelle(LeereQuelle):
    name = "paul"
    braucht_zugang = True
