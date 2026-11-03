"""RFC-5545-Inhaltszeilen und Komponenten, ohne quellabhängige Zeitdeutung."""

import re
from dataclasses import dataclass


class IcsInvalid(ValueError):
    """Kein vollständig lesbarer Kalender; enthält keine Quelldaten."""


@dataclass(frozen=True)
class Property:
    name: str
    parameter: dict[str, str]
    val: str

    @property
    def text(self):
        return re.sub(r'\\([nN,;\\])', lambda m: '\n' if m[1].lower() == 'n' else m[1], self.val)


@dataclass(frozen=True)
class Component:
    name: str
    properties: tuple[Property, ...]
    components: tuple['Komponente', ...]

    def one(self, name, *, required=True):
        values = [x for x in self.properties if x.name == name]
        if len(values) > 1 or (required and not values):
            raise IcsInvalid('Eigenschaft fehlt oder doppelt')
        return values[0] if values else None


def _parts(text, separator):
    # Parameterwerte dürfen Doppelpunkte und Semikola in Anführungszeichen tragen.
    teile, range_start, quote = [], 0, False
    for i, chars in enumerate(text):
        if chars == '"':
            quote = not quote
        elif chars == separator and not quote:
            teile.append(text[range_start:i])
            range_start = i + 1
    if quote:
        raise IcsInvalid('Parameterzitat')
    return [*teile, text[range_start:]]


def _head_value(line):
    quote = False
    for i, chars in enumerate(line):
        if chars == '"':
            quote = not quote
        elif chars == ':' and not quote:
            return line[:i], line[i+1:]
    raise IcsInvalid('Inhaltszeile')


def read(payload: bytes) -> Component:
    try:
        text = payload.decode('utf-8-sig')
        text = re.sub(r'\r?\n[ \t]', '', text)
        stack, calendar = [], None
        for line in text.splitlines():
            if not line:
                continue
            head, val = _head_value(line)
            teile = _parts(head, ';')
            name, parameter = teile[0].upper(), {}
            if not re.fullmatch(r'[A-Z0-9-]+', name):
                raise IcsInvalid('Eigenschaftsname')
            for part in teile[1:]:
                key, value = part.split('=', 1)
                key = key.upper()
                if key in parameter or not re.fullmatch(r'[A-Z0-9-]+', key) or not value:
                    raise IcsInvalid('Parameter')
                parameter[key] = value.strip('"')
            if name == 'BEGIN':
                if parameter or calendar is not None or not re.fullmatch(r'[A-Z0-9-]+', val):
                    raise IcsInvalid('Komponentenbeginn')
                stack.append((val, [], []))
            elif name == 'END':
                if parameter or not stack or stack[-1][0] != val:
                    raise IcsInvalid('Komponentenende')
                kind, properties, children = stack.pop()
                component = Component(kind, tuple(properties), tuple(children))
                if stack:
                    stack[-1][2].append(component)
                else:
                    calendar = component
            else:
                if not stack or '\\' in re.sub(r'\\[nN,;\\]', '', val):
                    raise IcsInvalid('Eigenschaft')
                stack[-1][1].append(Property(name, parameter, val))
        if stack or calendar is None or calendar.name != 'VCALENDAR':
            raise IcsInvalid('Kalenderstruktur')
        return calendar
    except (UnicodeError, TypeError, AttributeError, ValueError) as exc:
        raise IcsInvalid('ICS ungültig') from exc
