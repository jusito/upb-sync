"""Europe/Berlin, ohne ergänzte Uhrzeiten oder implizite Zeitzonen."""

from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo('Europe/Berlin')


def aus_utc(dt):
    from panda_sync.termine.modell import Zeitpunkt
    if not isinstance(dt, datetime) or dt.utcoffset() is None or dt.utcoffset().total_seconds() != 0:
        raise ValueError('UTC erwartet')
    return Zeitpunkt(dt.astimezone(BERLIN))


def aus_unix(sekunden):
    if type(sekunden) not in (int, float):
        raise ValueError('Unix-Zeit')
    return aus_utc(datetime.fromtimestamp(sekunden, UTC))


def aus_ortszeit(naiv, rohtext):
    from panda_sync.termine.modell import Zeitpunkt, Unbekannt
    if not isinstance(naiv, datetime) or naiv.tzinfo is not None:
        raise ValueError('Naive Ortszeit erwartet')
    kandidaten = [naiv.replace(tzinfo=BERLIN, fold=f) for f in (0, 1)]
    gueltig = [dt for dt in kandidaten if dt.astimezone(UTC).astimezone(BERLIN).replace(tzinfo=None) == naiv]
    if not gueltig:
        return Unbekannt(rohtext)
    frueh = min(gueltig, key=lambda dt: dt.astimezone(UTC))
    return Zeitpunkt(frueh, mehrdeutig=len({dt.utcoffset() for dt in gueltig}) > 1, rohtext=rohtext)


def ganztags(start, ende_inkl):
    from panda_sync.termine.modell import Datum
    return Datum(start, ende_inkl)


def unbekannt(rohtext):
    from panda_sync.termine.modell import Unbekannt
    return Unbekannt(rohtext)


def sortierschluessel(termin):
    from panda_sync.termine.modell import Datum, Unbekannt
    zeit = termin.zeit
    if isinstance(zeit, Unbekannt):
        return (1, datetime.max.replace(tzinfo=UTC), termin.id)
    start = datetime.combine(zeit.start, time(), BERLIN) if isinstance(zeit, Datum) else zeit.start
    return (0, start.astimezone(UTC), termin.id)
