"""The lines of the console files of a service without their timestamps (plan operator-config OC14)."""

import re

STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}Z ")


def console_lines(root, service) -> list[str]:
    lines = []
    for path in sorted((root / "logs" / service).glob("console-*.log")):
        for line in path.read_text(encoding="utf-8").splitlines():
            assert STAMP.match(line), line
            lines.append(line[STAMP.match(line).end():])
    return lines
