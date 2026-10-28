"""Technische Module und ID-Baum aus `get_state`; keine lokalisierten Typnamen."""

import json
import re
from dataclasses import dataclass

from panda_sync.ausgabe.fehler import Fehler
from panda_sync.quellen.panda.seiten import PandaFehler


@dataclass(frozen=True)
class Abschnitt:
    id: int
    title: str
    position: int
    eltern: int | None


@dataclass(frozen=True)
class Aktivitaet:
    id: int
    name: str
    module: str
    abschnitt: int
    position: int


@dataclass(frozen=True)
class Struktur:
    kurs: int
    editmode: bool
    abschnitte: tuple[Abschnitt, ...]
    aktivitaeten: tuple[Aktivitaet, ...]
    module: dict[int, str]
    cmids: frozenset[int]


def _id(wert):
    if isinstance(wert, bool) or not re.fullmatch(r"[1-9][0-9]{0,17}", str(wert)):
        raise ValueError
    return int(wert)


def struktur_von(roh, kurs):
    try:
        if isinstance(roh, str):
            roh = json.loads(roh)
        if _id(roh["course"]["id"]) != kurs or type(roh["course"]["editmode"]) is not bool:
            raise ValueError
        sections = {_id(s["id"]): s for s in roh["section"]}
        cms = {_id(c["id"]): c for c in roh["cm"]}
        reihenfolge = [_id(n) for n in roh["course"]["sectionlist"]]
        if len(sections) != len(roh["section"]) or len(cms) != len(roh["cm"]) or \
                set(reihenfolge) != set(sections) or len(reihenfolge) != len(sections):
            raise ValueError
        delegates = {}
        zugeordnet = set()
        for sid, section in sections.items():
            if not isinstance(section["title"], str) or not isinstance(section["cmlist"], list):
                raise ValueError
            for n, rawid in enumerate(section["cmlist"], 1):
                cmid = _id(rawid)
                if cmid in zugeordnet or _id(cms[cmid]["sectionid"]) != sid:
                    raise ValueError
                zugeordnet.add(cmid)
                cm = cms[cmid]
                if not isinstance(cm["module"], str) or not re.fullmatch(r"[a-z][a-z0-9_]*", cm["module"]) or not isinstance(cm["name"], str):
                    raise ValueError
                if cm.get("hasdelegatedsection"):
                    child = _id(cm["delegatesectionid"])
                    if child not in sections or child in delegates:
                        raise ValueError
                    delegates[child] = (sid, n)
        if zugeordnet != set(cms):
            raise ValueError
        for sid, section in sections.items():
            parent = section.get("parentsectionid")
            if parent and (sid not in delegates or _id(parent) != delegates[sid][0]):
                raise ValueError
        abschnitte, aktivitaeten, sichtbar = [], [], set()
        besucht, pfad = set(), set()

        def besuche(sid, position, parent=None, sichtbar_eltern=True):
            if sid in pfad or sid in besucht:
                raise ValueError
            pfad.add(sid)
            besucht.add(sid)
            section = sections[sid]
            sichtbar_section = sichtbar_eltern and section.get("visible", True) is True
            if sichtbar_section:
                abschnitte.append(Abschnitt(sid, section["title"], position, parent))
            for n, rawid in enumerate(section["cmlist"], 1):
                cmid = _id(rawid)
                cm = cms[cmid]
                sichtbar_cm = sichtbar_section and cm.get("uservisible", True) is True
                if sichtbar_cm:
                    sichtbar.add(cmid)
                if cm.get("hasdelegatedsection"):
                    besuche(_id(cm["delegatesectionid"]), n, sid, sichtbar_cm)
                elif sichtbar_cm:
                    aktivitaeten.append(Aktivitaet(cmid, cm["name"], cm["module"], sid, n))
            pfad.remove(sid)

        for position, sid in enumerate([i for i in reihenfolge if i not in delegates], 1):
            besuche(sid, position)
        if besucht != set(sections):
            raise ValueError
        return Struktur(kurs, roh["course"]["editmode"], tuple(abschnitte), tuple(aktivitaeten),
                        {i: c["module"] for i, c in cms.items()}, frozenset(sichtbar))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise PandaFehler(Fehler.STRUKTUR_ABWEICHUNG) from None


def pruefe_kursseite(struktur, soup):
    ids = {int(m[1]) for e in soup.select('[id^="module-"]') if (m := re.fullmatch(r"module-([0-9]+)", e["id"]))}
    if ids != struktur.cmids:
        raise PandaFehler(Fehler.STRUKTUR_ABWEICHUNG)
