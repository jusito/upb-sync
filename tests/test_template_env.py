"""OC7 (plan operator-config §4; D173): template.env shows required and optional variables in one fixed form.

`template_findings` is the rule; the self-tests below feed it altered copies so that the rule itself is tested.
"""

import re

import pytest
import yaml

from helpers.paths import ROOT
from upb_sync_core import env_checks

COMPOSE_FILES = ("compose.yaml", "services/util/compose.yaml", "services/sync/compose.yaml",
                 "services/encode-videos/compose.yaml", "services/calendar-sync/compose.yaml",
                 "services/syncthing/compose.yaml", "services/vpn/compose.yaml")
_EXPRESSION = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:?-)([^}]*))?\}")
_ASSIGNMENT = re.compile(r"([A-Z][A-Z0-9_]*)=(.*)")
_COMMENTED = re.compile(r"# ([A-Z][A-Z0-9_]*)=(.*)")
VALID_BASE = {"IMT_USER": "synthetic-user", "IMT_PASS": "synthetic-pass"}
# VPN3 (plan vpn §12; D432): the one variable that only Compose reads, commented with an empty default.
COMPOSE_ONLY = ("COMPOSE_FILE",)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)


def compose_defaults(compose_texts) -> tuple[dict[str, str], list[str]]:
    """Every `${NAME…}` in `environment`, `user` and `command` of every service, with its default."""
    seen, findings = {}, []
    for text in compose_texts:
        for service, definition in ((yaml.safe_load(text) or {}).get("services") or {}).items():
            for key in ("environment", "user", "command"):
                for value in _strings(definition.get(key)):
                    for name, operator, default in _EXPRESSION.findall(value):
                        if not operator:
                            findings.append(f"{name}: expression without a default in {service}")
                            continue
                        seen.setdefault(name, set()).add(default)
    for name, defaults in sorted(seen.items()):
        if len(defaults) > 1:
            findings.append(f"{name}: two different defaults in Compose")
    return {name: d.pop() for name, d in seen.items() if len(d) == 1}, findings


def required(defaults) -> set[str]:
    """A name is required when its check fails with the Compose default on an otherwise valid environment."""
    base = {**defaults, **VALID_BASE}
    return {name for name, default in defaults.items()
            if name in env_checks.CHECKS and env_checks.CHECKS[name]({**base, name: default}) is not None}


def template_findings(template_text, compose_texts) -> list[str]:
    defaults, findings = compose_defaults(compose_texts)
    ambiguous = {f.split(":")[0] for f in findings}
    lines = template_text.splitlines()
    assigned = [(i, m[1], m[2]) for i, line in enumerate(lines) if (m := _ASSIGNMENT.fullmatch(line))]
    commented = [(i, m[1], m[2]) for i, line in enumerate(lines) if (m := _COMMENTED.fullmatch(line))]
    must = required(defaults)
    for _, name, _ in commented:
        if name in ambiguous:
            defaults.setdefault(name, None)
    for name in sorted(defaults):
        if defaults[name] is None:
            continue
        if name not in env_checks.CHECKS:
            findings.append(f"{name}: no check in env_checks")
        if name in must:
            mine = [value for _, n, value in assigned if n == name]
            if mine not in (['""'], [""]) or any(n == name for _, n, _ in commented):
                findings.append(f"{name}: required, needs exactly one line {name}=\"\" or {name}=")
            continue
        mine = [value for _, n, value in commented if n == name]
        if len(mine) != 1 or any(n == name for _, n, _ in assigned):
            findings.append(f"{name}: optional, needs exactly one line # {name}=<default>")
            continue
        template_default = "" if mine[0] == '""' else mine[0]
        if not template_default == defaults[name] == env_checks.DEFAULTS.get(name):
            findings.append(f"{name}: default differs between template, Compose and env_checks.DEFAULTS")
    for _, name, _ in assigned:
        if name not in must:
            findings.append(f"{name}: assignment of a variable that is not required")
    for name in COMPOSE_ONLY:
        if [value for _, n, value in commented if n == name] != [""] or any(n == name for _, n, _ in assigned):
            findings.append(f"{name}: read by Compose, needs exactly one line # {name}=")
    for _, name, _ in commented:
        if name not in defaults and name not in COMPOSE_ONLY:
            findings.append(f"{name}: Compose does not use this variable")
    assignment_lines = {i for i, _, _ in (*assigned, *commented)}
    for i in sorted(assignment_lines):  # the first assignment of a group needs a comment line directly above
        if i - 1 not in assignment_lines and (i == 0 or not lines[i - 1].startswith("#")):
            findings.append(f"line {i + 1}: assignment without an explanation above")
    return findings


def _real():
    return (ROOT / "template.env").read_text(encoding="utf-8"), [(ROOT / rel).read_text() for rel in COMPOSE_FILES]


def test_real_template_follows_the_rule_oc7():
    template, compose = _real()
    assert template_findings(template, compose) == []
    assert "# SYNC_SCHEDULE=0 3 * * *\n" in template  # SCH4 (plan scheduler §3.2): daily 03:00
    assert "# SYNC_FACULTIES=non-kw\n" in template  # CT14 (plan calendar-tweaks §5.2)
    assert "\n# Optional: Fakultät für die Fristen-Regeln: non-kw (alle außer KW), kw (Fakultät KW) oder beide" in template
    assert required(compose_defaults(compose)[0]) == {"IMT_USER", "IMT_PASS"}


def test_device_sync_line_ds3():
    """DS3 (plan device-sync §12; D173, D394, D426): the device list once, commented, empty, explained; no profile."""
    template, _ = _real()
    lines = template.splitlines()
    assert lines.count("# SYNCTHING_DEVICES=") == 1
    assert lines[lines.index("# SYNCTHING_DEVICES=") - 1].startswith("# ")
    assert "COMPOSE_PROFILES" not in template and "device-sync" not in template
    assert "docker compose exec syncthing cat /run/syncthing/gui-password" in template
    assert env_checks.DEFAULTS["SYNCTHING_DEVICES"] == ""


def test_vpn_lines_vpn3():
    """VPN3 (plan vpn §12; D173, D432, D434): Compose switch and both VPN values once, commented, empty, explained."""
    template, _ = _real()
    lines = template.splitlines()
    for line in ("# COMPOSE_FILE=", "# VPN_CERTIFICATE=", '# VPN_CERTIFICATE_PASSWORD=""'):
        assert lines.count(line) == 1, line
        assert lines[lines.index(line) - 1].startswith("# "), line
    assert "# compose.yaml:services/vpn/compose.yaml" in template
    assert "compose.yaml:compose.override.yaml:services/vpn/compose.yaml" in template
    assert "base64 -w0" in template
    assert "base64 -i" in template and "PEM" in template and "Doublequotes" in template  # D511
    assert env_checks.DEFAULTS["VPN_CERTIFICATE"] == env_checks.DEFAULTS["VPN_CERTIFICATE_PASSWORD"] == ""


def _block_above(lines, line):
    """The comment lines directly above `line`, up to the previous line that is no comment."""
    end = start = lines.index(line)
    while start > 0 and lines[start - 1].startswith("#"):
        start -= 1
    return lines[start:end]


def test_compose_file_section_field_fixes_6():
    """Plan field-fixes-6 §4 (D575): one section „Optional: zusätzliche Compose-Dateien“ holds the only
    `# COMPOSE_FILE=` and directly above it the hints: both templates of docs/examples/, the COMPOSE_FILE values with
    services/vpn/compose.yaml in the order of the head comments, Compose loads compose.override.yaml itself only while
    COMPOSE_FILE is empty. The VPN section only refers to it, SYNC_UID/SYNC_GID keep no hint; no hint twice; every
    line at most 120 characters."""
    template, _ = _real()
    lines = template.splitlines()
    block = _block_above(lines, "# COMPOSE_FILE=")
    assert block[0].startswith("# Optional: zusätzliche Compose-Dateien")
    text = " ".join(line.removeprefix("# ") for line in block)
    vpn_head = (ROOT / "services/vpn/compose.yaml").read_text(encoding="utf-8")
    vpn_logs_head = (ROOT / "docs/examples/compose.vpn.override.yaml").read_text(encoding="utf-8")
    direct = "compose.yaml:docs/examples/compose.override.yaml:services/vpn/compose.yaml:docs/examples/compose.vpn.override.yaml"
    copies = "compose.yaml:compose.override.yaml:services/vpn/compose.yaml:compose.vpn.override.yaml"
    values = [re.search(r"COMPOSE_FILE=(compose\.yaml:services/vpn/compose\.yaml)", vpn_head)[1], direct, copies]
    assert f"# COMPOSE_FILE={direct}" in vpn_logs_head and f"# COMPOSE_FILE={copies}" in vpn_logs_head
    assert [block.index(f"# {c}") for c in values] == sorted(block.index(f"# {c}") for c in values)
    assert template.count("services/vpn/compose.yaml") == len(values)  # only in this section
    for name in ("compose.override.yaml", "compose.vpn.override.yaml"):
        assert f"docs/examples/{name}" in text, name
    # host-folders (D580-D582): location and creation on the first start
    assert "./.local/export/{data,logs,state}" in text and "erste Start legt" in text and "SYNC_UID:SYNC_GID" in text
    assert "lädt Compose compose.override.yaml nicht mehr selbst" in text
    vpn = " ".join(line.removeprefix("# ") for line in _block_above(lines, "# VPN_CERTIFICATE="))
    assert "COMPOSE_FILE" in vpn and "zusätzliche Compose-Dateien" in vpn and "compose.yaml" not in vpn
    ids = _block_above(lines, "# SYNC_UID=1000") + lines[lines.index("# SYNC_GID=1000"):][:2]
    assert "compose" not in " ".join(ids)
    assert max(len(line) for line in lines) <= 120


def test_no_gui_password_in_the_template_ds2():
    """DS2 (plan device-sync §5.2; D400): the template names no GUI password variable."""
    template, compose = _real()
    assert "SYNCTHING_GUI_PASSWORD" not in template
    assert not any("SYNCTHING_GUI_PASSWORD" in text for text in compose)


def _one(template, compose):
    findings = template_findings(template, compose)
    assert len(findings) == 1, findings
    return findings[0]


@pytest.mark.parametrize("change, expected", [
    (lambda t: t.replace("# SYNC_SEMESTERS=1\n", ""), "SYNC_SEMESTERS: optional"),
    (lambda t: t + "# Erklärung\n# SYNC_ORPHAN=1\n", "SYNC_ORPHAN: Compose does not use"),
    (lambda t: t.replace("# VIDEO_THREADS=auto", "VIDEO_THREADS=auto"), None),
    (lambda t: t.replace('IMT_PASS=""', '# IMT_PASS=""'), "IMT_PASS: required"),
    (lambda t: t.replace("# SYNC_UID=1000", "# SYNC_UID=1001"), "SYNC_UID: default differs"),
    (lambda t: t.replace("# VIDEO_PRESET=veryslow", "# VIDEO_PRESET=medium"), "VIDEO_PRESET: default differs"),
    (lambda t: t + "\n# SYNC_EXTRA_COURSES=\n", None),
    (lambda t: t.replace("# SYNC_SEMESTERS=1\n", "# SYNC_SEMESTERS=1\n\n# SYNC_SEMESTERS=1\n"), None),
    (lambda t: t + "# Erklärung\n# COMPOSE_FILE=\n", "COMPOSE_FILE: read by Compose"),  # VPN3: twice
    (lambda t: t.replace("# COMPOSE_FILE=\n", ""), "COMPOSE_FILE: read by Compose"),  # VPN3
    (lambda t: t.replace("# COMPOSE_FILE=\n", "# COMPOSE_FILE=compose.yaml\n"), "COMPOSE_FILE: read by Compose"),
    (lambda t: t.replace("# COMPOSE_FILE=\n", "COMPOSE_FILE=\n"), "COMPOSE_FILE: read by Compose"),  # VPN3
    (lambda t: t + "# Erklärung\n# COMPOSE_PROJECT_NAME=\n", "COMPOSE_PROJECT_NAME: Compose does not use"),  # VPN3
    (lambda t: t.replace("# VPN_CERTIFICATE=\n", ""), "VPN_CERTIFICATE: optional"),  # VPN3
    (lambda t: t.replace('# VPN_CERTIFICATE_PASSWORD=""\n', ""), "VPN_CERTIFICATE_PASSWORD: optional"),  # VPN3
    (lambda t: t + "# Erklärung\n# COMPOSE_PROFILES=\n", "COMPOSE_PROFILES: Compose does not use"),  # DS3, D426
    (lambda t: t.replace("# SYNCTHING_DEVICES=\n", ""), "SYNCTHING_DEVICES: optional"),
])
def test_template_changes_are_found_oc7(change, expected):
    template, compose = _real()
    findings = template_findings(change(template), compose)
    assert findings, change
    if expected:
        assert any(f.startswith(expected) for f in findings), findings
    if expected and "default" in expected:
        assert len(findings) == 1, findings


def test_optional_set_in_the_template_is_found_oc7():
    template, compose = _real()
    findings = template_findings(template.replace("# VIDEO_THREADS=auto", "VIDEO_THREADS=auto"), compose)
    assert "VIDEO_THREADS: optional, needs exactly one line # VIDEO_THREADS=<default>" in findings
    assert "VIDEO_THREADS: assignment of a variable that is not required" in findings


def test_assignment_without_explanation_oc7():
    template, compose = _real()
    lines = template.splitlines()
    first = lines.index('IMT_USER=""')
    while lines[first - 1].startswith("#"):
        del lines[first - 1]
        first -= 1
    findings = template_findings("\n".join(lines) + "\n", compose)
    assert findings == [f"line {first + 1}: assignment without an explanation above"]


@pytest.mark.parametrize("files, compose_change, expected", [
    ((3,), lambda c: c.replace('${VIDEO_THREADS:-auto}', '${VIDEO_THREADS:-1}'), "VIDEO_THREADS: two different defaults"),
    ((1, 3), lambda c: c.replace('${VIDEO_THREADS:-auto}', '${VIDEO_THREADS:-1}'), "VIDEO_THREADS: default differs"),
    ((1, 2, 3, 4, 5, 6), lambda c: c.replace('${SYNC_UID:-1000}', '${SYNC_UID:-1001}'), "SYNC_UID: default differs"),
    ((3,), lambda c: c.replace('${VIDEO_PRESET:-veryslow}', '${VIDEO_PRESET}'), "VIDEO_PRESET: expression without"),
])
def test_compose_changes_are_found_oc7(files, compose_change, expected):
    """OC-R2: a different but valid default in Compose is one finding, also when the template stays."""
    template, compose = _real()
    changed = [compose_change(text) if i in files else text for i, text in enumerate(compose)]
    assert _one(template, changed).startswith(expected)


def test_variable_only_in_user_or_command_is_found_oc7():
    template, compose = _real()
    for key, value in (("user", '"${SYNC_ONLY_USER:-5}:5"'), ("command", '[--x, "${SYNC_ONLY_USER:-5}"]')):
        extra = f"services:\n  probe:\n    image: probe\n    {key}: {value}\n"
        findings = template_findings(template, [*compose, extra])
        assert "SYNC_ONLY_USER: no check in env_checks" in findings
        assert "SYNC_ONLY_USER: optional, needs exactly one line # SYNC_ONLY_USER=<default>" in findings


def test_defaults_table_must_match_compose_oc7(monkeypatch):
    template, compose = _real()
    monkeypatch.setitem(env_checks.DEFAULTS, "SYNC_SEMESTERS", "2")
    assert _one(template, compose) == "SYNC_SEMESTERS: default differs between template, Compose and env_checks.DEFAULTS"
