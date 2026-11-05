"""RFC 5545 content lines and components, without source-specific time interpretation."""

import re
from dataclasses import dataclass


class IcsInvalid(ValueError):
    """Not a completely readable calendar; contains no source data."""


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
            raise IcsInvalid('property missing or duplicate')
        return values[0] if values else None


def _parts(text, separator):
    # Parameter values may carry colons and semicolons inside quotes.
    parts, range_start, quote = [], 0, False
    for i, chars in enumerate(text):
        if chars == '"':
            quote = not quote
        elif chars == separator and not quote:
            parts.append(text[range_start:i])
            range_start = i + 1
    if quote:
        raise IcsInvalid('parameter quote')
    return [*parts, text[range_start:]]


def _head_value(line):
    quote = False
    for i, chars in enumerate(line):
        if chars == '"':
            quote = not quote
        elif chars == ':' and not quote:
            return line[:i], line[i+1:]
    raise IcsInvalid('content line')


def read(payload: bytes) -> Component:
    try:
        text = payload.decode('utf-8-sig')
        text = re.sub(r'\r?\n[ \t]', '', text)
        stack, calendar = [], None
        for line in text.splitlines():
            if not line:
                continue
            head, val = _head_value(line)
            parts = _parts(head, ';')
            name, parameter = parts[0].upper(), {}
            if not re.fullmatch(r'[A-Z0-9-]+', name):
                raise IcsInvalid('property name')
            for part in parts[1:]:
                key, value = part.split('=', 1)
                key = key.upper()
                if key in parameter or not re.fullmatch(r'[A-Z0-9-]+', key) or not value:
                    raise IcsInvalid('Parameter')
                parameter[key] = value.strip('"')
            if name == 'BEGIN':
                if parameter or calendar is not None or not re.fullmatch(r'[A-Z0-9-]+', val):
                    raise IcsInvalid('component begin')
                stack.append((val, [], []))
            elif name == 'END':
                if parameter or not stack or stack[-1][0] != val:
                    raise IcsInvalid('component end')
                kind, properties, children = stack.pop()
                component = Component(kind, tuple(properties), tuple(children))
                if stack:
                    stack[-1][2].append(component)
                else:
                    calendar = component
            else:
                if not stack or '\\' in re.sub(r'\\[nN,;\\]', '', val):
                    raise IcsInvalid('property')
                stack[-1][1].append(Property(name, parameter, val))
        if stack or calendar is None or calendar.name != 'VCALENDAR':
            raise IcsInvalid('calendar structure')
        return calendar
    except (UnicodeError, TypeError, AttributeError, ValueError) as exc:
        raise IcsInvalid('ICS invalid') from exc
