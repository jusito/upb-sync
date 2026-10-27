"""Dateiweiser, rein funktionaler Abgleich mit ausschließlich freigegebener Abdeckung."""

from dataclasses import dataclass

from panda_sync.termine.abdeckung import deckt
from panda_sync.termine.modell import Termin
from panda_sync.termine.zeit import sortierschluessel


@dataclass(frozen=True)
class Ergebnis:
    termine: tuple[Termin, ...]
    neu_ids: frozenset[str]
    geaendert_ids: frozenset[str]
    geloescht_ids: frozenset[str]
    behalten_ids: frozenset[str]


def fuehre_zusammen(bestand, neu, abdeckung, abgeloest=frozenset()):
    alt = {t.id:t for t in bestand}
    geliefert = {}
    for termin in neu:
        if termin.id in geliefert:
            raise ValueError('Doppelte ID')
        geliefert[termin.id] = termin
    geloescht, behalten = set(), set()
    result = dict(geliefert)
    for id, termin in alt.items():
        if id in geliefert:
            continue
        if id in abgeloest or all(h in abdeckung and deckt(abdeckung[h],termin) for h in termin.herkunft):
            geloescht.add(id)
        else:
            result[id] = termin
            behalten.add(id)
    return Ergebnis(tuple(sorted(result.values(),key=sortierschluessel)),
                    frozenset(geliefert.keys()-alt.keys()),
                    frozenset(id for id in geliefert.keys() & alt.keys() if geliefert[id] != alt[id]),
                    frozenset(geloescht),frozenset(behalten))
