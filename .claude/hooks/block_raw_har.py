#!/usr/bin/env python3
"""PreToolUse hook: block access to raw HAR captures (they contain live secrets).

Allowed: redacted copies under .local/agents/har-redacted/ and the redaction
script itself. Exit code 2 blocks the tool call and shows stderr to the agent.
"""
import json
import re
import sys

REDACTED_DIR = ".local/agents/har-redacted/"
REDACTOR = "scratch/har_redact.py"


def mentions_raw_har(text: str) -> bool:
    for match in re.finditer(r"[^\s'\"]*\.har\b", text):
        if REDACTED_DIR not in match.group(0):
            return True
    return False


def main() -> int:
    event = json.load(sys.stdin)
    tool_input = json.dumps(event.get("tool_input", {}), ensure_ascii=False)
    if event.get("tool_name") == "Bash" and REDACTOR in tool_input:
        return 0
    if mentions_raw_har(tool_input):
        print(
            "Blocked: raw .har files contain live secrets. Redact first with "
            f"python3 -I .local/agents/{REDACTOR} .local/agents/har-redacted.new <files>, "
            f"then use only {REDACTED_DIR} (see AGENTS.md).",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
