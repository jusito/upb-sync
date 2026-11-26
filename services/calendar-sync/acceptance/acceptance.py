#!/usr/bin/env python3
"""Throwaway Docker acceptance of plan calendar-sync (step 1 gate §3a and the Radicale acceptance §16, extended by
plan calendar-confirmation §10: task list, markers, tombstones, ticks of the user; and by plan calendar-tweaks §8:
busy and free, phases, lecture-period markers, registration tasks, reminders, SYNC_FACULTIES).

Usage (from any directory, never inside the operator's checkout as working directory of Compose):

    python3 -I services/calendar-sync/acceptance/acceptance.py env-gate  [--repo .] [--commit HEAD]
    python3 -I services/calendar-sync/acceptance/acceptance.py radicale  [--repo .] [--commit HEAD] [--before REV]

`--before` names the build before calendar-tweaks (default `pkg/calendar-tweaks/start`); the Radicale mode fills
the calendar with it first (T2).

Each run clones the commit with `git clone --no-hardlinks` into a fresh /tmp directory, uses its own Compose
project name, throwaway image tags and volumes, and removes all of them at the end (also on failure). Inputs are
synthetic and generated at runtime; the operator's .env, override and volumes are never read. The sync runs with
`network_mode: none`. Output names only "equal"/"different", exit codes and counts, never a value.
"""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# Raw synthetic values, one special character per case (plan §3a gate item 1). The expected bytes are the raw
# value: the former loader load_operator_env decoded `encode(raw)` to exactly `raw` for each case (oracle, checked
# on fde5702 before its removal; see the Abschluss of docs/plans/calendar-sync.md).
CASES = {
    "dollar": "syn$th", "double-quote": 'syn"th', "backslash": "syn\\th", "hash": "syn #th",
    "single-quote": "syn'th", "space": "syn th", "equals": "syn=th", "umlaut": "synüth",
    "all": 'a$b"c\\d #e\'f g=hü$$\\\\""',
}
PROBE = (
    "import hashlib, os, sys\n"
    "same = hashlib.sha256(os.environ[sys.argv[1]].encode()).hexdigest() == sys.argv[2]\n"
    "root = [l.split()[3].split(',')[0] for l in open('/proc/self/mounts') if l.split()[1] == '/']\n"
    "print('equal' if same else 'different', 'read_only' if root == ['ro'] else 'writable')\n"
)


def encode(raw: str) -> str:
    """The .env grammar of template.env: double quotes, `\\\\`, `\\"` and `$$`."""
    return '"' + raw.replace("\\", "\\\\").replace('"', '\\"').replace("$", "$$") + '"'


def throwaway_tag(project: str, service: str) -> str:
    return f"{project}-{service}:throwaway"


def throwaway_overrides(model: dict, project: str) -> dict:
    """A throwaway image tag for every service that has `build:` (code review round 1, F1): `build`, `up` and
    `down --rmi all` then never touch a production tag such as `upb-sync-calendar-sync:local`, also not for a
    service added later."""
    return {s: {"image": throwaway_tag(project, s)} for s, d in model.get("services", {}).items() if "build" in d}


def check_throwaway(before: dict, after: dict, project: str) -> None:
    """Stops the harness (SystemExit) if a built service would still use a production tag."""
    production = {d["image"] for d in before.get("services", {}).values() if "image" in d}
    for service, definition in after.get("services", {}).items():
        image = definition.get("image", "")
        if "build" in definition and (image in production or not image.startswith(project + "-")):
            raise SystemExit(f"service {service} would use a production image tag; nothing was built")


class Project:
    def __init__(self, repo: Path, commit: str):
        self.id = secrets.token_hex(4)
        self.name = f"upbcsaccept{self.id}"
        self.dir = Path(tempfile.mkdtemp(prefix=f"upb-cs-accept-{self.id}-"))
        try:
            self.clone = self.dir / "repo"
            sha = subprocess.run(["git", "-C", str(repo), "rev-parse", commit], check=True, capture_output=True,
                                 text=True).stdout.strip()
            subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(repo), str(self.clone)], check=True)
            subprocess.run(["git", "-C", str(self.clone), "checkout", "-q", "--detach", sha], check=True)
            self.commit = sha
            self.override = self.dir / "acceptance.override.yaml"
            self.env = self.dir / "acceptance.env"
            self.write_env(base_env())
            self.override.write_text(json.dumps({"services": {}}), encoding="utf-8")
            before = json.loads(self.compose("config", "--format", "json", check=True).stdout)
            self.base = throwaway_overrides(before, self.name)
            self.override.write_text(json.dumps({"services": self.base}), encoding="utf-8")
            check_throwaway(before, json.loads(self.compose("config", "--format", "json", check=True).stdout), self.name)
        except BaseException:
            shutil.rmtree(self.dir, ignore_errors=True)  # nothing was built or started yet
            raise

    def image(self, service: str) -> str:
        return throwaway_tag(self.name, service)

    def compose(self, *args, check=False, capture=True, timeout=1800, input_text=None):
        command = ["docker", "compose", "-p", self.name, "--project-directory", str(self.clone),
                   "-f", str(self.clone / "compose.yaml"), "-f", str(self.override), "--env-file", str(self.env), *args]
        return subprocess.run(command, check=check, capture_output=capture, text=True, timeout=timeout,
                              input=input_text, stdin=None if input_text is not None else subprocess.DEVNULL)

    def write_env(self, lines: list[str]):
        self.env.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def cleanup(self):
        self.compose("down", "-v", "--remove-orphans", "--rmi", "all", "--timeout", "5")
        label = f"label=com.docker.compose.project={self.name}"
        for kind in ("container", "network", "volume"):  # whatever `down` left of this project only
            listed = subprocess.run(["docker", kind, "ls", "-q", *(["-a"] if kind == "container" else []),
                                     "--filter", label], capture_output=True, text=True).stdout.split()
            if listed:
                subprocess.run(["docker", kind, "rm", "-f", *listed],
                               capture_output=True)
        shutil.rmtree(self.dir, ignore_errors=True)


def base_env(**overrides) -> list[str]:
    values = {"IMT_USER": encode("synthetic-user-" + secrets.token_hex(3)),
              "IMT_PASS": encode("synthetic-pass-" + secrets.token_hex(6)),
              "SYNC_SOURCE": "uni-web",
              "VIDEO_PRESET": "veryslow", "VIDEO_THREADS": "auto", "SYNC_UID": "1000", "SYNC_GID": "1000"}
    values.update(overrides)
    return [f"{k}={v}" for k, v in values.items() if v is not None]


def report(label: str, ok: bool, detail: str = "") -> bool:
    print(f"{'PASS' if ok else 'FAIL'} {label}" + (f" ({detail})" if detail else ""), flush=True)
    return ok


def env_gate(repo: Path, commit: str) -> int:
    """Plan calendar-sync §3a, Docker acceptance items 1–7."""
    p = None
    try:
        p = Project(repo, commit)
        override = json.loads(json.dumps(p.base))
        override["sync"]["network_mode"] = "none"  # no request can leave the sync container
        p.override.write_text(json.dumps({"services": override}), encoding="utf-8")
        print(f"project {p.name}, commit {p.commit}, directory {p.dir}", flush=True)
        results = []
        p.write_env(base_env())
        build = p.compose("build", capture=False)
        results.append(report("build", build.returncode == 0, f"exit {build.returncode}"))
        if build.returncode:
            return 1
        # Items 1–4: byte-exact transfer per special character, in the sync and in a service receiving DAV_PASSWORD
        for case, raw in CASES.items():
            raw = raw + "-" + secrets.token_hex(3)
            expected = hashlib.sha256(raw.encode()).hexdigest()
            p.write_env(base_env(IMT_PASS=encode(raw), DAV_SERVER="https://dav.upb-sync.test/", DAV_USER="upb-sync",
                                 DAV_PASSWORD=encode(raw)))
            for service, variable in (("sync", "IMT_PASS"), ("validate-env", "DAV_PASSWORD")):
                run = p.compose("run", "--rm", "--no-deps", "--entrypoint", "python", service, "-c", PROBE,
                                variable, expected)
                lines = run.stdout.strip().splitlines()  # a rebuild check may print build lines before
                words = lines[-1].split() if lines else []
                results.append(report(f"item 3 {case} {service} {variable}", run.returncode == 0 and
                                      words[:1] == ["equal"], " ".join(words[:1]) + f", exit {run.returncode}"))
                results.append(report(f"item 4 {case} {service} read_only", words[1:2] == ["read_only"],
                                      " ".join(words[1:2])))
        # Item 6: no service with env_file, a mount of the .env or secrets (structured, values never printed)
        p.write_env(base_env())
        config = p.compose("config", "--format", "json")
        model = json.loads(config.stdout) if config.returncode == 0 else {}
        bad = [name for name, s in model.get("services", {}).items()
               if "env_file" in s or "secrets" in s
               or any(".env" in str(v.get("source", "")) for v in s.get("volumes", []))]
        results.append(report("item 6 no env_file, .env mount or secrets",
                              config.returncode == 0 and not bad and not model.get("secrets"),
                              f"{len(bad)} services with findings"))
        # Item 5: .env without any DAV_* line
        quiet = p.compose("config", "--quiet")
        results.append(report("item 5 config --quiet without DAV_*", quiet.returncode == 0, f"exit {quiet.returncode}"))
        up = p.compose("up", "-d")
        results.append(report("item 5 up -d without DAV_*", up.returncode == 0, f"exit {up.returncode}"))
        time.sleep(5)
        logs = p.compose("logs", "--no-log-prefix", "validate-env").stdout
        results.append(report("item 5 validate-env reports the calendar disabled",
                              "[validate-env] OK DAV_*: calendar disabled" in logs))
        states = container_states(p)
        results.append(report("item 5 validate-env exit 0", states.get("validate-env") == ("exited", 0),
                              str(states.get("validate-env"))))
        results.append(report("item 5 sync started", states.get("sync", ("", None))[0] in ("running", "exited"),
                              str(states.get("sync"))))
        results.append(report("item 5 encode-videos running", states.get("encode-videos", ("",))[0] == "running",
                              str(states.get("encode-videos"))))
        p.compose("down", "-v", "--timeout", "5")
        # Item 7: invalid values stop the project in validate-env; no dependent service starts; no value in output
        host, password = "dav-" + secrets.token_hex(4), "synthetic-dav-" + secrets.token_hex(4)
        for label, overrides, variable, values in (
                ("empty IMT_PASS", {"IMT_PASS": '""'}, "IMT_PASS", []),
                ("DAV_SERVER with http", {"DAV_SERVER": f"http://{host}.upb-sync.test/", "DAV_USER": "upb-sync",
                                          "DAV_PASSWORD": encode(password)}, "DAV_SERVER", [host, password])):
            p.write_env(base_env(**overrides))
            up = p.compose("up", "-d")
            time.sleep(3)
            logs = p.compose("logs", "--no-log-prefix", "validate-env").stdout
            states = container_states(p)
            hits = sum((up.stdout + up.stderr + logs).count(v) for v in values)
            results.append(report(f"item 7 {label}: up fails", up.returncode != 0, f"exit {up.returncode}"))
            results.append(report(f"item 7 {label}: validate-env exit 4", states.get("validate-env") == ("exited", 4),
                                  str(states.get("validate-env"))))
            results.append(report(f"item 7 {label}: line names {variable}",
                                  f"[validate-env] ERROR {variable}:" in logs))
            started = [s for s, (state, _) in states.items() if s != "validate-env" and state != "created"]
            results.append(report(f"item 7 {label}: no dependent service started", not started,
                                  f"{len(started)} started"))
            results.append(report(f"item 7 {label}: value not in output", hits == 0, f"{hits} hits"))
            p.compose("down", "-v", "--timeout", "5")
        results += faculties_gate(p)
        failed = results.count(False)
        print(f"env-gate: {len(results) - failed} passed, {failed} failed", flush=True)
        return 0 if failed == 0 else 1
    finally:
        if p is not None:
            p.cleanup()


def faculties_gate(p: Project) -> list[bool]:
    """Plan calendar-tweaks §8 T5: validate-env checks SYNC_FACULTIES without printing it; only sync and validate-env
    receive it."""
    results = []
    p.write_env(base_env())
    p.compose("up", "-d", "initialize-storage")  # logs/ for the console file of validate-env
    scan = "import os, sys\nprint(sum(open(os.path.join(d, n), 'rb').read().count(sys.argv[1].encode()) " \
           "for d, _, ns in os.walk('/srv/upb-sync/logs') for n in ns))\n"
    for value, ok in (("wiwi", False), ("kw,non-kw", True)):
        p.write_env(base_env(SYNC_FACULTIES=value))
        run = p.compose("run", "--rm", "--no-deps", "validate-env")
        output = run.stdout + run.stderr
        if ok:
            results.append(report(f"T5 SYNC_FACULTIES {value}: validate-env exit 0", run.returncode == 0,
                                  f"exit {run.returncode}"))
            continue
        logged = p.compose("run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "validate-env", "-c", scan, value)
        hits = output.count(value) + int((logged.stdout.strip().splitlines() or ["-1"])[-1])
        results.append(report("T5 invalid SYNC_FACULTIES: validate-env exit not 0", run.returncode != 0,
                              f"exit {run.returncode}"))
        results.append(report("T5 invalid SYNC_FACULTIES: line names SYNC_FACULTIES",
                              "[validate-env] ERROR SYNC_FACULTIES:" in output))
        results.append(report("T5 invalid SYNC_FACULTIES: value neither in output nor in logs/", hits == 0,
                              f"{hits} hits"))
    config = p.compose("config", "--format", "json")
    model = json.loads(config.stdout) if config.returncode == 0 else {}
    receivers = sorted(s for s, d in model.get("services", {}).items() if "SYNC_FACULTIES" in (d.get("environment") or {}))
    results.append(report("T5 SYNC_FACULTIES only in sync and validate-env", receivers == ["sync", "validate-env"]))
    p.compose("down", "-v", "--timeout", "5")
    return results


def container_states(p: Project) -> dict:
    ps = p.compose("ps", "-a", "--format", "json")
    states = {}
    for line in ps.stdout.splitlines():
        if line.strip():
            c = json.loads(line)
            states[c["Service"]] = (c["State"], c.get("ExitCode"))
    return states


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("env-gate", "radicale"))
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--before", default="pkg/calendar-tweaks/start")
    a = parser.parse_args()
    if a.command == "env-gate":
        return env_gate(a.repo.resolve(), a.commit)
    return radicale(a.repo.resolve(), a.commit, a.before)



# Radicale acceptance (plan calendar-sync §16): a throwaway Radicale with HTTPS only, a CA trusted only by the
# acceptance image of calendar-sync, on an internal network that only these two containers share.

RADICALE_VERSION = "3.9.0"
DAV_ALIAS = "dav.upb-sync.test"
SEED = (
    "import json, os, sys\n"
    "payload = json.load(sys.stdin)\n"
    "for rel, content in payload.items():\n"
    "    path = os.path.join('/srv/upb-sync/state', rel)\n"
    "    if content is None:\n"  # null removes the file (plan calendar-confirmation §10)
    "        if os.path.exists(path):\n"
    "            os.remove(path)\n"
    "        continue\n"
    "    os.makedirs(os.path.dirname(path), exist_ok=True)\n"
    "    with open(path, 'w', encoding='utf-8') as f:\n"
    "        json.dump(content, f)\n"
)
DUMP = (  # every resource of a collection inside the Radicale container: name → text
    "import json, os, sys\n"
    "base = sys.argv[1]\n"
    "out = {}\n"
    "if os.path.isdir(base):\n"
    "    for n in sorted(os.listdir(base)):\n"
    "        if n.endswith('.ics'):\n"
    "            out[n] = open(os.path.join(base, n), encoding='utf-8').read()\n"
    "print(json.dumps(out))\n"
)
READER = (
    "import json, os\n"
    "keep = ('level', 'step', 'rule', 'method', 'host', 'status', 'error', 'comparison', 'metric', 'value', 'count')\n"
    "out = {}\n"
    "for name in sorted(os.listdir('/srv/upb-sync/logs')):\n"
    "    if not os.path.isfile('/srv/upb-sync/logs/' + name):\n"  # the console folder logs/calendar-sync/
    "        continue\n"
    "    lines = [json.loads(z) for z in open('/srv/upb-sync/logs/' + name, encoding='utf-8')]\n"
    "    out[name] = [{k: z[k] for k in keep if k in z} for z in lines]\n"
    "print(json.dumps(out))\n"
)
SCAN = (
    "import base64, os, sys, urllib.parse\n"
    "values = [os.environ['DAV_PASSWORD'], os.environ['DAV_USER'], sys.argv[1]]\n"
    "basic = base64.b64encode((values[1] + ':' + values[0]).encode()).decode()\n"
    "forms = []\n"
    "for v in values + [basic]:\n"
    "    b = v.encode()\n"
    "    forms += [b, base64.b64encode(b), b.hex().encode(), urllib.parse.quote(v, safe='').encode()]\n"
    "hits = 0\n"
    "files = 0\n"
    "for base in ('/srv/upb-sync/logs', '/srv/upb-sync/state'):\n"
    "    for d, _, names in os.walk(base):\n"
    "        for n in names:\n"
    "            if '/events' in d or n == 'state.json':\n"
    "                continue\n"
    "            data = open(os.path.join(d, n), 'rb').read()\n"
    "            files += 1\n"
    "            hits += sum(data.count(f) for f in forms if len(f) >= 4)\n"
    "print(files, hits)\n"
)


KEY = "course-72243"
GENERAL, TIMETABLE = "general-WS2026-27", "timetable-WS2026-27"
ASSIGN, QUIZ, ASSIGN2 = 3516727, 3516728, 3516729  # plan calendar-confirmation §10 item 1 (and one more assignment)
BERLIN = ZoneInfo("Europe/Berlin")
# Plan calendar-tweaks §8 item 1: one registration with a time that began two days ago and ends in ten days, one as
# a date that begins in five days; fixed once per run, so every stage seeds the same store.
ANCHOR = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
PHASE_TIMED = ("rules:WS2026-27:lv-phase-2", ANCHOR - timedelta(days=2), ANCHOR + timedelta(days=10))
PHASE_DATE = ("rules:WS2026-27:pruefung-phase-2", (ANCHOR + timedelta(days=5)).astimezone(BERLIN).date(),
              (ANCHOR + timedelta(days=20)).astimezone(BERLIN).date())
DEREGISTRATION = "rules:WS2026-27:lv-abmeldung"
SEMESTER, LECTURE = "uni-web:WS2026-27:semester", "uni-web:WS2026-27:lecture-period"
SESSION = "paul:session:acceptance"


def seed_payload(*, drop=(), deferred=(), tombstones=None, retired=None, submitted=None, quiz_closes="14",
                 title="Übung 1, Abgabe", general=True, runs_exit=0, rule_drop=(), rule_tombstones=()) -> dict:
    """The synthetic store of every stage: `drop` removes course events by number, `deferred` defers
    `event:course-72243:panda:event:<n>`, `tombstones` maps an event number to (type, activity); `rule_drop` removes
    rule events of the general store by ID, `rule_tombstones` gives them a tombstone."""
    fetched = "2026-11-01T00:00:00Z"

    def event(n, title, time, **extra):
        return {"id": f"panda:event:{n}", "source": "panda", "subsources": ["panda-ics"], "type": "submission",
                "title": title, "time": time, "binding": True, "attribution": "safe", "fetched": fetched, **extra}

    def at(text):
        return {"kind": "time-point", "start": text}

    def act(cmid, module):
        return {"activity": cmid, "course": 72243, "url": f"https://panda.uni-paderborn.de/mod/{module}/view.php?id={cmid}"}

    path = "data/WS2026-27/Krypto Grundlagen"
    manifest = {"courses": {"72243": {"path": path, "semester": "WS2026-27", "shortname": "L.1",
                                      "fullname": "Krypto Grundlagen",
                                      "url": "https://panda.uni-paderborn.de/course/view.php?id=72243"}},
                "sections": {}, "announcements": {}, "grade_items": {}, "activities": {
                    str(cmid): {"course": 72243, "section": 1, "position": i, "name": name, "module": module,
                                "url": f"https://panda.uni-paderborn.de/mod/{module}/view.php?id={cmid}",
                                "path": f"{path}/{i:02d} {name}"}
                    for i, (cmid, module, name) in enumerate(((ASSIGN, "assign", "Blatt 1"), (QUIZ, "quiz", "Test 1"),
                                                              (ASSIGN2, "assign", "Blatt 2")), 1)}}
    if submitted:
        manifest["activities"][str(ASSIGN)]["submitted"] = submitted
    course = [
        event(1, title, at("2026-11-20T23:59:00+01:00")),
        event(2, "Vorlesung", {"kind": "time-point", "start": "2026-11-23T10:00:00+01:00",
                               "end": "2026-11-23T11:30:00+01:00"}, type="course-event"),
        event(3, "Projektwoche", {"kind": "date", "start": "2026-12-07", "end": "2026-12-11"}, type="other"),
        event(4, "Zeitumstellung", {"kind": "time-point", "start": "2026-10-25T02:30:00+02:00", "ambiguous": True}),
        event(5, "Irgendwann", {"kind": "unknown", "raw_text": "nach Absprache"}),
        event(6, "Sprechstunde", at("2026-11-25T14:00:00+01:00"), type="course-event"),
        # option B: the start of the assignment lies in the past, the one of the test in the future (§10 item 9)
        event(10, "Blatt 1 öffnet", at("2020-10-01T08:00:00+02:00"), type="opens", **act(ASSIGN, "assign")),
        event(11, "Blatt 1 fällig", at("2026-11-20T12:00:00+01:00"), **act(ASSIGN, "assign")),
        event(12, "Test 1 öffnet", at("2030-01-07T08:00:00+01:00"), type="opens", **act(QUIZ, "quiz")),
        event(13, "Test 1 schließt", at(f"2030-01-{quiz_closes}T18:00:00+01:00"), type="closes", **act(QUIZ, "quiz")),
        event(14, "Blatt 2 öffnet", at("2026-11-02T08:00:00+01:00"), type="opens", **act(ASSIGN2, "assign")),
        event(15, "Blatt 2 fällig", at("2026-11-27T12:00:00+01:00"), **act(ASSIGN2, "assign")),
        # plan calendar-tweaks §8 item 1: a submission with an end (a point in time) and an exam with a duration
        event(16, "Blatt 3 Abgabe", {"kind": "time-point", "start": "2026-12-04T10:00:00+01:00",
                                     "end": "2026-12-04T12:00:00+01:00"}),
        event(17, "Klausur", {"kind": "time-point", "start": "2027-02-10T09:00:00+01:00",
                              "end": "2027-02-10T11:00:00+01:00"}, type="exam"),
    ]
    course = [e for e in course if int(e["id"].rsplit(":", 1)[1]) not in drop]

    def web(event_id, type_, title, start, end):
        return {"id": event_id, "source": "uni-web", "subsources": ["uni-web"], "type": type_, "title": title,
                "binding": True, "attribution": "safe", "fetched": fetched,
                "time": {"kind": "date", "start": start, "end": end}}

    def rule(event_id, type_, title, time):
        return {"id": event_id, "source": "rules", "subsources": ["rules"], "type": type_, "title": title,
                "binding": False, "attribution": "open", "fetched": fetched, "time": time, "scope": "general"}

    lectures = [web(SEMESTER, "semester", "Wintersemester", "2026-10-01", "2027-03-31"),
                web(LECTURE, "lecture-period", "Vorlesungszeit", "2026-10-12", "2027-02-05"),
                rule(PHASE_TIMED[0], "registration", "LV-Anmeldung, Phase 2",
                     {"kind": "time-point", "start": PHASE_TIMED[1].astimezone(BERLIN).isoformat(),
                      "end": PHASE_TIMED[2].astimezone(BERLIN).isoformat()}),
                rule(PHASE_DATE[0], "registration", "Prüfungsanmeldung, Phase 2",
                     {"kind": "date", "start": PHASE_DATE[1].isoformat(), "end": PHASE_DATE[2].isoformat()}),
                rule(DEREGISTRATION, "deregistration", "LV-Abmeldung",
                     {"kind": "date", "start": "2026-12-31", "end": "2026-12-31"})]
    lectures = [e for e in lectures if e["id"] not in rule_drop]
    session = {"id": SESSION, "source": "paul", "subsources": ["paul-ics"], "type": "course-event",
               "title": "Vorlesung PAUL", "binding": True, "attribution": "safe", "fetched": fetched,
               "time": {"kind": "time-point", "start": "2026-11-24T14:00:00+01:00", "end": "2026-11-24T15:30:00+01:00"}}
    state = {"version": 2, "runs": [{"time": "2026-11-05T08:00:00Z", "exit_code": runs_exit, "scope": "full"}],
             "manifest": manifest}
    if deferred:
        state["deferred"] = {f"events:{KEY}": {"since": "2026-11-05T08:00:00Z", "rule": "mass",
                                               "candidates": [f"event:{KEY}:panda:event:{n}" for n in deferred]}}
    if retired:
        state["retired_stores"] = {k: "2026-11-05T08:00:00Z" for k in retired}
    removed = {KEY: {f"panda:event:{n}": {"at": "2026-11-05T08:00:00Z", "activity": a, "type": t}
                     for n, (t, a) in (tombstones or {}).items()}} if tombstones else {}
    if rule_tombstones:
        removed[GENERAL] = {i: {"at": "2026-11-05T08:00:00Z", "activity": None, "type": "registration"}
                            for i in rule_tombstones}
    return {"state.json": state, f"events/{KEY}.json": {"version": 2, "events": course},
            f"events/{GENERAL}.json": {"version": 2, "events": lectures} if general else None,
            f"events/{TIMETABLE}.json": {"version": 2, "events": [session]},
            "event-tombstones.json": {"version": 1, "removed": removed} if removed else None}


# 14 course events, one without a point in time; in the general store no semester entry, two markers, two
# registration and one deregistration bar (plan calendar-tweaks §3.1); one timetable session
EXPECTED_ITEMS = 13 + 5 + 1
EXPECTED_TASKS = 3 + 2 + 1  # two assignments and one test (calendar-confirmation §10 item 2), two registrations
# (D348), one review task for the week of the timetable session (plan env-options §A)


def marker(part: str) -> str:
    return hashlib.sha256(f"upb-sync-calendar-v1\0{GENERAL}\0{LECTURE}\0{part}".encode()).hexdigest()[:32] + ".ics"


def utc(dt: datetime) -> str:
    return f"{dt.astimezone(UTC):%Y%m%dT%H%M%SZ}"


def expected_reminders() -> dict:
    """Plan calendar-tweaks §6.1 for the two registration tasks: the timed one began in the past (only the halfway
    point), the date one begins in the future (start and halfway, 08:00 Europe/Berlin)."""
    timed_start, timed_due = PHASE_TIMED[1], PHASE_TIMED[2]
    date_start, date_due = (datetime.combine(d, datetime.min.time(), BERLIN).replace(hour=8).astimezone(UTC)
                            for d in PHASE_DATE[1:])
    half = lambda s, f: (s + (f - s) / 2).replace(second=0, microsecond=0)
    return {PHASE_TIMED[0]: [utc(half(timed_start, timed_due))],
            PHASE_DATE[0]: [utc(date_start), utc(half(date_start, date_due))]}


def resource(key: str, event_id: str) -> str:
    return hashlib.sha256(f"upb-sync-calendar-v1\0{key}\0{event_id}".encode()).hexdigest()[:32] + ".ics"


def task_resource(key: str, cmid: int) -> str:
    return hashlib.sha256(f"upb-sync-tasks-v1\0{key}\0{cmid}".encode()).hexdigest()[:32] + ".ics"


def unfold(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\n ", "")


def without_stamps(text: str) -> list[str]:
    return [line for line in unfold(text).split("\n") if not line.startswith(("DTSTAMP", "LAST-MODIFIED"))]


def make_certificates(directory: Path) -> None:
    directory.mkdir()
    run = lambda *a: subprocess.run(["openssl", *a], cwd=directory, check=True, capture_output=True)
    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=upb-sync acceptance CA",
        "-keyout", "ca.key", "-out", "ca.pem", "-addext", "basicConstraints=critical,CA:TRUE",
        "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    run("req", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={DAV_ALIAS}", "-keyout", "server.key", "-out", "server.csr")
    (directory / "san.ext").write_text(f"subjectAltName=DNS:{DAV_ALIAS}\nextendedKeyUsage=serverAuth\n")
    run("x509", "-req", "-in", "server.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-days", "2",
        "-extfile", "san.ext", "-out", "server.pem")
    os.chmod(directory / "server.key", 0o644)  # read by the unprivileged Radicale user inside its image only


def build_radicale(p: Project, user: str, secret: str) -> str:
    context = p.dir / "radicale"
    context.mkdir()
    for name in ("server.pem", "server.key"):
        shutil.copy(p.dir / "certs" / name, context / name)
    (context / "users").write_text(f"{user}:{secret}\n", encoding="utf-8")
    (context / "config").write_text(
        "[server]\nhosts = 0.0.0.0:5232\nssl = True\ncertificate = /etc/radicale/server.pem\n"
        "key = /etc/radicale/server.key\n[auth]\ntype = htpasswd\nhtpasswd_filename = /etc/radicale/users\n"
        "htpasswd_encryption = plain\n[rights]\ntype = owner_only\n[storage]\n"
        "filesystem_folder = /var/lib/radicale/collections\n[logging]\nlevel = warning\n", encoding="utf-8")
    python = "python:3.14-slim-trixie@sha256:82abc9f53600280b0757126f83c5a7d47088592d2acb6b4c0b9e97f76865508c"
    (context / "Dockerfile").write_text(
        f"FROM {python}\nRUN pip install --no-cache-dir radicale=={RADICALE_VERSION}\n"
        "RUN useradd --uid 2000 --no-create-home radicale && mkdir -p /var/lib/radicale && chown radicale /var/lib/radicale\n"
        "COPY config users server.pem server.key /etc/radicale/\nRUN chmod 0644 /etc/radicale/*\n"
        "USER radicale\nENTRYPOINT [\"python\", \"-m\", \"radicale\", \"--config\", \"/etc/radicale/config\"]\n")
    tag = p.image("radicale")
    subprocess.run(["docker", "build", "-q", "-t", tag, str(context)], check=True, capture_output=True)
    return tag


def build_trusting(p: Project, base: str = "calendar-sync") -> str:
    """The calendar-sync image plus the throwaway CA in its trust store (certifi, which httpx uses); never released."""
    context = p.dir / f"{base}-trusting"
    context.mkdir()
    shutil.copy(p.dir / "certs" / "ca.pem", context / "ca.pem")
    (context / "Dockerfile").write_text(
        f"FROM {p.image(base)}\nUSER root\nCOPY ca.pem /tmp/acceptance-ca.pem\n"
        "RUN cat /tmp/acceptance-ca.pem >> \"$(/opt/venv/bin/python -c 'import certifi; print(certifi.where())')\" "
        "&& rm /tmp/acceptance-ca.pem\nUSER upb-sync\n")
    tag = p.image(f"{base}-trusting")
    subprocess.run(["docker", "build", "-q", "-t", tag, str(context)], check=True, capture_output=True)
    return tag


def build_before(p: Project, repo: Path, before: str) -> str:
    """The calendar-sync image of the build before calendar-tweaks (T2), from its own clone, throwaway tag."""
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", before + "^{commit}"], check=True, capture_output=True,
                         text=True).stdout.strip()
    clone = p.dir / "before"
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(repo), str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "checkout", "-q", "--detach", sha], check=True)
    tag = p.image("calendar-sync-before")
    subprocess.run(["docker", "build", "-q", "--target", "runtime", "-t", tag, "-f",
                    str(clone / "services/calendar-sync/Dockerfile"), str(clone)], check=True, capture_output=True)
    return tag


def radicale(repo: Path, commit: str, before: str = "pkg/calendar-tweaks/start") -> int:
    p = None
    extra_images = []
    try:
        p = Project(repo, commit)
        user = "upb-sync-" + secrets.token_hex(3)
        raw_secret = 'Syn$"th\\et #ic\'s =ü-' + secrets.token_hex(4)
        print(f"project {p.name}, commit {p.commit}, directory {p.dir}", flush=True)
        results = []
        base = json.loads(json.dumps(p.base))
        base["sync"]["network_mode"] = "none"

        def override(calendar_image=None, with_radicale=False):
            services = json.loads(json.dumps(base))
            networks = {}
            if calendar_image:
                services["calendar-sync"].update(image=calendar_image, pull_policy="missing", networks=["davnet"])
            if with_radicale:
                services["radicale"] = {"image": p.image("radicale"), "pull_policy": "never", "restart": "no",
                                        "networks": {"davnet": {"aliases": [DAV_ALIAS]}}}
                networks = {"davnet": {"internal": True}}
            p.override.write_text(json.dumps({"services": services, **({"networks": networks} if networks else {})}),
                                  encoding="utf-8")

        def env(**dav):
            p.write_env(base_env(**dav))

        def reader():
            out = p.compose("run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "calendar-sync", "-c", READER)
            return json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}

        def inspect(service):
            ps = p.compose("ps", "-a", "-q", service).stdout.split()
            if not ps:
                return {}
            return json.loads(subprocess.run(["docker", "inspect", ps[0]], capture_output=True, text=True).stdout)[0]

        dav_ok = {"DAV_SERVER": f"https://{DAV_ALIAS}:5232/", "DAV_USER": user, "DAV_PASSWORD": encode(raw_secret)}
        override()
        env(DAV_SERVER="", DAV_USER="", DAV_PASSWORD='""')
        build = p.compose("build", "validate-env", "calendar-sync", capture=False)
        results.append(report("build util and calendar-sync images", build.returncode == 0, f"exit {build.returncode}"))
        if build.returncode:
            return 1
        make_certificates(p.dir / "certs")
        extra_images += [build_radicale(p, user, raw_secret), build_trusting(p)]
        results.append(report(f"build throwaway Radicale {RADICALE_VERSION} (HTTPS only) and trusting image", True))
        extra_images += [build_before(p, repo, before), build_trusting(p, "calendar-sync-before")]
        results.append(report("build throwaway image of the build before calendar-tweaks and its trusting image", True))

        # A: docker compose config --quiet
        quiet = p.compose("config", "--quiet")
        results.append(report("A config --quiet", quiet.returncode == 0, f"exit {quiet.returncode}"))

        # B: without DAV_*: idle, no log file, no restart; stop → exit 0
        up = p.compose("up", "-d", "calendar-sync")
        time.sleep(5)
        logs = p.compose("logs", "--no-log-prefix", "calendar-sync").stdout.strip().splitlines()
        first = inspect("calendar-sync")
        results.append(report("B up -d without DAV_*", up.returncode == 0, f"exit {up.returncode}"))
        results.append(report("B one stderr line calendar_disabled", logs == ["[upb-sync][INFO] step=calendar_disabled"],
                              f"{len(logs)} lines"))
        time.sleep(120)
        second = inspect("calendar-sync")
        results.append(report("B no restart within 2 min", first.get("RestartCount") == second.get("RestartCount") == 0
                              and second["State"]["Running"], f"restarts {second.get('RestartCount')}"))
        results.append(report("B no log file", reader() == {}))
        stop = p.compose("stop", "calendar-sync")
        code = inspect("calendar-sync")["State"]["ExitCode"]
        results.append(report("B stop → exit 0", stop.returncode == 0 and code == 0, f"exit {code}"))
        p.compose("rm", "-f", "-s")  # every container of B: C must see only what its own `up` started

        # C: only DAV_USER → validate-env exit 4 names the missing variables, nothing starts
        env(DAV_USER=user)
        up = p.compose("up", "-d", "calendar-sync")
        vlogs = p.compose("logs", "--no-log-prefix", "validate-env").stdout
        states = container_states(p)
        results.append(report("C only DAV_USER: up fails, validate-env exit 4", up.returncode != 0
                              and states.get("validate-env") == ("exited", 4), str(states.get("validate-env"))))
        results.append(report("C names DAV_SERVER and DAV_PASSWORD",
                              "ERROR DAV_SERVER:" in vlogs and "ERROR DAV_PASSWORD:" in vlogs))
        results.append(report("C no dependent service started", states.get("calendar-sync", ("created",))[0] == "created"
                              and states.get("initialize-storage", ("created",))[0] == "created", str(states)))
        p.compose("rm", "-f", "-s")

        # D: invalid DAV_SERVER → validate-env exit 4; with --no-deps the service restarts without a log file
        env(**dav_ok)
        p.compose("up", "-d", "initialize-storage")  # prepares the volumes (needs a valid .env)
        p.compose("rm", "-f", "-s")
        env(DAV_SERVER="http://" + DAV_ALIAS + "/", DAV_USER=user, DAV_PASSWORD=encode(raw_secret))
        up = p.compose("up", "-d", "calendar-sync")
        vlogs = p.compose("logs", "--no-log-prefix", "validate-env").stdout
        results.append(report("D invalid DAV_SERVER: validate-env exit 4 names it", up.returncode != 0
                              and "ERROR DAV_SERVER:" in vlogs and raw_secret not in vlogs))
        p.compose("rm", "-f", "-s")
        p.compose("up", "-d", "--no-deps", "calendar-sync")
        time.sleep(15)
        info = inspect("calendar-sync")
        results.append(report("D --no-deps: Restarting with exit 4", info.get("RestartCount", 0) >= 1
                              and info["State"]["ExitCode"] == 4,
                              f"restarts {info.get('RestartCount')}, status {info['State']['Status']}, "
                              f"exit {info['State']['ExitCode']}"))
        p.compose("rm", "-f", "-s", "calendar-sync")
        results.append(report("D no log file", reader() == {}))

        # Seed a synthetic store into the state volume (initialize-storage prepared it for UID 1000)
        env(**dav_ok)
        seeded = p.compose("run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "calendar-sync", "-c", SEED,
                           input_text=json.dumps(seed_payload()))
        results.append(report("seed synthetic store", seeded.returncode == 0, f"exit {seeded.returncode}"))

        # E: the image without the throwaway CA rejects the certificate: net_error, nothing written
        override(calendar_image=p.image("calendar-sync"), with_radicale=True)
        p.compose("up", "-d", "radicale")
        time.sleep(3)
        p.compose("up", "-d", "--no-deps", "calendar-sync")
        found = wait_logs(reader, lambda lines: any(z.get("error") == "net_error" for z in lines))
        listing = p.compose("exec", "-T", "radicale", "ls", "-R", "/var/lib/radicale/collections").stdout
        results.append(report("E untrusted certificate: net_error, no calendar written", found and user not in listing))
        p.compose("rm", "-f", "-s", "calendar-sync")

        home = f"/var/lib/radicale/collections/collection-root/{user}"
        collection, task_list = f"{home}/upb-sync", f"{home}/upb-sync-tasks"

        def dump(path):
            out = p.compose("exec", "-T", "radicale", "python", "-c", DUMP, path)
            return json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}

        def round_end(lines):
            return any(z.get("step") == "reconcile_end" and "comparison" in z for z in lines)

        def metric(lines, name):
            return [z.get("value") for z in lines if z.get("metric") == name]

        # T2 (plan calendar-tweaks §8 item 3): the build before the package fills the calendar first (semester entry,
        # bar of the lecture period, no registration tasks); with the CA in its acceptance image
        override(calendar_image=p.image("calendar-sync-before-trusting"), with_radicale=True)
        p.compose("up", "-d", "--no-deps", "calendar-sync")
        done = wait_logs(reader, round_end, newest_only=True)
        lines = newest(reader())
        old = dump(collection)
        results.append(report("T2 build before: calendar_created, tasks_created, reconcile_end complete", done and all(
            any(z.get("step") == step for z in lines) for step in ("calendar_created", "tasks_created")) and any(
            z.get("step") == "reconcile_end" and z.get("comparison") == "complete" for z in lines)))
        results.append(report("T2 build before: semester entry and bar of the lecture period present",
                              {resource(GENERAL, SEMESTER), resource(GENERAL, LECTURE)} <= set(old)
                              and not {marker("begin"), marker("end")} & set(old), f"{len(old)} resources"))
        p.compose("rm", "-f", "-s", "calendar-sync")
        time.sleep(1.5)  # a new log file per start

        # F: the new build with the CA in the acceptance image takes the calendar over: the transition round (T2)
        override(calendar_image=p.image("calendar-sync-trusting"), with_radicale=True)
        p.compose("up", "-d", "--no-deps", "calendar-sync")
        done = wait_logs(reader, round_end, newest_only=True)
        lines = newest(reader())
        items = dump(collection)
        props = p.compose("exec", "-T", "radicale", "sh", "-c", f"cat {collection}/.Radicale.props").stdout
        task_props = p.compose("exec", "-T", "radicale", "sh", "-c", f"cat {task_list}/.Radicale.props").stdout
        summaries = unfold("".join(items.values()))
        first = dict(items)
        results.append(report("F calendar_adopted, tasks_adopted and reconcile_end complete", done and all(any(
            z.get("step") == step for z in lines) for step in ("calendar_adopted", "tasks_adopted")) and any(
            z.get("step") == "reconcile_end" and z.get("comparison") == "complete" for z in lines)))
        results.append(report("T2 semester entry and bar deleted, two markers and two registration tasks created",
                              not {resource(GENERAL, SEMESTER), resource(GENERAL, LECTURE)} & set(items)
                              and {marker("begin"), marker("end")} <= set(items) and metric(lines, "items_deleted") == [2]
                              and metric(lines, "items_created") == [2] and metric(lines, "tasks_created") == [2],
                              f"items updated {metric(lines, 'items_updated')}, tasks updated "
                              f"{metric(lines, 'tasks_updated')}"))
        results.append(report("F every event gives its resources", len(items) == EXPECTED_ITEMS,
                              f"{len(items)} of {EXPECTED_ITEMS}"))
        results.append(report("F calendar is a VEVENT calendar named UPB Sync",
                              '"UPB Sync"' in props and "VEVENT" in props))
        results.append(report("F SUMMARY with course name, all-day date, TZID local time",
                              "SUMMARY:Krypto Grundlagen: Übung 1\\, Abgabe" in summaries
                              and "DTSTART;VALUE=DATE:20261207" in summaries
                              and "DTSTART;TZID=Europe/Berlin:20261120T235900" in summaries
                              and "DTSTART;TZID=Europe/Berlin:20261025T023000" in summaries))
        results.append(report("F task list UPB Sync Aufgaben with VTODO only",
                              '"UPB Sync Aufgaben"' in task_props and "VTODO" in task_props
                              and "VEVENT" not in task_props))
        tasks = dump(task_list)
        texts = {n: unfold(t) for n, t in tasks.items()}
        a, q, a2 = (texts.get(task_resource(KEY, c), "") for c in (ASSIGN, QUIZ, ASSIGN2))
        timed, dated = (texts.get(task_resource(GENERAL, i), "") for i in (PHASE_TIMED[0], PHASE_DATE[0]))
        results.append(report("F exactly the tasks of the two assignments, the test, the two registrations and the review week",
                              len(tasks) == EXPECTED_TASKS and all((a, q, a2, timed, dated)),
                              f"{len(tasks)} of {EXPECTED_TASKS}"))
        results.append(report("F DTSTART and DUE with TZID, start line Ab: in the description",
                              "DTSTART;TZID=Europe/Berlin:20261102T080000" in a2
                              and "DUE;TZID=Europe/Berlin:20261127T120000" in a2 and "DESCRIPTION:Ab: 02.11.2026 08:00" in a2))
        results.append(report("H7 option B: prefix before the start, none after it",
                              "SUMMARY:[ab 07.01.] Krypto Grundlagen: Test 1" in q
                              and "SUMMARY:Krypto Grundlagen: Blatt 1" in a))
        # T1 (plan calendar-tweaks §8 item 2): busy only for appointments with a duration
        texts_items = {n: unfold(x) for n, x in items.items()}
        busy = sorted(n for n, x in texts_items.items() if "TRANSP:OPAQUE" in x)
        appointments = sorted([resource(KEY, "panda:event:2"), resource(KEY, "panda:event:17"), resource(TIMETABLE, SESSION)])
        results.append(report("T1 session, lecture and exam with a duration OPAQUE with DTEND, all others TRANSPARENT",
                              busy == appointments and all("\nDTEND;TZID=Europe/Berlin:" in texts_items[n] for n in busy)
                              and all(x.count("\nTRANSP:") == 1 for x in texts_items.values()),
                              f"{len(busy)} busy of {len(items)}"))
        submission = texts_items.get(resource(KEY, "panda:event:16"), "")
        results.append(report("T1 submission with an end: DTSTART only, TRANSPARENT",
                              "DTSTART;TZID=Europe/Berlin:20261204T100000" in submission and "\nDTEND" not in submission
                              and "TRANSP:TRANSPARENT" in submission))
        bars = [texts_items.get(resource(GENERAL, i), "") for i in (PHASE_TIMED[0], PHASE_DATE[0], DEREGISTRATION)]
        results.append(report("T1 phases all-day VALUE=DATE and TRANSPARENT, the timed one with Zeitraum",
                              all("DTSTART;VALUE=DATE:" in x and "DTEND;VALUE=DATE:" in x and "TRANSP:TRANSPARENT" in x
                                  for x in bars) and "\\nZeitraum: " in bars[0]))
        markers = [texts_items.get(marker(part), "") for part in ("begin", "end")]
        results.append(report("T1 no semester resource, exactly two markers",
                              resource(GENERAL, SEMESTER) not in items and "SUMMARY:Vorlesungsbeginn" in markers[0]
                              and "SUMMARY:Vorlesungsende" in markers[1]
                              and sum("Art: Vorlesungszeit" in x for x in texts_items.values()) == 2))
        # T3 (item 4): one task per registration, none for the deregistration
        results.append(report("T3 registration tasks: DUE, DTSTART, Art: Anmeldung, none for the deregistration",
                              f"DUE;TZID=Europe/Berlin:{PHASE_TIMED[2].astimezone(BERLIN):%Y%m%dT%H%M%S}" in timed
                              and f"DTSTART;TZID=Europe/Berlin:{PHASE_TIMED[1].astimezone(BERLIN):%Y%m%dT%H%M%S}" in timed
                              and f"DUE;VALUE=DATE:{PHASE_DATE[2]:%Y%m%d}" in dated
                              and f"DTSTART;VALUE=DATE:{PHASE_DATE[1]:%Y%m%d}" in dated
                              and all("Art: Anmeldung" in x for x in (timed, dated))
                              and task_resource(GENERAL, DEREGISTRATION) not in tasks))
        # T4 (item 5): reminders only in open tasks, absolute UTC, DISPLAY only, none in the past
        reminders = {i: [line.split(":", 1)[1] for line in x.split("\n") if line.startswith("TRIGGER")]
                     for i, x in ((PHASE_TIMED[0], timed), (PHASE_DATE[0], dated))}
        results.append(report("T4 registration begun in the past: only the halfway reminder; begins later: start and "
                              "halfway", reminders == expected_reminders(),
                              f"{len(reminders[PHASE_TIMED[0]])} and {len(reminders[PHASE_DATE[0]])} reminders"))
        alarm_lines = [line for x in texts.values() for line in x.split("\n")
                       if line.startswith(("TRIGGER", "ACTION", "REPEAT", "DURATION", "ATTACH"))]
        results.append(report("T4 every reminder TRIGGER;VALUE=DATE-TIME:…Z with ACTION:DISPLAY only",
                              bool(alarm_lines) and all(line == "ACTION:DISPLAY" or (
                                  line.startswith("TRIGGER;VALUE=DATE-TIME:") and line.endswith("Z")
                                  and len(line) == len("TRIGGER;VALUE=DATE-TIME:20261108T120000Z"))
                                  for line in alarm_lines), f"{len(alarm_lines)} lines"))
        results.append(report("T4 no VALARM in a calendar resource",
                              not any("VALARM" in x for x in texts_items.values())))
        etags = p.compose("exec", "-T", "calendar-sync", "python", "-c",
                          "import json; d = json.load(open('/srv/upb-sync/state/calendar-sync.json')); "
                          "print(len(d['items']), sum(e['etag'] is None for e in d['items'].values()), d['version'],"
                          " len(d['tasks']['items']))").stdout.split()
        results.append(report("F service state version 2 remembers every item and task",
                              etags[:1] == [str(EXPECTED_ITEMS)] and etags[2:] == ["2", str(EXPECTED_TASKS)],
                              f"{' '.join(etags)}"))
        # T2, T4: the second round after the transition, without a change, writes nothing
        time.sleep(1.5)  # a new log file per start
        p.compose("restart", "calendar-sync")
        wait_logs(reader, round_end, newest_only=True)
        rules_seen = [z["rule"] for z in newest(reader()) if "rule" in z]
        results.append(report("T2/T4 second round without change: K1 and K3 per collection only",
                              sorted(set(rules_seen)) == ["K1", "K3"] and rules_seen.count("K3") == 2,
                              f"rules {sorted(set(rules_seen))}, {rules_seen.count('K3')} K3"))
        foreign = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//acceptance//EN\r\nBEGIN:VEVENT\r\nUID:foreign@acceptance\r\n"
                   "DTSTAMP:20261105T100000Z\r\nDTSTART:20261201T100000Z\r\nSUMMARY:Fremd\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        put = ("import base64, ssl, sys, urllib.request\n"
               "ctx = ssl.create_default_context(cafile='/etc/radicale/server.pem')\n"
               "ctx.check_hostname = False\nctx.verify_mode = ssl.CERT_NONE\n"  # test tool inside the server only
               "user, secret = open('/etc/radicale/users').read().strip().split(':', 1)\n"
               "auth = base64.b64encode((user + ':' + secret).encode()).decode()\n"
               "r = urllib.request.Request('https://127.0.0.1:5232/' + user + '/' + sys.argv[1], method='PUT',"
               " data=sys.stdin.buffer.read(), headers={'Authorization': 'Basic ' + auth,"
               " 'Content-Type': 'text/calendar; charset=utf-8'})\n"
               "print(urllib.request.urlopen(r, context=ctx).status)\n")
        added = p.compose("exec", "-T", "radicale", "python", "-c", put, "upb-sync/foreign.ics", input_text=foreign)
        results.append(report("F foreign item added by hand", added.stdout.strip() in ("201", "204"), added.stdout.strip()))
        p.compose("restart", "calendar-sync")
        done = wait_logs(reader, lambda lines: any(z.get("step") == "reconcile_end" and z.get("metric") == "items_deleted"
                                                   for z in lines), newest_only=True)
        after = dump(collection)
        results.append(report("F foreign item deleted after the next round, own items kept (D4)",
                              done and "foreign.ics" not in after and len(after) == EXPECTED_ITEMS))

        def stage(label, extra=None, **seed):
            """Stop the service, seed the store, start it, wait for the end of its first round (§10)."""
            p.compose("stop", "calendar-sync")
            payload = {**seed_payload(runs_exit=1, **seed), **(extra or {})}
            seeded = p.compose("run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "calendar-sync", "-c", SEED,
                               input_text=json.dumps(payload))
            time.sleep(1.5)  # a new log file per start
            p.compose("up", "-d", "--no-deps", "calendar-sync")
            ok = wait_logs(reader, lambda z: any(x.get("step") == "reconcile_end" and "comparison" in x for x in z),
                           newest_only=True)
            if seeded.returncode or not ok:
                results.append(report(f"{label} seed and round", False, f"seed exit {seeded.returncode}, round {ok}"))
            return newest(reader())

        e = {n: resource(KEY, f"panda:event:{n}") for n in (1, 2, 3, 4, 6, 11, 12, 15)}
        lecture = marker("begin")  # the lecture period is two markers (plan calendar-tweaks §3.2)

        # T3 (plan calendar-tweaks §8 item 4): the tombstone of the rule ID deletes its task and its bar
        stage("T3", rule_drop=[PHASE_TIMED[0]], rule_tombstones=[PHASE_TIMED[0]])
        now, tasks = dump(collection), dump(task_list)
        results.append(report("T3 tombstone of the rule ID: task and bar deleted, the other registration stays",
                              resource(GENERAL, PHASE_TIMED[0]) not in now
                              and task_resource(GENERAL, PHASE_TIMED[0]) not in tasks
                              and task_resource(GENERAL, PHASE_DATE[0]) in tasks and resource(GENERAL, PHASE_DATE[0]) in now))

        # H1 marker: deferred event 2, every run ended with exit 1
        stage("H1", deferred=[2])
        now = {n: unfold(t) for n, t in dump(collection).items()}
        marked = [n for n, t in now.items() if "STATUS:CANCELLED" in t]
        results.append(report("H1 deferred event marked STATUS:CANCELLED and CANCELED first, the others not",
                              marked == [e[2]] and "DESCRIPTION:CANCELED\\nArt: Veranstaltung" in now.get(e[2], "")))

        # H2 tombstones (scenario 3): event 2 removed; the due event of assignment 2; only the start of the test
        stage("H2", drop=[2, 12, 15], tombstones={2: ("course-event", None), 15: ("submission", ASSIGN2),
                                                   12: ("opens", QUIZ)})
        now, tasks = dump(collection), dump(task_list)
        results.append(report("H2 events after tombstones deleted (D1)",
                              not {e[2], e[12], e[15]} & set(now) and len(now) == EXPECTED_ITEMS - 3))
        results.append(report("H2 task of the removed due event deleted (D1t), the test stays",
                              task_resource(KEY, ASSIGN2) not in tasks and task_resource(KEY, QUIZ) in tasks
                              and len(tasks) == EXPECTED_TASKS - 1))

        # H3 back again: event 3 marked, then unmarked → the bytes of F up to the stamps
        stage("H3", deferred=[3], drop=[2, 12, 15])
        stage("H3", drop=[2, 12, 15])
        back = dump(collection).get(e[3], "")
        results.append(report("H3 unmarked again: equal to the first resource up to DTSTAMP/LAST-MODIFIED",
                              bool(back) and without_stamps(back) == without_stamps(first.get(e[3], "-"))))

        # H4 without tombstone: event 4 and the general store stay (D8); with retired_stores the store goes (D2)
        lines = stage("H4", drop=[2, 4, 12, 15], title="Übung 1, Abgabe (neu)")
        now = dump(collection)
        orphaned = [z.get("value") for z in lines if z.get("metric") == "items_orphaned"]
        results.append(report("H4 removed without tombstone: resource stays, items_orphaned = 1",
                              e[4] in now and orphaned == [1], f"orphaned {orphaned}"))
        stage("H4", drop=[2, 4, 12, 15], title="Übung 1, Abgabe (neu)", general=False)
        results.append(report("H4 general store gone without retired_stores: resource stays", lecture in dump(collection)))
        stage("H4", drop=[2, 4, 12, 15], title="Übung 1, Abgabe (neu)", general=False, retired=["general-WS2026-27"])
        results.append(report("H4 with retired_stores: resource deleted (D2)", lecture not in dump(collection)))

        # H5 service state lost: a tombstone still deletes (the name is computed)
        stage("H5", extra={"calendar-sync.json": None}, drop=[2, 4, 6, 12, 15], title="Übung 1, Abgabe (neu)",
              general=False, retired=["general-WS2026-27"], tombstones={6: ("course-event", None)})
        results.append(report("H5 without calendar-sync.json: event after tombstone deleted", e[6] not in dump(collection)))

        # H6 completed and the tick of the user
        h6 = dict(drop=[2, 4, 6, 12, 15], title="Übung 1, Abgabe (neu)", general=False, retired=["general-WS2026-27"],
                  submitted="2026-11-04T08:12:00Z")
        stage("H6", **h6)
        tasks = {n: unfold(t) for n, t in dump(task_list).items()}
        a = tasks.get(task_resource(KEY, ASSIGN), "")
        results.append(report("H6 submitted: STATUS:COMPLETED and PERCENT-COMPLETE:100",
                              "STATUS:COMPLETED" in a and "PERCENT-COMPLETE:100" in a and "COMPLETED:20261104T081200Z" in a))
        quiz = task_resource(KEY, QUIZ)
        tick = dump(task_list).get(quiz, "").replace("STATUS:NEEDS-ACTION", "STATUS:COMPLETED")
        changed = p.compose("exec", "-T", "radicale", "python", "-c", put, f"upb-sync-tasks/{quiz}", input_text=tick)
        stage("H6", **h6)
        results.append(report("H6 the tick of the user stays after a restart",
                              changed.stdout.strip() in ("201", "204")
                              and "STATUS:COMPLETED" in unfold(dump(task_list).get(quiz, ""))))
        stage("H6", **h6, quiz_closes="15")
        now = unfold(dump(task_list).get(quiz, ""))
        results.append(report("H6 our change (due) overwrites the tick",
                              "STATUS:NEEDS-ACTION" in now and "DUE;TZID=Europe/Berlin:20300115T180000" in now))

        # H8 second start without change: only K1 and K3, once per collection, one reconcile_end
        lines = stage("H8", **h6, quiz_closes="15")
        requests = [z["rule"] for z in lines if "rule" in z]
        ends = [z for z in lines if z.get("step") == "reconcile_end"]
        results.append(report("H8 second start without change: K1 and K3 per collection, one reconcile_end",
                              sorted(set(requests)) == ["K1", "K3"] and requests.count("K3") == 2 and len(ends) == 1,
                              f"rules {sorted(set(requests))}, {requests.count('K3')} K3, {len(ends)} end lines"))

        # G: read-only, non-root, only logs and state; no DAV_PASSWORD or DAV_USER in logs or service state
        info = inspect("calendar-sync")
        mounts = sorted(m["Destination"] for m in info["Mounts"])
        results.append(report("G read-only, user 1000:1000, mounts only logs and state",
                              info["HostConfig"]["ReadonlyRootfs"] and info["Config"]["User"] == "1000:1000"
                              and mounts == ["/srv/upb-sync/logs", "/srv/upb-sync/state"], ", ".join(mounts)))
        hits = p.compose("exec", "-T", "calendar-sync", "python", "-c", SCAN, DAV_ALIAS).stdout.split()
        results.append(report("G synthetic DAV_PASSWORD, DAV_USER, Basic value and host in logs/state",
                              len(hits) == 2 and hits[1] == "0", f"{hits[0] if hits else '?'} files, "
                                                                 f"{hits[1] if len(hits) == 2 else '?'} hits"))
        expected = hashlib.sha256(raw_secret.encode()).hexdigest()
        gate = p.compose("run", "--rm", "--no-deps", "--entrypoint", "python", "calendar-sync", "-c", PROBE,
                         "DAV_PASSWORD", expected)
        words = (gate.stdout.strip().splitlines() or [""])[-1].split()
        results.append(report("G gate item 3/4 in calendar-sync: DAV_PASSWORD with $ \" \\ # ' space = ü",
                              words == ["equal", "read_only"], " ".join(words)))
        failed = results.count(False)
        print(f"radicale: {len(results) - failed} passed, {failed} failed", flush=True)
        return 0 if failed == 0 else 1
    finally:
        if p is not None:
            p.cleanup()
            for tag in extra_images:
                subprocess.run(["docker", "image", "rm", "-f", tag], capture_output=True)


def newest(logs: dict) -> list:
    names = sorted(n for n in logs if n.startswith("calendar-"))
    return logs[names[-1]] if names else []


def wait_logs(reader, condition, timeout=90, newest_only=False) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        logs = reader()
        candidates = [newest(logs)] if newest_only else list(logs.values())
        if any(condition(lines) for lines in candidates):
            return True
        time.sleep(3)
    return False


if __name__ == "__main__":
    sys.exit(main())
