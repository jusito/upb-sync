"""Beide Timeline-Sichten vollständig lesen; ein Sicherheitslimit ist kein Listenende."""

from dataclasses import dataclass, replace

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.quellen.panda.seiten import PandaFehler
from panda_sync.quellen.panda.sitzung import NETZFEHLER

TIMELINE = "core_course_get_enrolled_courses_by_timeline_classification"


@dataclass(frozen=True)
class KursEintrag:
    id: int
    shortname: str
    fullname: str
    startdate: int
    inprogress: bool = False


@dataclass(frozen=True)
class Kursliste:
    kurse: tuple[KursEintrag, ...]
    vollstaendig: bool


def lese_kurse(sitzung):
    kurse, laufend = {}, set()
    vollstaendig = True
    for classification in ("allincludinghidden", "inprogress"):
        offset = 0
        try:
            for _ in range(20):
                (data,) = sitzung.ajax([(TIMELINE, {"classification": classification, "limit": 50, "offset": offset})])
                if not isinstance(data["courses"], list):
                    raise ValueError
                if not data["courses"]:
                    break
                for raw in data["courses"]:
                    if type(raw["id"]) is not int or raw["id"] <= 1 or \
                            not isinstance(raw["shortname"], str) or not isinstance(raw["fullname"], str) or \
                            type(raw.get("startdate", 0)) is not int:
                        raise ValueError
                    kurs = KursEintrag(raw["id"], raw["shortname"], raw["fullname"], raw.get("startdate", 0))
                    if kurs.id in kurse and kurse[kurs.id] != kurs:
                        raise ValueError
                    kurse[kurs.id] = kurs
                    if classification == "inprogress":
                        laufend.add(kurs.id)
                if type(data["nextoffset"]) is not int or data["nextoffset"] <= offset:
                    raise ValueError
                offset = data["nextoffset"]
            else:
                vollstaendig = False
        except PandaFehler as exc:
            if exc.fehler == Fehler.SITZUNG_VERLOREN:
                raise
            vollstaendig = False
        except (*NETZFEHLER, ValueError, TypeError, KeyError):
            vollstaendig = False
    return Kursliste(tuple(replace(k, inprogress=k.id in laufend) for k in kurse.values()), vollstaendig)
