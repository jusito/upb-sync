"""VPN6–VPN11 (plan vpn §4, §5, §10; D431, D434–D437) and plan vpn-usability (D510–D512): the scripts and the
configuration of the service vpn.

The tests run copies of the scripts in which only the fixed lines at the top (paths, check interval, log limits) point
to temporary folders and a 1-second check (plan §10). Stubs `openvpn`, `getent` and `ip` in the PATH log every call
with its arguments and environment; the stub `openssl` logs its call and then runs the real `openssl` on synthetic
files of `helpers.vpn_certificates`. `base64`, `date`, `sleep` and the other tools are the real programs. The
`openvpn` stub plays scenarios: exit at once, connect after a while and run the hooks as OpenVPN does (`route-up` without, and
`route-pre-down` with the appended arguments of probe P8), stay connected, lose the connection, or run until TERM.
"""

import base64
import hashlib
import json
import os
import re
import shutil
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
NAMES = ("start_vpn.sh", "report_vpn_state.sh", "log_vpn_event.sh", "prepare_vpn_logs.sh")
LOG = "/usr/local/bin/log_vpn_event.sh"
FIXED = {"start_vpn.sh": {"RUN_DIR": "/run/vpn", "CONFIG": "/etc/openvpn/upb-vpn.ovpn",
                          "HOOK": "/usr/local/bin/report_vpn_state.sh", "LOG": LOG, "CHECK_INTERVAL": "10"},
         "report_vpn_state.sh": {"RUN_DIR": "/run/vpn", "LOG": LOG},
         "log_vpn_event.sh": {"LOG_DIR": "/srv/upb-sync/logs/vpn", "RUN_DIR": "/run/vpn", "LIMIT": "4194304",
                              "KEEP_DAYS": "14"},
         "prepare_vpn_logs.sh": {"LOG_DIR": "/srv/upb-sync/logs/vpn"}}
# Synthetic values only: the test PKI of helpers.vpn_certificates with this import password.
IMPORT_SECRET = "synthetic-vpn-pass $x 'y\" z"
OPENSSL = shutil.which("openssl")
PREFIX = "[upb-sync-vpn]"
STAMP = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"


def _pki():
    from helpers import vpn_certificates
    folder = Path(__import__("tempfile").mkdtemp(prefix="upb-vpn-pki-"))
    try:
        return vpn_certificates.make(folder, IMPORT_SECRET) if OPENSSL else {}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


PKI = _pki()
CERTIFICATE_BYTES = PKI.get("modern.p12", b"")
CERTIFICATE = base64.b64encode(CERTIFICATE_BYTES).decode()
pytestmark = pytest.mark.skipif(not OPENSSL, reason="openssl not available")


def b64(name):
    return base64.b64encode(PKI[name]).decode()

STUB = r'''
import json, os, shlex, signal, subprocess, sys, time
NAME = __NAME__
STATE = __STATE__
LOG = __LOG__
REAL_OPENSSL = __OPENSSL__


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
    if "-passin" in argv:
        source = argv[argv.index("-passin") + 1]
        entry["passin_bytes"] = open(source.removeprefix("file:"), "rb").read().decode() if source.startswith("file:") else None
    log(entry)
    os.execv(REAL_OPENSSL, ["openssl", *argv])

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
        self.logs = tmp_path / "logs" / "vpn"
        self.bin.mkdir()
        self.run_dir.mkdir(mode=0o700)
        self.logs.mkdir(parents=True)
        self.config = tmp_path / "upb-vpn.ovpn"
        self.config.write_text("client\n")
        logger = self.bin / "log_vpn_event.sh"
        _copy("start_vpn.sh", self.bin / "start_vpn.sh",
              {"RUN_DIR": self.run_dir, "CONFIG": self.config, "HOOK": self.bin / "report_vpn_state.sh",
               "LOG": logger, "CHECK_INTERVAL": "1"})
        _copy("report_vpn_state.sh", self.bin / "report_vpn_state.sh", {"RUN_DIR": self.run_dir, "LOG": logger})
        self.logger(LIMIT="4194304")
        _copy("prepare_vpn_logs.sh", self.bin / "prepare_vpn_logs.sh", {"LOG_DIR": self.logs})
        for name in ("openvpn", "openssl", "getent", "ip"):
            stub = STUB.replace("__NAME__", repr(name)).replace("__STATE__", repr(str(self.state_file))).replace(
                "__LOG__", repr(str(self.log))).replace("__OPENSSL__", repr(OPENSSL))
            (self.bin / name).write_text(f"#!{sys.executable} -IS\n{stub}", encoding="utf-8")
            (self.bin / name).chmod(0o755)
        self.write_state()
        self.process = None

    def logger(self, **values):
        _copy("log_vpn_event.sh", self.bin / "log_vpn_event.sh",
              {"LOG_DIR": self.logs, "RUN_DIR": self.run_dir, "LIMIT": "4194304", "KEEP_DAYS": "14", **values})

    def write_state(self, **values):
        self.state_file.write_text(json.dumps(values))

    def log_files(self):
        return sorted(path.name for path in self.logs.iterdir())

    def file_lines(self):
        """The own lines of the log file of today (UTC) without their time stamp."""
        path = self.logs / f"console-{time.strftime('%Y-%m-%d', time.gmtime())}.log"
        lines = path.read_text().splitlines() if path.exists() else []
        own = STAMP + r" \[upb-sync-vpn\]\[(INFO|WARN|ERROR)\] [a-z0-9_= ]+"
        assert all(re.fullmatch(own, entry) for entry in lines), lines
        return [entry.split(" ", 1)[1] for entry in lines]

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
    return IMPORT_SECRET not in text and CERTIFICATE[:12] not in text and CERTIFICATE[-12:] not in text \
        and "PRIVATE KEY" not in text and "BEGIN CERTIFICATE" not in text


# VPN11: script style.

def test_script_style_vpn11():
    modes = subprocess.run(["git", "ls-files", "-s", "services/vpn/scripts"], cwd=ROOT, check=True,
                           capture_output=True, text=True).stdout.splitlines()
    assert sorted(entry.split()[3].rsplit("/", 1)[1] for entry in modes) == sorted(NAMES)  # also log and prepare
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
    """D434, D511: the two values reach only shell builtins (`[`, `printf`, `unset`) and go into files before any child
    process starts (VU-R3); everything after that, `tr` for the whitespace as well, reads files."""
    allowed = (re.compile(r'\s*\[ -n "\$\{VPN_CERTIFICATE:-\}" \] \|\| return 1'),
               re.compile(r"\s*printf '%s' \"\$\{VPN_CERTIFICATE_PASSWORD:-\}\" >\"\$PASSWORD_FILE\""),
               re.compile(r"\s*printf '%s' \"\$VPN_CERTIFICATE\" >\"\$VALUE_FILE\""),
               re.compile(r"\s*unset VPN_CERTIFICATE VPN_CERTIFICATE_PASSWORD"))
    for name in NAMES:
        for number, text in enumerate((SCRIPTS / name).read_text(encoding="utf-8").splitlines(), 1):
            if "VPN_CERTIFICATE" in text and not text.lstrip().startswith("#"):
                assert any(p.fullmatch(text) for p in allowed), (name, number, text)
    for name in NAMES[1:]:
        assert "VPN_CERTIFICATE" not in (SCRIPTS / name).read_text(encoding="utf-8"), name


def test_fixed_lines_are_the_production_values_vpn11():
    for name, values in FIXED.items():
        text = (SCRIPTS / name).read_text(encoding="utf-8")
        for key, value in values.items():
            assert re.findall(rf"^{key}=(.*)$", text, re.M) == [value], (name, key)


# VPN6: credentials and the check without network (D434, D435 (5)); input forms and reasons (D511, D512).

@pytest.mark.parametrize("certificate, secret", [("", ""), (None, None), ("", IMPORT_SECRET), (None, IMPORT_SECRET)])
def test_missing_certificate_halts_without_openvpn_vpn6(box, certificate, secret):
    box.start(certificate=certificate, secret=secret)
    assert box.wait_line(line("ERROR", "vpn_halted reason=credentials_missing"))
    time.sleep(1.5)
    assert box.own() == [line("INFO", "vpn_starting"), line("ERROR", "vpn_halted reason=credentials_missing")]
    assert box.calls() == []
    assert box.stop() == 143


def _halts(box, reason, certificate, secret=IMPORT_SECRET):
    box.start(certificate=certificate, secret=secret)
    assert box.wait_line(line("ERROR", f"vpn_halted reason={reason}"))
    time.sleep(1.5)
    assert box.own() == [line("INFO", "vpn_starting"), line("ERROR", f"vpn_halted reason={reason}")]
    assert box.calls("openvpn") == [] and box.calls("getent") == []
    assert box.file_lines() == box.own()  # D510: the same lines in logs/vpn/
    assert values_absent(box.out.read_text())
    assert sorted(p.name for p in box.run_dir.iterdir()) in ([], ["certificate-password"], ["certificate-password",
                                                                                          "certificate.p12"])
    assert box.stop() == 143


@pytest.mark.parametrize("certificate, secret, reason", [
    ("modern.p12", "", "credentials_missing"),
    ("encrypted.pem", "", "credentials_missing"),
    ("traditional.pem", "", "credentials_missing"),
    ("modern.p12", "synthetic-vpn-pass $x 'y\" ", "certificate_password_wrong"),  # a `$` swallowed by Compose
    ("legacy.p12", "other-synthetic", "certificate_password_wrong"),
    ("encrypted.pem", "other-synthetic", "certificate_password_wrong"),
    ("traditional.pem", "other-synthetic", "certificate_password_wrong"),
    ("certonly.p12", IMPORT_SECRET, "certificate_key_missing"),
    ("certonly.pem", IMPORT_SECRET, "certificate_key_missing"),
    ("mismatch.pem", IMPORT_SECRET, "certificate_key_missing"),
    ("keyonly.pem", IMPORT_SECRET, "certificate_format_unknown"),
    ("client.der", IMPORT_SECRET, "certificate_format_unknown"),
    ("garbage", IMPORT_SECRET, "certificate_format_unknown"),
    ("expired.p12", IMPORT_SECRET, "certificate_expired"),
    ("expired.pem", IMPORT_SECRET, "certificate_expired"),
])
def test_unusable_certificate_halts_with_its_reason_d512(box, certificate, secret, reason):
    _halts(box, reason, b64(certificate), secret)


@pytest.mark.parametrize("value", ["synthetic-not-base64!", "-----BEGIN CERTIFICATE-----", "MIIB*AAA", "ü"])
def test_not_base64_halts_d512(box, value):
    _halts(box, "certificate_not_base64", value)


@pytest.mark.parametrize("cut", [76, 1000, 8])
def test_cut_off_value_halts_d512(box, cut):
    """Unquoted in the .env, Compose keeps only the first line of a wrapped value (GNU base64: 76 characters)."""
    _halts(box, "certificate_truncated", CERTIFICATE[:cut])


def _wrapped(value, width, end="\n"):
    return end.join(value[i:i + width] for i in range(0, len(value), width)) + end


@pytest.mark.parametrize("certificate, secret, form", [
    ("modern.p12", IMPORT_SECRET, "one line"),
    ("legacy.p12", IMPORT_SECRET, "one line"),
    ("modern.p12", IMPORT_SECRET, "GNU base64"),
    ("legacy.p12", IMPORT_SECRET, "openssl base64"),
    ("modern.p12", IMPORT_SECRET, "CRLF and spaces"),
    ("plain.pem", "", "one line"),
    ("plain.pem", IMPORT_SECRET, "GNU base64"),
    ("encrypted.pem", IMPORT_SECRET, "one line"),
    ("traditional.pem", IMPORT_SECRET, "openssl base64"),
])
def test_every_input_form_connects_d511(box, certificate, secret, form):
    value = b64(certificate)
    value = {"one line": value, "GNU base64": _wrapped(value, 76), "openssl base64": _wrapped(value, 64),
             "CRLF and spaces": "  " + _wrapped(value, 60, " \r\n")}[form]
    box.write_state(openvpn=[{"connect_after": 0.2}])
    box.start(certificate=value, secret=secret)
    assert box.wait_line(line("INFO", "vpn_connected routes=1"))
    (run,) = box.openvpn_runs()
    assert run["pkcs12_sha256"] == hashlib.sha256((box.run_dir / "certificate.p12").read_bytes()).hexdigest()
    assert sorted(p.name for p in box.run_dir.iterdir()) == [
        "certificate-password", "certificate.p12", "connected", "connected-once"]
    # The .p12 for OpenVPN opens with the password file it gets and holds the client certificate and its key.
    opened = subprocess.run([OPENSSL, "pkcs12", "-legacy", "-in", str(box.run_dir / "certificate.p12"), "-passin",
                             f"file:{box.run_dir / 'certificate-password'}", "-nokeys", "-clcerts"],
                            capture_output=True, text=True)
    assert opened.returncode == 0
    subject = subprocess.run([OPENSSL, "x509", "-noout", "-subject"], input=opened.stdout, capture_output=True,
                             text=True).stdout
    assert "synthetic-client" in subject
    if certificate.endswith(".pem"):
        assert re.fullmatch(r"[0-9a-f]{64}\n?", run["askpass_bytes"])  # a fresh password, not the import password
    else:
        assert run["askpass_bytes"] == secret and (box.run_dir / "certificate.p12").read_bytes() == PKI[certificate]
    assert values_absent(box.out.read_text()) and values_absent("\n".join(box.file_lines()))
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
        assert call["argv"][call["argv"].index("-in") + 1] in (f"{box.run_dir}/certificate.p12",
                                                              f"{box.run_dir}/certificate.input")
        assert "-legacy" in call["argv"]  # P9: legacy .p12 as well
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



SPY = """#!/bin/sh
# Records each call by name; a call whose environment still holds one of the two values also goes to the leak file.
name=${0##*/}
if [ -n "${VPN_CERTIFICATE+x}${VPN_CERTIFICATE_PASSWORD+x}" ]; then printf '%s\\n' "$name" >>__LEAKS__; fi
printf '%s\\n' "$name" >>__CALLS__
for folder in /usr/bin /bin; do
    [ ! -x "$folder/$name" ] || exec "$folder/$name" "$@"
done
exit 127
"""


def _spy(box):
    """Every program of /usr/bin and /bin, and the log helper, behind a wrapper that notes whether its environment still
    holds VPN_CERTIFICATE or VPN_CERTIFICATE_PASSWORD (review round 1, VU-R3); the stubs stay first in the PATH."""
    spy, calls, leaks = box.tmp / "spy", box.tmp / "spy-calls.txt", box.tmp / "spy-leaks.txt"
    spy.mkdir()
    wrapper = spy / ".wrapper"
    wrapper.write_text(SPY.replace("__LEAKS__", str(leaks)).replace("__CALLS__", str(calls)))
    wrapper.chmod(0o755)
    for folder in (Path("/usr/bin"), Path("/bin")):
        for program in folder.iterdir():
            if not (spy / program.name).exists() and not (box.bin / program.name).exists():
                (spy / program.name).symlink_to(wrapper)
    logger = spy / "log_vpn_event.sh"
    logger.write_text(SPY.replace("__LEAKS__", str(leaks)).replace("__CALLS__", str(calls)).replace(
        'for folder in /usr/bin /bin; do\n    [ ! -x "$folder/$name" ] || exec "$folder/$name" "$@"\ndone\nexit 127',
        f'exec {box.bin / "log_vpn_event.sh"} "$@"'))
    logger.chmod(0o755)
    _copy("start_vpn.sh", box.bin / "start_vpn.sh",
          {"RUN_DIR": box.run_dir, "CONFIG": box.config, "HOOK": box.bin / "report_vpn_state.sh", "LOG": logger,
           "CHECK_INTERVAL": "1"})
    box.environment = lambda certificate=CERTIFICATE, secret=IMPORT_SECRET: {
        **Box.environment(box, certificate, secret), "PATH": f"{box.bin}:{spy}:/usr/bin:/bin"}
    return calls, leaks


INVALID = ("--first-pause", "1", "--max-pause", "4", "--give-up-after", "100", "-x.test")


@pytest.mark.parametrize("certificate, secret, args, end", [
    ("modern.p12", IMPORT_SECRET, (), line("WARN", "vpn_round_failed pause=1")),
    ("plain.pem", "", (), line("WARN", "vpn_round_failed pause=1")),
    ("modern.p12", "other-synthetic", (), line("ERROR", "vpn_halted reason=certificate_password_wrong")),
    ("modern.p12", IMPORT_SECRET, INVALID, None),
], ids=["p12", "pem", "halt", "invalid-call"])
def test_no_child_process_inherits_the_values_vu_r3(box, certificate, secret, args, end):
    """D434: the values reach only builtins; every program started before and after `unset` (log helper, `tr`, `od`,
    `base64`, `date`, `sleep`, openssl, openvpn) runs without them in its environment."""
    calls, leaks = _spy(box)
    box.write_state(openvpn=[{"connect_after": 0.2, "stay": 0.5}, {"exit": 1}])
    box.start(*args, certificate=b64(certificate), secret=secret)
    if end is None:
        assert box.process.wait(timeout=10) == 4
        assert list(box.run_dir.iterdir()) == []  # an invalid call leaves no value in the run folder
    else:
        assert box.wait_line(end)
        assert box.stop() == 143
    called = set(calls.read_text().split())
    assert "log_vpn_event.sh" in called and "date" in called
    assert args or {"tr", "od", "base64"} <= called
    assert not leaks.exists(), leaks.read_text()
    for call in box.calls():
        if "argv" in call:
            assert not {"VPN_CERTIFICATE", "VPN_CERTIFICATE_PASSWORD"} & set(call["env"]), call["prog"]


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


def test_halt_while_openvpn_tries_and_never_connected_vpn8(box):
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
    """The values do not change without a new container: after HUP the same reason halts again, without OpenVPN."""
    box.start(secret="other-synthetic")
    assert box.wait_line(line("ERROR", "vpn_halted reason=certificate_password_wrong"))
    box.send(signal.SIGHUP)
    assert box.wait_line(line("ERROR", "vpn_halted reason=certificate_password_wrong"), count=2, timeout=10)
    assert box.own() == [line("INFO", "vpn_starting"), line("ERROR", "vpn_halted reason=certificate_password_wrong"),
                         line("INFO", "vpn_retry_requested"),
                         line("ERROR", "vpn_halted reason=certificate_password_wrong")]
    assert box.openvpn_runs() == []
    assert box.stop() == 143


def test_certificate_expiring_in_operation_halts_before_the_next_round_vpn8(box):
    """D491 (4): the check before every round; here the clock is the check itself (x509 -checkend of the .p12)."""
    box.write_state(openvpn=[{"connect_after": 0.1, "stay": 0.3}, {"exit": 1}])
    box.start()
    assert box.wait_line(line("WARN", "vpn_round_failed pause=1"))
    checks = [c for c in box.calls("openssl") if c["argv"][:1] == ["x509"] and "-checkend" in c["argv"]]
    assert len(checks) >= 2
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


# VPN12 (plan vpn-usability; D510): the own lines also in logs/vpn/console-<date>.log; OpenVPN's lines stay out.

def _log(box, *args):
    return subprocess.run([str(box.bin / "log_vpn_event.sh"), *args], env={"PATH": "/usr/bin:/bin"},
                          capture_output=True, text=True, timeout=10)


def _today(offset_days=0):
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + offset_days * 86400))


def test_log_line_on_stderr_and_in_the_file_of_the_day_d510(box):
    before = time.time()
    result = _log(box, "INFO", "vpn_connected routes=2")
    assert result.returncode == 0 and result.stdout == ""
    assert result.stderr == line("INFO", "vpn_connected routes=2") + "\n"
    path = box.logs / f"console-{_today()}.log"
    (entry,) = path.read_text().splitlines()
    assert re.fullmatch(STAMP + r" \[upb-sync-vpn\]\[INFO\] vpn_connected routes=2", entry)
    assert abs(time.mktime(time.strptime(entry[:20], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone - before) < 5
    assert stat.S_IMODE(path.stat().st_mode) == 0o640  # readable for the group SYNC_GID of the folder
    assert _log(box, "ERROR", "vpn_halted reason=no_connection").returncode == 0
    assert box.file_lines() == [line("INFO", "vpn_connected routes=2"),
                                line("ERROR", "vpn_halted reason=no_connection")]


@pytest.mark.parametrize("args", [(), ("INFO",), ("DEBUG", "vpn_starting"), ("info", "vpn_starting"),
                                  ("INFO", "vpn_starting", "x"), ("INFO", ""), ("INFO", "Vpn_starting"),
                                  ("INFO", "vpn_halted reason=/run/vpn"), ("INFO", "vpn  starting"),
                                  ("INFO", " vpn_starting"), ("INFO", "vpn_starting "), ("INFO", "vpn\nstarting"),
                                  ("INFO", "vpn_halted reason=" + CERTIFICATE[:40]), ("INFO", "secret=\"x\"")])
def test_log_takes_only_fixed_words_d510(box, args):
    result = _log(box, *args)
    assert result.returncode == 4 and result.stderr == line("ERROR", "vpn_invalid_call") + "\n"
    assert box.file_lines() == [line("ERROR", "vpn_invalid_call")]


def test_log_without_its_folder_warns_once_and_goes_on_d510(box):
    box.logs.rmdir()
    for event in ("vpn_starting", "vpn_retry_requested"):
        result = _log(box, "INFO", event)
        assert result.returncode == 0
    assert _log(box, "WARN", "vpn_disconnected").stderr == line("WARN", "vpn_disconnected") + "\n"
    assert not box.logs.exists()
    assert (box.run_dir / "log-unavailable").exists()


def test_log_unavailable_line_comes_once_per_container_d510(box):
    box.logs.rmdir()
    outputs = [_log(box, "INFO", "vpn_starting").stderr, _log(box, "INFO", "vpn_retry_requested").stderr]
    assert outputs == [line("INFO", "vpn_starting") + "\n" + line("WARN", "vpn_log_unavailable") + "\n",
                       line("INFO", "vpn_retry_requested") + "\n"]


def test_log_does_not_follow_a_symlink_d510(box):
    target = box.tmp / "elsewhere.log"
    target.write_text("")
    (box.logs / f"console-{_today()}.log").symlink_to(target)
    result = _log(box, "INFO", "vpn_starting")
    assert result.returncode == 0 and line("WARN", "vpn_log_unavailable") in result.stderr
    assert target.read_text() == ""


def test_log_removes_files_older_than_14_days_on_the_first_line_of_a_day_d510(box):
    names = [f"console-{_today(-15)}.log", f"console-{_today(-40)}.log", f"console-{_today(-14)}.log",
             f"console-{_today(-1)}.log", "console-x.log", "other-2020-01-01.log"]
    for name in names:
        (box.logs / name).write_text("old\n")
    assert _log(box, "INFO", "vpn_starting").returncode == 0
    assert box.log_files() == sorted([f"console-{_today(-14)}.log", f"console-{_today(-1)}.log", "console-x.log",
                                      "other-2020-01-01.log", f"console-{_today()}.log"])
    (box.logs / f"console-{_today(-20)}.log").write_text("old\n")
    assert _log(box, "INFO", "vpn_retry_requested").returncode == 0  # not the first line of the day: no rotation
    assert f"console-{_today(-20)}.log" in box.log_files()


def test_log_stops_at_the_limit_with_one_closing_line_d510(box):
    box.logger(LIMIT="300")
    for _ in range(12):
        result = _log(box, "WARN", "vpn_round_failed pause=900")
        assert result.returncode == 0 and result.stderr == line("WARN", "vpn_round_failed pause=900") + "\n"
    path = box.logs / f"console-{_today()}.log"
    assert path.stat().st_size <= 300
    lines = box.file_lines()
    assert lines[-1] == line("WARN", "vpn_log_truncated") and lines.count(line("WARN", "vpn_log_truncated")) == 1
    assert set(lines[:-1]) == {line("WARN", "vpn_round_failed pause=900")} and len(lines) >= 3


def test_service_lines_and_hook_lines_land_in_the_file_not_openvpn_output_d510(box):
    box.write_state(openvpn=[{"connect_after": 0.2, "stay": 0.3}, {"exit": 1}])
    box.start()
    assert box.wait_line(line("WARN", "vpn_round_failed pause=1"))
    assert box.stop() == 143
    expected = [line("INFO", "vpn_starting"), line("INFO", "vpn_connected routes=1"), line("WARN", "vpn_disconnected"),
                line("WARN", "vpn_round_failed pause=1")]
    assert box.own()[:4] == expected and box.file_lines()[:4] == expected
    assert box.file_lines() == box.own()
    assert values_absent((box.logs / f"console-{_today()}.log").read_text())


# vpn-init: prepare_vpn_logs.sh as the service user (D510).

def _prepare(box):
    return subprocess.run([str(box.bin / "prepare_vpn_logs.sh")], env={"PATH": "/usr/bin:/bin"}, capture_output=True,
                          text=True, timeout=10)


def test_prepare_creates_the_folder_group_writable_with_setgid_d510(box):
    box.logs.rmdir()
    for _ in range(2):  # again: unchanged, no line
        result = _prepare(box)
        assert result.returncode == 0 and result.stdout == result.stderr == ""
        info = box.logs.stat()
        assert stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o2770
    box.logs.chmod(0o700)
    assert _prepare(box).returncode == 0 and stat.S_IMODE(box.logs.stat().st_mode) == 0o2770


@pytest.mark.parametrize("kind", ["file", "symlink", "parent missing"])
def test_prepare_warns_and_exits_0_when_it_cannot_d510(box, kind):
    box.logs.rmdir()
    if kind == "file":
        box.logs.write_text("")
    elif kind == "symlink":
        (box.tmp / "target").mkdir()
        box.logs.symlink_to(box.tmp / "target")
    else:
        box.logs.parent.rmdir()
    result = _prepare(box)
    assert result.returncode == 0 and result.stderr == line("WARN", "vpn_log_unavailable") + "\n"
    if kind == "symlink":
        assert stat.S_IMODE((box.tmp / "target").stat().st_mode) != 0o2770
