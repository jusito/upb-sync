"""VPN6–VPN11 (plan vpn §4, §5, §10; D431, D434–D437): the two scripts and the configuration of the service vpn.

The tests run copies of the scripts in which only the fixed lines at the top (paths, check interval) point to
temporary folders and a 1-second check (plan §10). Stubs `openvpn`, `openssl`, `getent` and `ip` in the PATH log
every call with its arguments and environment; `base64`, `date` and `sleep` are the real programs. The `openvpn` stub
plays scenarios: exit at once, connect after a while and run the hooks as OpenVPN does (`route-up` without, and
`route-pre-down` with the appended arguments of probe P8), stay connected, lose the connection, or run until TERM.
"""

import base64
import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from helpers.paths import ROOT

SERVICE = ROOT / "services" / "vpn"
SCRIPTS = SERVICE / "scripts"
CONFIG = SERVICE / "config" / "upb-vpn.ovpn"
NAMES = ("start_vpn.sh", "report_vpn_state.sh")
FIXED = {"start_vpn.sh": {"RUN_DIR": "/run/vpn", "CONFIG": "/etc/openvpn/upb-vpn.ovpn",
                          "HOOK": "/usr/local/bin/report_vpn_state.sh", "CHECK_INTERVAL": "10"},
         "report_vpn_state.sh": {"RUN_DIR": "/run/vpn"}}
# Synthetic values only: a DER-like byte string (first byte 0x30) and an import password.
CERTIFICATE_BYTES = bytes([0x30, 0x82, 0x0A, 0x01]) + bytes((n * 13 + 5) % 256 for n in range(2600))
CERTIFICATE = base64.b64encode(CERTIFICATE_BYTES).decode()
IMPORT_SECRET = "synthetic-vpn-pass $x 'y\" z"
PREFIX = "[upb-sync-vpn]"

STUB = r'''
import json, os, shlex, signal, subprocess, sys, time
NAME = __NAME__
STATE = __STATE__
LOG = __LOG__


def log(entry):
    with open(LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


def state():
    with open(STATE) as f:
        return json.load(f)


def count():
    """The index of this call among the calls of this program (0, 1, …); locked, `openssl` runs twice at once."""
    import fcntl
    with open(STATE + "." + NAME, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        n = len(f.read())
        f.write("x")
    return n


argv = sys.argv[1:]
entry = {"prog": NAME, "argv": argv, "env": dict(os.environ), "pid": os.getpid(), "time": time.time()}
k = count()
entry["k"] = k
current = state()

if NAME == "getent":
    answers = current.get("getent", [["10.98.0.10"]])
    found = answers[min(k, len(answers) - 1)]
    log(entry)
    for address in found:
        for kind in ("STREAM", "DGRAM", "RAW"):
            print(f"{address}      {kind} {argv[-1]}")
    sys.exit(0 if found else 2)

if NAME == "ip":
    log(entry)
    sys.exit(0)

if NAME == "openssl":
    if argv[:1] == ["x509"]:
        entry["stdin"] = sys.stdin.read()
        log(entry)
        sys.exit(current.get("x509", 0))
    if "-passin" in argv:
        source = argv[argv.index("-passin") + 1]
        entry["passin_bytes"] = open(source.removeprefix("file:"), "rb").read().decode() if source.startswith("file:") else None
    log(entry)
    code = current.get("pkcs12", 0)
    if code == 0 and "-out" not in argv:
        print("-----BEGIN CERTIFICATE-----\nc3ludGhldGlj\n-----END CERTIFICATE-----")
    sys.exit(code)

# openvpn
scenarios = current.get("openvpn", [{"exit": 1}])
scenario = scenarios[min(k, len(scenarios) - 1)]
entry["scenario"] = scenario
askpass = argv[argv.index("--askpass") + 1] if "--askpass" in argv else None
pkcs12 = argv[argv.index("--pkcs12") + 1] if "--pkcs12" in argv else None
entry["askpass_bytes"] = open(askpass, "rb").read().decode() if askpass and os.path.exists(askpass) else None
entry["pkcs12_sha256"] = __import__("hashlib").sha256(open(pkcs12, "rb").read()).hexdigest() if pkcs12 and os.path.exists(pkcs12) else None
log(entry)
routes = [argv[i + 1:i + 4] for i, a in enumerate(argv) if a == "--route"]
connected = False


def hook(option, extra):
    if option not in argv:
        return
    env = dict(os.environ)
    for n, (network, netmask, gateway) in enumerate(routes, 1):
        env.update({f"route_network_{n}": network, f"route_netmask_{n}": netmask, f"route_gateway_{n}": "10.99.0.1"})
    env["script_type"] = "route-up" if option == "--route-up" else "route-pre-down"
    subprocess.run(shlex.split(argv[argv.index(option) + 1]) + extra, env=env, check=False)


def down():
    global connected
    if connected:
        hook("--route-pre-down", ["null", "1300", "0", "10.99.0.2", "255.255.255.0", "init"])
        connected = False


def term(signum, frame):
    log({"prog": NAME, "signal": signum, "k": k, "time": time.time()})
    down()
    sys.exit(0)


signal.signal(signal.SIGTERM, term)
signal.signal(signal.SIGINT, term)
if "exit" in scenario:
    sys.exit(scenario["exit"])
if "connect_after" in scenario:
    time.sleep(scenario["connect_after"])
    connected = True
    hook("--route-up", [])
    time.sleep(scenario.get("stay", 3600))
    down()
    if scenario.get("then", "exit") == "exit":
        sys.exit(1)
while True:
    time.sleep(0.05)
'''


def _copy(name, target, values):
    text = (SCRIPTS / name).read_text(encoding="utf-8")
    for key, value in values.items():
        text, n = re.subn(rf"^{key}=.*$", f"{key}={value}", text, flags=re.M)
        assert n == 1, (name, key)
    target.write_text(text, encoding="utf-8")
    target.chmod(0o755)


class Box:
    """Temporary run folder, script copies and stubs; `start` runs start_vpn.sh in the background."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.bin = tmp_path / "bin"
        self.run_dir = tmp_path / "run"
        self.state_file = tmp_path / "state.json"
        self.log = tmp_path / "calls.jsonl"
        self.out = tmp_path / "stderr.txt"
        self.bin.mkdir()
        self.run_dir.mkdir(mode=0o700)
        self.config = tmp_path / "upb-vpn.ovpn"
        self.config.write_text("client\n")
        _copy("start_vpn.sh", self.bin / "start_vpn.sh",
              {"RUN_DIR": self.run_dir, "CONFIG": self.config, "HOOK": self.bin / "report_vpn_state.sh",
               "CHECK_INTERVAL": "1"})
        _copy("report_vpn_state.sh", self.bin / "report_vpn_state.sh", {"RUN_DIR": self.run_dir})
        for name in ("openvpn", "openssl", "getent", "ip"):
            stub = STUB.replace("__NAME__", repr(name)).replace("__STATE__", repr(str(self.state_file))).replace(
                "__LOG__", repr(str(self.log)))
            (self.bin / name).write_text(f"#!{sys.executable} -IS\n{stub}", encoding="utf-8")
            (self.bin / name).chmod(0o755)
        self.write_state()
        self.process = None

    def write_state(self, **values):
        self.state_file.write_text(json.dumps(values))

    def environment(self, certificate=CERTIFICATE, secret=IMPORT_SECRET):
        env = {"PATH": f"{self.bin}:/usr/bin:/bin"}
        if certificate is not None:
            env["VPN_CERTIFICATE"] = certificate
        if secret is not None:
            env["VPN_CERTIFICATE_PASSWORD"] = secret
        return env

    def start(self, *args, certificate=CERTIFICATE, secret=IMPORT_SECRET):
        args = args or ("--first-pause", "1", "--max-pause", "4", "--give-up-after", "100", "vimp.test")
        self.started = time.time()
        with open(self.out, "w") as err:
            self.process = subprocess.Popen([str(self.bin / "start_vpn.sh"), *args], stdin=subprocess.DEVNULL,
                                            stdout=err, stderr=subprocess.STDOUT,
                                            env=self.environment(certificate, secret))
        return self.process

    def lines(self):
        return self.out.read_text().splitlines() if self.out.exists() else []

    def own(self):
        return [line for line in self.lines() if line.startswith(PREFIX)]

    def wait_line(self, text, count=1, timeout=20):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if sum(line == text for line in self.own()) >= count:
                return True
            time.sleep(0.05)
        raise AssertionError(f"not seen {count}x: {text!r}; output: {self.lines()}; calls: "
                             f"{[(c['prog'], c.get('argv', c.get('signal'))) for c in self.calls()]}")

    def calls(self, prog=None):
        """The logged calls; a line a stub is still writing (no newline yet) is left out."""
        text = self.log.read_text() if self.log.exists() else ""
        entries = [json.loads(entry) for entry in text.split("\n")[:-1]]
        return [e for e in entries if prog is None or e.get("prog") == prog]

    def openvpn_runs(self):
        return [c for c in self.calls("openvpn") if "argv" in c]

    def send(self, number):
        self.process.send_signal(number)

    def stop(self, number=signal.SIGTERM, timeout=20):
        self.process.send_signal(number)
        return self.process.wait(timeout=timeout)


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    yield b
    if b.process and b.process.poll() is None:
        b.process.kill()
        b.process.wait()
    for entry in b.calls("openvpn"):
        if "argv" in entry:
            try:
                os.kill(entry["pid"], signal.SIGKILL)
            except ProcessLookupError:
                pass


def line(level, event):
    return f"{PREFIX}[{level}] {event}"


def values_absent(text):
    return IMPORT_SECRET not in text and CERTIFICATE[:12] not in text and CERTIFICATE[-12:] not in text


# VPN11: script style.

def test_script_style_vpn11():
    modes = subprocess.run(["git", "ls-files", "-s", "services/vpn/scripts"], cwd=ROOT, check=True,
                           capture_output=True, text=True).stdout.splitlines()
    assert sorted(entry.split()[3].rsplit("/", 1)[1] for entry in modes) == sorted(NAMES)
    assert all(entry.split()[0] == "100755" for entry in modes)
    for name in NAMES:
        path = SCRIPTS / name
        text = path.read_text(encoding="utf-8")
        assert subprocess.run(["sh", "-n", str(path)]).returncode == 0, name
        assert text.startswith("#!/bin/sh\n"), name
        assert re.search(r"^set -eu$", text, re.M), name
        assert not re.search(r"set -[a-z]*x|set -o xtrace", text), name
        assert "curl" not in text and "wget" not in text, name
        assert os.stat(path).st_mode & 0o777 == 0o755, name


def test_secret_names_only_in_builtin_lines_vpn11():
    """D434: the two values reach only shell builtins (`[`, `printf`, `unset`); `base64` reads them from stdin."""
    allowed = (re.compile(r'\s*\[ -n "\$\{VPN_CERTIFICATE(_PASSWORD)?:-\}" \]( && \[ -n "\$\{VPN_CERTIFICATE_PASSWORD:-\}" \])?'
                          r' \|\| return 1'),
               re.compile(r"\s*printf '%s' \"\$VPN_CERTIFICATE_PASSWORD\" >\"\$PASSWORD_FILE\""),
               re.compile(r"\s*printf '%s' \"\$VPN_CERTIFICATE\" \| base64 -d >\"\$CERTIFICATE_FILE\""),
               re.compile(r"\s*unset VPN_CERTIFICATE VPN_CERTIFICATE_PASSWORD"))
    for name in NAMES:
        for number, text in enumerate((SCRIPTS / name).read_text(encoding="utf-8").splitlines(), 1):
            if "VPN_CERTIFICATE" in text and not text.lstrip().startswith("#"):
                assert any(p.fullmatch(text) for p in allowed), (name, number, text)
    assert "VPN_CERTIFICATE" not in (SCRIPTS / "report_vpn_state.sh").read_text(encoding="utf-8")


def test_fixed_lines_are_the_production_values_vpn11():
    for name, values in FIXED.items():
        text = (SCRIPTS / name).read_text(encoding="utf-8")
        for key, value in values.items():
            assert re.findall(rf"^{key}=(.*)$", text, re.M) == [value], (name, key)


# VPN6: credentials and the check without network (D434, D435 (5)).

@pytest.mark.parametrize("certificate, secret", [("", ""), (None, None), (CERTIFICATE, ""), ("", IMPORT_SECRET)])
def test_missing_values_halt_without_openvpn_vpn6(box, certificate, secret):
    box.start(certificate=certificate, secret=secret)
    assert box.wait_line(line("ERROR", "vpn_halted reason=credentials_missing"))
    time.sleep(1.5)
    assert box.own() == [line("INFO", "vpn_starting"), line("ERROR", "vpn_halted reason=credentials_missing")]
    assert box.calls() == []
    assert box.stop() == 143


@pytest.mark.parametrize("state, reason", [({"pkcs12": 1}, "certificate_invalid"), ({"x509": 1}, "certificate_expired")])
def test_unusable_certificate_halts_without_openvpn_vpn6(box, state, reason):
    box.write_state(**state)
    box.start()
    assert box.wait_line(line("ERROR", f"vpn_halted reason={reason}"))
    time.sleep(1.5)
    assert box.own() == [line("INFO", "vpn_starting"), line("ERROR", f"vpn_halted reason={reason}")]
    assert box.calls("openvpn") == [] and box.calls("getent") == []
    assert box.stop() == 143


def test_files_written_with_the_exact_bytes_and_mode_0600_vpn6(box):
    box.write_state(openvpn=[{"connect_after": 0.2}])
    box.start()
    assert box.wait_line(line("INFO", "vpn_connected routes=1"))
    for name, expected in (("certificate.p12", CERTIFICATE_BYTES), ("certificate-password", IMPORT_SECRET.encode())):
        path = box.run_dir / name
        assert path.read_bytes() == expected, name
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, name
    (run,) = box.openvpn_runs()
    assert run["askpass_bytes"] == IMPORT_SECRET and run["pkcs12_sha256"] == hashlib.sha256(CERTIFICATE_BYTES).hexdigest()
    assert box.stop() == 143


def test_check_reads_the_password_only_from_the_file_vpn6(box):
    box.write_state(openvpn=[{"connect_after": 0.2}])
    box.start()
    assert box.wait_line(line("INFO", "vpn_connected routes=1"))
    pkcs12 = [c for c in box.calls("openssl") if c["argv"][:1] == ["pkcs12"]]
    assert pkcs12 and all(c["passin_bytes"] == IMPORT_SECRET for c in pkcs12)
    for call in pkcs12:
        assert call["argv"][call["argv"].index("-passin") + 1] == f"file:{box.run_dir}/certificate-password"
        assert call["argv"][call["argv"].index("-in") + 1] == f"{box.run_dir}/certificate.p12"
        assert "-legacy" in call["argv"] and "-nokeys" in call["argv"]  # P9: legacy .p12 as well
    assert any(c["argv"][:1] == ["x509"] and "-checkend" in c["argv"] for c in box.calls("openssl"))
    assert box.stop() == 143


def test_no_value_in_arguments_environment_or_output_vpn6(box):
    box.write_state(openvpn=[{"connect_after": 0.2, "stay": 0.5}, {"exit": 1}])
    box.start()
    assert box.wait_line(line("WARN", "vpn_round_failed pause=1"))
    assert box.stop() == 143
    calls = box.calls()
    assert {c["prog"] for c in calls} >= {"openssl", "openvpn", "getent"}
    for call in calls:
        if "argv" in call:
            assert values_absent(" ".join(call["argv"])), call["prog"]
            assert not {"VPN_CERTIFICATE", "VPN_CERTIFICATE_PASSWORD"} & set(call["env"]), call["prog"]
            assert values_absent(json.dumps(call["env"])), call["prog"]
    assert values_absent(box.out.read_text())


# VPN7: routes (D431, D435 (1), D440).

def test_openvpn_call_with_host_routes_and_hooks_vpn7(box):
    box.write_state(getent=[["10.98.0.10", "10.98.0.11"]], openvpn=[{"connect_after": 0.2}])
    box.start()
    assert box.wait_line(line("INFO", "vpn_connected routes=2"))
    (run,) = box.openvpn_runs()
    argv = run["argv"]
    assert argv[argv.index("--config") + 1] == str(box.config)
    assert argv[argv.index("--pkcs12") + 1] == f"{box.run_dir}/certificate.p12"
    assert argv[argv.index("--askpass") + 1] == f"{box.run_dir}/certificate-password"
    assert argv[argv.index("--script-security") + 1] == "2"
    # OpenVPN needs the path of the hook, it does not search the PATH (Docker acceptance)
    assert argv[argv.index("--route-up") + 1] == f"{box.bin}/report_vpn_state.sh up"
    assert argv[argv.index("--route-pre-down") + 1] == f"{box.bin}/report_vpn_state.sh down"
    assert argv[argv.index("--providers") + 1:argv.index("--providers") + 3] == ["legacy", "default"]  # P9
    assert "--suppress-timestamps" in argv
    assert argv[argv.index("--tmp-dir") + 1] == str(box.run_dir)  # read-only root file system (Docker acceptance)
    assert [argv[i + 1:i + 4] for i, a in enumerate(argv) if a == "--route"] == [
        ["10.98.0.10", "255.255.255.255", "vpn_gateway"], ["10.98.0.11", "255.255.255.255", "vpn_gateway"]]
    assert [c["argv"] for c in box.calls("getent")] == [["ahostsv4", "vimp.test"]]
    assert box.calls("ip") == []  # no unreachable, blackhole or prohibit routes (D440)
    assert box.stop() == 143


def test_addresses_resolved_anew_each_round_vpn7(box):
    box.write_state(getent=[["10.98.0.10"], ["10.98.0.20", "10.98.0.10"]],
                    openvpn=[{"connect_after": 0.1, "stay": 0.3}, {"connect_after": 0.1}])
    box.start()
    assert box.wait_line(line("INFO", "vpn_connected routes=2"))
    runs = box.openvpn_runs()
    assert [[r["argv"][i + 1] for i, a in enumerate(r["argv"]) if a == "--route"] for r in runs] == [
        ["10.98.0.10"], ["10.98.0.10", "10.98.0.20"]]
    assert len(box.calls("getent")) == 2
    assert box.stop() == 143


def test_without_an_address_the_round_fails_without_openvpn_vpn7(box):
    box.write_state(getent=[[]])
    box.start()
    assert box.wait_line(line("WARN", "vpn_round_failed pause=1"))
    assert box.openvpn_runs() == [] and len(box.calls("getent")) >= 1
    assert box.stop() == 143


def test_every_host_of_the_call_is_resolved_vpn7(box):
    box.write_state(getent=[["10.98.0.10"]], openvpn=[{"connect_after": 0.1}])
    box.start("--first-pause", "1", "--max-pause", "4", "--give-up-after", "100", "vimp.test", "other.test")
    assert box.wait_line(line("INFO", "vpn_connected routes=1"))
    assert [c["argv"] for c in box.calls("getent")] == [["ahostsv4", "vimp.test"], ["ahostsv4", "other.test"]]
    assert box.stop() == 143


# VPN8: rounds, pauses, deadline, halt and signals (D435).

def test_pauses_double_up_to_the_maximum_vpn8(box):
    box.start("--first-pause", "1", "--max-pause", "2", "--give-up-after", "100", "vimp.test")
    assert box.wait_line(line("WARN", "vpn_round_failed pause=2"), count=2, timeout=30)
    failed = [entry for entry in box.own() if "vpn_round_failed" in entry]
    assert failed[:3] == [line("WARN", f"vpn_round_failed pause={p}") for p in (1, 2, 2)]
    assert box.own()[0] == line("INFO", "vpn_starting")
    assert len(box.openvpn_runs()) >= 3
    assert box.stop() == 143


def test_a_connection_resets_the_pause_and_the_next_round_follows_at_once_vpn8(box):
    box.write_state(openvpn=[{"exit": 1}, {"exit": 1}, {"connect_after": 0.1, "stay": 0.3}, {"exit": 1}])
    box.start("--first-pause", "1", "--max-pause", "8", "--give-up-after", "100", "vimp.test")
    assert box.wait_line(line("WARN", "vpn_round_failed pause=1"), count=2, timeout=30)
    own = box.own()
    assert own == [line("INFO", "vpn_starting"), line("WARN", "vpn_round_failed pause=1"),
                   line("WARN", "vpn_round_failed pause=2"), line("INFO", "vpn_connected routes=1"),
                   line("WARN", "vpn_disconnected"), line("WARN", "vpn_round_failed pause=1")]
    runs = box.openvpn_runs()
    assert runs[3]["time"] - runs[2]["time"] < 2.5  # next round at once after a connected one
    assert box.stop() == 143


def test_halt_while_openvpn_still_tries_and_never_connected_vpn8(box):
    box.write_state(openvpn=[{"run": True}])
    box.start("--first-pause", "1", "--max-pause", "4", "--give-up-after", "2", "vimp.test")
    assert box.wait_line(line("ERROR", "vpn_halted reason=no_connection"), timeout=15)
    elapsed = time.time() - box.started
    assert 1 <= elapsed < 5, elapsed  # whole seconds of `date +%s`: the deadline may pass after 1.x s
    assert [c["signal"] for c in box.calls("openvpn") if "signal" in c] == [signal.SIGTERM]
    time.sleep(2.5)
    assert len(box.openvpn_runs()) == 1 and box.own()[-1] == line("ERROR", "vpn_halted reason=no_connection")
    assert box.stop() == 143


def test_halt_during_a_pause_vpn8(box):
    box.start("--first-pause", "30", "--max-pause", "60", "--give-up-after", "4", "vimp.test")
    assert box.wait_line(line("ERROR", "vpn_halted reason=no_connection"), timeout=15)
    assert 3 <= time.time() - box.started < 7
    assert box.own() == [line("INFO", "vpn_starting"), line("WARN", "vpn_round_failed pause=30"),
                         line("ERROR", "vpn_halted reason=no_connection")]
    assert len(box.openvpn_runs()) == 1
    assert box.stop() == 143


def test_deadline_counts_from_the_loss_not_from_the_start_vpn8(box):
    """A connection that stood longer than the deadline does not halt at once after its loss (anchor = lost-at)."""
    box.write_state(openvpn=[{"connect_after": 0.1, "stay": 4, "then": "wait"}])
    box.start("--first-pause", "1", "--max-pause", "4", "--give-up-after", "2", "vimp.test")
    assert box.wait_line(line("WARN", "vpn_disconnected"), timeout=15)
    lost_at = int((box.run_dir / "lost-at").read_text())
    assert box.wait_line(line("ERROR", "vpn_halted reason=no_connection"), timeout=15)
    halted = time.time()
    assert 2 <= halted - lost_at < 5, halted - lost_at
    assert line("ERROR", "vpn_halted reason=no_connection") not in box.own()[:3]
    assert [c["signal"] for c in box.calls("openvpn") if "signal" in c] == [signal.SIGTERM]
    assert len(box.openvpn_runs()) == 1
    assert box.stop() == 143


def test_after_a_connected_round_the_deadline_starts_at_the_loss_vpn8(box):
    box.write_state(openvpn=[{"connect_after": 0.1, "stay": 4}, {"exit": 1}])
    box.start("--first-pause", "30", "--max-pause", "60", "--give-up-after", "5", "vimp.test")
    assert box.wait_line(line("ERROR", "vpn_halted reason=no_connection"), timeout=20)
    lost_at = int((box.run_dir / "lost-at").read_text())
    assert 5 <= time.time() - lost_at < 8
    assert box.own() == [line("INFO", "vpn_starting"), line("INFO", "vpn_connected routes=1"),
                         line("WARN", "vpn_disconnected"), line("WARN", "vpn_round_failed pause=30"),
                         line("ERROR", "vpn_halted reason=no_connection")]
    assert box.stop() == 143


def test_hup_ends_a_pause_vpn8(box):
    box.start("--first-pause", "60", "--max-pause", "60", "--give-up-after", "600", "vimp.test")
    assert box.wait_line(line("WARN", "vpn_round_failed pause=60"))
    box.send(signal.SIGHUP)
    assert box.wait_line(line("INFO", "vpn_retry_requested"), timeout=5)
    assert box.wait_line(line("WARN", "vpn_round_failed pause=60"), count=2, timeout=5)
    assert len(box.openvpn_runs()) == 2
    assert box.stop() == 143


def test_hup_ends_a_halt_and_restarts_the_deadline_vpn8(box):
    box.start("--first-pause", "60", "--max-pause", "60", "--give-up-after", "2", "vimp.test")
    assert box.wait_line(line("ERROR", "vpn_halted reason=no_connection"), timeout=15)
    box.write_state(openvpn=[{"exit": 1}, {"connect_after": 0.1}])
    box.send(signal.SIGHUP)
    assert box.wait_line(line("INFO", "vpn_retry_requested"), timeout=5)
    assert box.wait_line(line("INFO", "vpn_connected routes=1"), timeout=10)
    assert len(box.openvpn_runs()) == 2 and box.own().count(line("ERROR", "vpn_halted reason=no_connection")) == 1
    assert box.stop() == 143


def test_hup_after_a_credential_halt_checks_again_vpn8(box):
    box.write_state(pkcs12=1)
    box.start()
    assert box.wait_line(line("ERROR", "vpn_halted reason=certificate_invalid"))
    box.write_state(openvpn=[{"connect_after": 0.1}])
    box.send(signal.SIGHUP)
    assert box.wait_line(line("INFO", "vpn_connected routes=1"), timeout=10)
    assert box.own()[:4] == [line("INFO", "vpn_starting"), line("ERROR", "vpn_halted reason=certificate_invalid"),
                             line("INFO", "vpn_retry_requested"), line("INFO", "vpn_connected routes=1")]
    assert box.stop() == 143


def test_hup_while_openvpn_runs_has_no_effect_vpn8(box):
    box.write_state(openvpn=[{"connect_after": 0.1}])
    box.start()
    assert box.wait_line(line("INFO", "vpn_connected routes=1"))
    box.send(signal.SIGHUP)
    time.sleep(2.5)
    assert line("INFO", "vpn_retry_requested") not in box.own()
    assert len(box.openvpn_runs()) == 1 and not [c for c in box.calls("openvpn") if "signal" in c]
    assert (box.run_dir / "connected").exists()
    assert box.stop() == 143


@pytest.mark.parametrize("number, code", [(signal.SIGTERM, 143), (signal.SIGINT, 130)])
def test_term_and_int_stop_openvpn_vpn8(box, number, code):
    box.write_state(openvpn=[{"connect_after": 0.1}])
    box.start()
    assert box.wait_line(line("INFO", "vpn_connected routes=1"))
    assert box.stop(number) == code
    assert [c["signal"] for c in box.calls("openvpn") if "signal" in c] == [signal.SIGTERM]
    run = box.openvpn_runs()[0]
    with pytest.raises(ProcessLookupError):
        os.kill(run["pid"], 0)
    assert box.own()[-1] == line("WARN", "vpn_disconnected")


@pytest.mark.parametrize("number, code", [(signal.SIGTERM, 143), (signal.SIGINT, 130)])
def test_term_and_int_end_a_pause_vpn8(box, number, code):
    box.start("--first-pause", "60", "--max-pause", "60", "--give-up-after", "600", "vimp.test")
    assert box.wait_line(line("WARN", "vpn_round_failed pause=60"))
    begin = time.monotonic()
    assert box.stop(number) == code
    assert time.monotonic() - begin < 3


@pytest.mark.parametrize("args", [
    (), ("vimp.test",), ("--first-pause", "1", "--max-pause", "4", "--give-up-after", "100"),
    ("--first-pause", "x", "--max-pause", "4", "--give-up-after", "100", "vimp.test"),
    ("--first-pause", "0", "--max-pause", "4", "--give-up-after", "100", "vimp.test"),
    ("--first-pause", "01", "--max-pause", "4", "--give-up-after", "100", "vimp.test"),
    ("--first-pause", "8", "--max-pause", "4", "--give-up-after", "100", "vimp.test"),
    ("--first-pause", "1", "--max-pause", "4", "--give-up-after", "100", "--other", "vimp.test"),
    ("--first-pause", "1", "--max-pause", "4", "--give-up-after", "100", "vimp.test", "bad host"),
    ("--first-pause", "1", "--max-pause", "4", "--give-up-after", "100", "-x.test"),
    ("--first-pause", "1", "--max-pause", "4", "--give-up-after"),
    ("--first-pause", "1", "--first-pause", "1", "--max-pause", "4", "--give-up-after", "100", "vimp.test"),
])
def test_invalid_call_exit_4_vpn8(box, args):
    box.start(*args) if args else None
    if not args:
        with open(box.out, "w") as err:
            box.process = subprocess.Popen([str(box.bin / "start_vpn.sh")], stdout=err, stderr=subprocess.STDOUT,
                                           env=box.environment())
    assert box.process.wait(timeout=10) == 4
    assert box.lines() == [line("ERROR", "vpn_invalid_call")]
    assert box.calls() == []


# VPN9: the OpenVPN hook (D435, D436).

def _hook(box, *args, routes=()):
    env = {"PATH": f"{box.bin}:/usr/bin:/bin"}
    for n, network in enumerate(routes, 1):
        env[f"route_network_{n}"] = network
    return subprocess.run([str(box.bin / "report_vpn_state.sh"), *args], env=env, capture_output=True, text=True,
                          timeout=10)


def test_hook_up_sets_both_markers_vpn9(box):
    result = _hook(box, "up", routes=("10.98.0.10", "10.98.0.11"))
    assert result.returncode == 0 and result.stdout == ""
    assert result.stderr == line("INFO", "vpn_connected routes=2") + "\n"
    assert (box.run_dir / "connected").is_file() and (box.run_dir / "connected-once").is_file()
    assert _hook(box, "up").stderr == line("INFO", "vpn_connected routes=0") + "\n"


def test_hook_down_removes_the_marker_and_writes_the_time_vpn9(box):
    _hook(box, "up", routes=("10.98.0.10",))
    before = int(time.time())
    result = _hook(box, "down", "null", "1300", "0", "10.99.0.2", "255.255.255.0", "init")  # P8: appended arguments
    assert result.returncode == 0 and result.stderr == line("WARN", "vpn_disconnected") + "\n"
    assert not (box.run_dir / "connected").exists() and (box.run_dir / "connected-once").exists()
    assert before <= int((box.run_dir / "lost-at").read_text()) <= int(time.time())
    for name in ("connected-once", "lost-at"):
        assert stat.S_IMODE((box.run_dir / name).stat().st_mode) == 0o600, name


@pytest.mark.parametrize("args", [(), ("sideways",), ("UP",)])
def test_hook_unknown_argument_exit_4_vpn9(box, args):
    result = _hook(box, *args)
    assert result.returncode == 4 and result.stderr == line("ERROR", "vpn_invalid_call") + "\n"
    assert list(box.run_dir.iterdir()) == []


# VPN10: the configuration is the university file 4.2 with exactly the deviations of plan §5.1 (D431, D437).

UNIVERSITY_SHA256 = "8931ee0f147c0945f4ed6bbde9dad614a3c0d11d6e8b58b9c0f7a98d01e7e02f"  # Config Version 4.2, 2025-12-03
ADDITIONS = ["route-nopull", "connect-retry 60 600", "connect-retry-max 3"]


def _university(text):
    """Undo the deviations: drop the own head and tail, activate both lines, verb 3."""
    lines = text.splitlines(keepends=True)
    start = lines.index("#" * 80 + "\n")
    end = lines.index("</ca>\n") + 1
    body = "".join(lines[start:end])
    body = body.replace("\n# redirect-gateway def1 ipv6\n", "\nredirect-gateway def1 ipv6\n", 1)
    body = body.replace("\n# pkcs12 Network_Certificate.p12\n", "\npkcs12 Network_Certificate.p12\n", 1)
    return body.replace("\nverb 1\n", "\nverb 3\n", 1), lines[:start], lines[end:]


def test_configuration_is_the_university_file_with_the_listed_changes_vpn10():
    text = CONFIG.read_text(encoding="utf-8")
    body, head, tail = _university(text)
    assert hashlib.sha256(body.encode()).hexdigest() == UNIVERSITY_SHA256
    assert all(entry.startswith("#") for entry in head) and head
    assert [entry.strip() for entry in tail if entry.strip() and not entry.startswith("#")] == ADDITIONS


def test_configuration_has_one_remote_and_no_forbidden_option_vpn10():
    active = [entry.split()[0] for entry in CONFIG.read_text(encoding="utf-8").splitlines()
              if entry.strip() and not entry.startswith("#")]
    text = CONFIG.read_text(encoding="utf-8")
    assert re.findall(r"^remote .*$", text, re.M) == ["remote vpn.uni-paderborn.de 1194 udp"]
    for option in ("redirect-gateway", "auth-user-pass", "up", "down", "dhcp-option", "pkcs12", "route-up",
                   "script-security", "management", "log", "status"):
        assert option not in active, option
    assert active.count("verb") == 1 and re.findall(r"^verb .*$", text, re.M) == ["verb 1"]
