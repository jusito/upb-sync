"""RFC-5545-Inhaltszeilen und Komponenten, ohne quellabhängige Zeitdeutung."""

import re
from dataclasses import dataclass


class IcsUngueltig(ValueError):
    """Kein vollständig lesbarer Kalender; enthält keine Quelldaten."""


@dataclass(frozen=True)
class Eigenschaft:
    name: str
    parameter: dict[str, str]
    wert: str

    @property
    def text(self):
        return re.sub(r'\\([nN,;\\])', lambda m: '\n' if m[1].lower() == 'n' else m[1], self.wert)


@dataclass(frozen=True)
class Komponente:
    name: str
    eigenschaften: tuple[Eigenschaft, ...]
    komponenten: tuple['Komponente', ...]

    def eins(self, name, *, pflicht=True):
        werte = [x for x in self.eigenschaften if x.name == name]
        if len(werte) > 1 or (pflicht and not werte):
            raise IcsUngueltig('Eigenschaft fehlt oder doppelt')
        return werte[0] if werte else None


def _teile(text, trenner):
    # Parameterwerte dürfen Doppelpunkte und Semikola in Anführungszeichen tragen.
    teile, anfang, zitat = [], 0, False
    for i, zeichen in enumerate(text):
        if zeichen == '"':
            zitat = not zitat
        elif zeichen == trenner and not zitat:
            teile.append(text[anfang:i])
            anfang = i + 1
    if zitat:
        raise IcsUngueltig('Parameterzitat')
    return [*teile, text[anfang:]]


def _kopf_wert(zeile):
    zitat = False
    for i, zeichen in enumerate(zeile):
        if zeichen == '"':
            zitat = not zitat
        elif zeichen == ':' and not zitat:
            return zeile[:i], zeile[i+1:]
    raise IcsUngueltig('Inhaltszeile')


def lese(daten: bytes) -> Komponente:
    try:
        text = daten.decode('utf-8-sig')
        text = re.sub(r'\r?\n[ \t]', '', text)
        stapel, kalender = [], None
        for zeile in text.splitlines():
            if not zeile:
                continue
            kopf, wert = _kopf_wert(zeile)
            teile = _teile(kopf, ';')
            name, parameter = teile[0].upper(), {}
            if not re.fullmatch(r'[A-Z0-9-]+', name):
                raise IcsUngueltig('Eigenschaftsname')
            for teil in teile[1:]:
                key, value = teil.split('=', 1)
                key = key.upper()
                if key in parameter or not re.fullmatch(r'[A-Z0-9-]+', key) or not value:
                    raise IcsUngueltig('Parameter')
                parameter[key] = value.strip('"')
            if name == 'BEGIN':
                if parameter or kalender is not None or not re.fullmatch(r'[A-Z0-9-]+', wert):
                    raise IcsUngueltig('Komponentenbeginn')
                stapel.append((wert, [], []))
            elif name == 'END':
                if parameter or not stapel or stapel[-1][0] != wert:
                    raise IcsUngueltig('Komponentenende')
                art, eigenschaften, kinder = stapel.pop()
                komponente = Komponente(art, tuple(eigenschaften), tuple(kinder))
                if stapel:
                    stapel[-1][2].append(komponente)
                else:
                    kalender = komponente
            else:
                if not stapel or '\\' in re.sub(r'\\[nN,;\\]', '', wert):
                    raise IcsUngueltig('Eigenschaft')
                stapel[-1][1].append(Eigenschaft(name, parameter, wert))
        if stapel or kalender is None or kalender.name != 'VCALENDAR':
            raise IcsUngueltig('Kalenderstruktur')
        return kalender
    except (UnicodeError, TypeError, AttributeError, ValueError) as exc:
        raise IcsUngueltig('ICS ungültig') from exc
